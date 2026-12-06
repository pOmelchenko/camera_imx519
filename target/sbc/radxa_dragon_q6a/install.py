#!/usr/bin/env python3
"""Установить IMX519 в существующую конфигурацию Radxa Dragon Q6A."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile

from drivers import MODULES, prepare_modules
from ports import PORTS
from replacement import (camera_devices, check_catalog_removal, check_removal, endpoints, exists, get,
                         listing, overlay_paths, port_profiles, preserve_cma, routes, sensor_on_port)

HERE = Path(__file__).resolve().parent
ESP = Path("/boot/efi")


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def efi_file(esp, name):
    path = PurePosixPath(name)
    if path.root != "/" or ".." in path.parts or "\\" in name:
        raise ValueError(f"Недопустимый путь EFI: {name}")
    target = esp.joinpath(*path.parts[1:])
    if not target.resolve().is_relative_to(esp.resolve()):
        raise ValueError(f"Путь вне EFI: {name}")
    return target


def dependencies():
    packages = {"device-tree-compiler": ("dtc", "fdtoverlay", "fdtget", "fdtput"),
                "cpp": ("cpp",), "v4l-utils": ("media-ctl", "v4l2-ctl"), "kmod": ("modinfo", "modprobe", "depmod")}
    missing = [pkg for pkg, cmds in packages.items() if not all(shutil.which(c) for c in cmds)]
    if missing:
        subprocess.run(["apt-get", "install", "-y", "--no-remove", "--no-install-recommends",
                        *missing], check=True)


def fields(lines, key):
    return [line.split()[1:] for line in lines if line.split()[:1] == [key]]


def single_path(lines, key):
    rows = fields(lines, key)
    if len(rows) != 1 or len(rows[0]) != 1:
        raise ValueError(f"В записи загрузки ожидается один путь {key}.")
    return rows[0][0]


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".imx519-", delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def build_overlay(work, port):
    source = HERE / "overlay" / f"imx519-{port}.dts"
    expanded = work / source.name
    subprocess.run(["cpp", "-nostdinc", "-undef", "-P", "-x", "assembler-with-cpp",
                    source, "-o", expanded], check=True)
    overlay = expanded.with_suffix(".dtbo")
    subprocess.run(["dtc", "-@", "-Wno-graph_child_address", "-I", "dts", "-O", "dtb",
                    "-o", overlay, expanded], check=True)
    return overlay


def cam3_camera_path(catalog_path, path):
    profile = PurePosixPath(path)
    return (profile.parent == catalog_path and
            re.fullmatch(r"imx519-cam3(?:-400khz|-100khz(?:-[0-9a-f]{64})?)?\.dtbo", profile.name) is not None)


def select_cam3_profile(work, esp, catalog, base, old, legacy):
    catalog_path = PurePosixPath("/") / catalog.relative_to(esp)
    active = [p for p in old if cam3_camera_path(catalog_path, p)]
    if len(active) > 1:
        raise ValueError("В записи одновременно включены несколько профилей IMX519 CAM3.")
    prior = active[0] if active else None
    if prior and "-100khz" in PurePosixPath(prior).name:
        return efi_file(esp, prior), prior

    # A saved EFI entry can still refer to the old file. Work from a copy.
    names = [PurePosixPath(prior).name] if prior else ["imx519-cam3-400khz.dtbo", legacy.name]
    installed = next((catalog / (name + suffix) for name in names for suffix in ("", ".disabled")
                      if (catalog / (name + suffix)).is_file()), None)
    if installed is None:
        return build_overlay(work, "cam3-100khz"), prior
    data = installed.read_bytes()
    if data == legacy.read_bytes() or data == build_overlay(work, "cam3-400khz").read_bytes():
        return build_overlay(work, "cam3-100khz"), prior

    # The October profile distributed under the old name carries its own
    # regulator and pin settings. Change only the CAM3 bus rate in its copy.
    bus = output("fdtget", base, "/__symbols__", PORTS["cam3"][0])
    nodes = overlay_paths(installed, base).get(bus, [])
    if not nodes:
        raise ValueError(f"В {installed.name} не найден узел шины CAM3.")
    digest = hashlib.sha256(data).hexdigest()
    updated = work / f"imx519-cam3-100khz-{digest}.dtbo"
    updated.write_bytes(data)
    for node in nodes:
        subprocess.run(["fdtput", "-t", "u", updated, node, "clock-frequency", "100000"], check=True)
    for existing in (catalog / updated.name, catalog / (updated.name + ".disabled")):
        if existing.is_file() and existing.read_bytes() != updated.read_bytes():
            raise ValueError(f"Уже существует изменённая копия {existing.name}.")
    return updated, prior


def read_default(esp, stock, token):
    loader = esp / "loader/loader.conf"
    lines = loader.read_bytes().decode().splitlines(keepends=True) if loader.exists() else []
    rows = fields(lines, "default")
    if not rows:
        normal = re.compile(re.escape(token) + r"-\d[\w.+-]*\.conf")
        if any(entry != stock and not normal.fullmatch(entry.name) for entry in stock.parent.glob("*.conf")):
            raise ValueError("В EFI несколько записей и default не задан. Нельзя безопасно определить конфигурацию.")
        return stock, lines
    if any(len(row) != 1 for row in rows) or len({row[0].removesuffix(".conf") for row in rows}) != 1:
        raise ValueError(f"Неоднозначное значение default в {loader}.")
    name = rows[0][0].removesuffix(".conf")
    if Path(name).name != name or not name:
        raise ValueError(f"Недопустимое имя записи: {name}")
    entry = stock.with_name(name + ".conf")
    if not entry.is_file():
        raise ValueError(f"Не удалось однозначно определить текущую запись по default {name}.")
    return entry, lines


def loader_config(esp, entry, lines):
    # embloader builds its menu IDs without .conf; systemd-boot uses the filename.
    if not fields(lines, "default"):
        return "".join(lines).encode()
    efis = [esp / p for p in ("EFI/systemd/systemd-bootaa64.efi", "EFI/BOOT/BOOTAA64.EFI")]
    kinds = set()
    for path in efis:
        if path.is_file():
            data = path.read_bytes()
            if re.search(rb"\(embloader 0\.(?:4|7)(?:[.) ])", data):
                kinds.add("embloader")
            elif b"#### LoaderInfo: systemd-boot " in data or b"#### LoaderInfo: systemd " in data:
                if b"(embloader " not in data:
                    kinds.add("systemd-boot")
                else:
                    kinds.add("unknown")
            else:
                kinds.add("unknown")
    if kinds not in ({"embloader"}, {"systemd-boot"}):
        raise ValueError("Не удалось однозначно определить загрузчик EFI. Конфигурация сохранена без изменений.")
    desired = entry.stem if kinds == {"embloader"} else entry.name
    return replace_field(lines, "default", desired)


def replace_field(lines, key, value):
    data = "".join(lines)
    if fields(lines, key) == [value.split()]:
        return data.encode()
    result = []
    inserted = False
    for line in lines:
        if line.split()[:1] == [key]:
            if not inserted:
                result.append(f"{key} {value}\n")
                inserted = True
        else:
            result.append(line)
    if not inserted:
        if result and not result[-1].endswith("\n"):
            result.append("\n")
        result.append(f"{key} {value}\n")
    return "".join(result).encode()


def write_if_changed(path, data, backup=False):
    before = path.read_bytes() if path.exists() else None
    if before == data:
        return False
    saved = path.with_name(path.name + ".before-imx519")
    if backup and before is not None and not saved.exists():
        atomic_write(saved, before)
    atomic_write(path, data)
    return True


def bound_peripherals(dt_root, buses):
    devices = {}
    for bus in ("i2c", "spi", "mipi-dsi"):
        for dev in (buses / bus / "devices").glob("*"):
            node = (dev / "of_node").resolve()
            if (dev / "driver").exists() and node.is_relative_to(dt_root) and (node / "compatible").is_file():
                devices["/" + str(node.relative_to(dt_root))] = (
                    (node / "compatible").read_bytes().rstrip(b"\0").decode().split("\0"))
    return devices


def verify_peripherals(tree, devices):
    checked = set()
    for node, compatible in devices.items():
        found = get(tree, node, "compatible")
        same = found and found.split() == compatible
        if not same:
            raise ValueError(f"В итоговом DTB отсутствует работающее устройство {node} ({compatible[0]}).")
        path = PurePosixPath(node)
        for parent in (path, *path.parents):
            if parent not in checked:
                status = output("fdtget", "-d", "okay", tree, str(parent), "status")
                if status not in ("ok", "okay"):
                    raise ValueError(f"Итоговый DTB отключает работающее устройство {node} через {parent}.")
                checked.add(parent)


def retire_catalog_profiles(esp, catalog, entry, profiles):
    """Plan one rewrite per alternate entry, even when it uses several retired DTBOs."""
    renames = {}
    archives = {}
    redirects = {}
    for profile, digest in profiles.items():
        old = efi_file(esp, profile)
        if old.parent != catalog or old.suffix != ".dtbo" or not old.exists():
            continue
        data = old.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Содержимое {old.name} изменилось. Нельзя автоматически отключить профиль.")
        inactive = old.with_suffix(".dtbo.disabled")
        if inactive.exists() and inactive.read_bytes() != data:
            raise ValueError(f"В {inactive.name} уже сохранён другой оверлей.")
        archive = catalog.parent / "imx519-saved-overlays" / (digest + ".dtbo")
        renames[old] = inactive
        redirects[profile.casefold()] = (archive, data)

    if not redirects:
        return renames, archives, {}

    updates = {}

    def relocate(match):
        value = match.group()
        target = redirects.get(str(PurePosixPath(value)).casefold())
        if target is None:
            return value
        archive, data = target
        if archive.exists() and archive.read_bytes() != data:
            raise ValueError(f"Архивная копия {archive} отличается от прежнего профиля.")
        archives[archive] = data
        return "/" + archive.relative_to(esp).as_posix()

    for other in entry.parent.glob("*.conf"):
        if other == entry:
            continue
        lines = other.read_bytes().decode().splitlines(keepends=True)
        # EFI paths are case insensitive. Preserve surrounding whitespace and fields.
        updated = [re.sub(r"\S+", relocate, line) if line.split()[:1] == ["devicetree-overlay"]
                   else line for line in lines]
        if updated != lines:
            updates[other] = "".join(updated).encode()
    return renames, archives, updates


def confirm_replacement(port, compatible, profiles, replace):
    names = ', '.join(PurePosixPath(profile).name for profile in profiles)
    detail = f"{port.upper()}: {' '.join(compatible)} ({names}) → IMX519."
    print(detail)
    if replace:
        return
    if not sys.stdin.isatty():
        raise ValueError("Для подтверждения откройте терминал или укажите --replace.")
    try:
        answer = input("Заменить камеру на этом порту? [д/Н] ").strip().casefold()
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer not in ("д", "да", "y", "yes"):
        raise ValueError("Замена отменена. Конфигурация камеры сохранена.")


def install(esp, token, kernel, work, port, modules_file, devices, replace=False, boot_id=None, prepare_driver=None):
    if not token or Path(token).name != token or token == "..":
        raise ValueError("Некорректный идентификатор в /etc/kernel/entry-token.")
    images = efi_file(esp, f"/{token}/{kernel}")
    catalog = images / "dtbo"
    stock = esp / f"loader/entries/{token}-{kernel}.conf"
    entry, loader_lines = read_default(esp, stock, token)
    if entry.is_symlink() or not entry.is_file():
        raise ValueError(f"Отсутствует исходная загрузочная запись: {entry}")
    lines = entry.read_bytes().decode().splitlines(keepends=True)
    base = efi_file(esp, single_path(lines, "devicetree"))
    linux = efi_file(esp, single_path(lines, "linux"))
    if not (linux.is_relative_to(images) and linux.is_file()
            and "radxa,dragon-q6a" in output("fdtget", base, "/", "compatible").split()):
        raise ValueError(f"{entry.name} должна указывать на ядро {kernel} и DTB Dragon Q6A.")
    loader = esp / "loader/loader.conf"
    next_loader = loader_config(esp, entry, loader_lines)
    built = {p: build_overlay(work, p) for p in PORTS}
    old = [p for row in fields(lines, "devicetree-overlay") for p in row]
    legacy_camera = None
    if port == "cam3":
        built[port], legacy_camera = select_cam3_profile(work, esp, catalog, base, old, built[port])
    name = built[port].name
    enabled_camera = catalog / name
    inactive_camera = catalog / (name + ".disabled")
    selected = next((p for p in (enabled_camera, inactive_camera) if p.is_file()), built[port])
    camera = "/" + enabled_camera.relative_to(esp).as_posix()
    material = {camera: selected}

    def assemble(name, order):
        if not order:
            return base
        result = work / name
        subprocess.run(["fdtoverlay", "-i", base, "-o", result,
                        *(material[p] if p in material else efi_file(esp, p) for p in order)], check=True)
        return result

    current = assemble("current.dtb", old)
    bus_symbol, phy_index = PORTS[port]
    bus = output("fdtget", current, "/__symbols__", bus_symbol)
    camss = output("fdtget", current, "/__symbols__", "camss")
    phy = camss + f"/ports/port@{phy_index}"
    sensor = bus + "/imx519@1a"
    lens = bus + "/ak7375@c"
    tx, rx = sensor + "/port/endpoint", phy + "/endpoint"

    def linked(tree):
        out_handle = get(tree, tx, "phandle", "x")
        in_handle = get(tree, rx, "phandle", "x")
        return (get(tree, sensor, "compatible") == "sony,imx519" and out_handle and in_handle
                and get(tree, rx, "remote-endpoint", "x") == out_handle
                and get(tree, tx, "remote-endpoint", "x") == in_handle)

    def address_users(tree, address):
        return {bus + "/" + n for n in listing(tree, bus)
                if get(tree, bus + "/" + n, "reg", "x") == address
                or n.partition("@")[2].lower().lstrip("0") == address}

    def occupied(tree):
        return (address_users(tree, "1a") or address_users(tree, "c")
                or (exists(tree, phy) and any(n.split("@")[0] == "endpoint" for n in listing(tree, phy)))
                or any(endpoints(tree, bus)))

    wanted = list(old)
    previous = {}
    replaced = []
    retirements = {}
    known_sensors = {sensor}
    old_blobs = {profile: efi_file(esp, profile) for profile in old}
    extra_files = {}
    merged = current
    # A repeated installation before reboot can still see the driver we retired.
    marker = f"# q6a-imx519 replaced {port} "
    catalog_marker = f"# q6a-camera retirements {port} "
    configured = linked(current)
    protected = dict(devices)
    for line in lines:
        if line.startswith(catalog_marker):
            retirements.update({profile: digest for profile, digest in json.loads(line[len(catalog_marker):]).items()
                                if profile not in old and profile != camera})
            continue
        if not re.match(r"^# q6a-(?:ar0234|imx296|imx519) replaced ", line):
            continue
        _, _, _, saved_port, payload = line.split(maxsplit=4)
        if saved_port not in PORTS:
            continue
        node, compatible, profile, digest, saved_boot, *related = json.loads(payload)
        saved_bus = get(current, "/__symbols__", PORTS[saved_port][0])
        if str(PurePosixPath(node).parent) != saved_bus:
            continue
        former = related[0] if related else {node: compatible}
        if saved_boot == boot_id:
            for device, identity in former.items():
                found = get(current, device, "compatible")
                if (str(PurePosixPath(device).parent) == saved_bus and protected.get(device) == identity
                        and (not found or found.split() != identity)):
                    del protected[device]
        if saved_port == port:
            known_sensors.update(former)
            if configured and profile not in old:
                retirements[profile] = digest
    if not configured and occupied(current):
        old_node, compatible, old_rx = sensor_on_port(current, bus, phy, port)
        previous = camera_devices(current, old_node)
        known_sensors.update(previous)
        owners = port_profiles(old_blobs, current, bus, phy, known_sensors)
        if not (any(old_node in paths for paths in owners.values())
                and any(old_rx in paths for paths in owners.values())):
            raise ValueError(f"{port.upper()} занят. Прежний маршрут не принадлежит отдельному оверлею.")
        remaining = assemble("without-camera.dtb", [profile for profile in old if profile not in owners])
        if any(exists(remaining, node) for node in previous) or occupied(remaining):
            raise ValueError(f"{port.upper()} занят также в базовом DTB или другом оверлее.")
        replaced = [profile for profile in old if profile in owners and profile != camera]
        first = next(i for i, profile in enumerate(old) if profile in owners)
        wanted = [profile for profile in old if profile not in owners]
        wanted.insert(first, camera)
        merged = assemble("camera.dtb", wanted)
    elif configured and legacy_camera in old and legacy_camera != camera:
        wanted[wanted.index(legacy_camera)] = camera
        merged = assemble("camera.dtb", wanted)
    elif not configured:
        if camera in old:
            raise ValueError(f"Профиль IMX519 уже указан, но маршрут {port.upper()} отсутствует.")
        wanted.append(camera)
        merged = assemble("camera.dtb", wanted)

    # Each shipped IMX519 overlay supplies 128 MiB. Keep any pre-existing
    # shared pool, even when installing on a free port or replacing its provider.
    cma = "/reserved-memory/linux,cma"
    if merged != current and exists(current, cma):
        props = set(listing(current, cma, "-p")) | set(listing(merged, cma, "-p"))
        differences = {prop for prop in props if get(current, cma, prop, "bx") != get(merged, cma, prop, "bx")}
        if differences == {"size"}:
            cma_blob = preserve_cma(current, cma, work)
            destination = catalog / cma_blob.name
            if destination.exists() and destination.read_bytes() != cma_blob.read_bytes():
                raise ValueError(f"Уже существует другой профиль {destination.name}.")
            profile = "/" + destination.relative_to(esp).as_posix()
            material[profile] = cma_blob
            extra_files[destination] = cma_blob.read_bytes()
            wanted = [p for p in wanted if p != profile]
            wanted.append(profile)
            merged = assemble("camera.dtb", wanted)
        elif differences:
            raise ValueError("Профиль меняет конфигурацию существующего пула CMA.")

    if previous:
        all_paths = {path for paths in owners.values() for path in paths}
        new_devices = camera_devices(merged, sensor)
        for profile in replaced:
            check_removal(old_blobs[profile], owners[profile], all_paths, current, merged,
                          remaining, previous, new_devices, old_rx, bus, port)

    if not linked(merged) or [n for n in listing(merged, phy) if n.split("@")[0] == "endpoint"] != ["endpoint"]:
        raise ValueError(f"Проверка связи {port.upper()} с CSIPHY{phy_index} не прошла.")
    if (get(merged, tx, "data-lanes", "u") != "1 2" or get(merged, rx, "data-lanes", "u") != "0 1"
            or get(merged, tx, "link-frequencies", "u") != "0 408000000"):
        raise ValueError(f"Маршрут {port.upper()} не соответствует двухлинейному профилю IMX519 RAW10.")
    if (any(device != sensor for device, _ in endpoints(merged, bus))
            or address_users(merged, "1a") != {sensor} or address_users(merged, "c") != {lens}):
        raise ValueError(f"{port.upper()} занят также другим сенсором.")
    if merged != current:
        for other, (symbol, index) in PORTS.items():
            if other == port:
                continue
            other_bus = output("fdtget", current, "/__symbols__", symbol)
            other_phy = camss + f"/ports/port@{index}"
            if routes(current, other_bus, other_phy) != routes(merged, other_bus, other_phy):
                raise ValueError(f"Итоговая конфигурация меняет маршрут соседнего {other.upper()}.")
    if port == "cam3":
        if (get(merged, bus, "clock-frequency", "u") != "100000"
                or get(merged, "/imx519-cam3-enable", "startup-delay-us", "u") != "100000"
                or get(merged, sensor, "VANA-supply", "x") != get(merged, "/imx519-cam3-enable", "phandle", "x")):
            raise ValueError("Проверьте пользовательский профиль CAM3: ожидаются I²C 100 кГц и задержка питания 100 мс.")
        if get(current, bus, "clock-frequency", "u") != "100000":
            unrelated = set(listing(merged, bus)) - {"imx519@1a", "ak7375@c"}
            if unrelated:
                raise ValueError("Частота I²C изменится для других устройств на CAM3: " + ", ".join(sorted(unrelated)))
    for node, identity in previous.items():
        if protected.get(node) == identity:
            del protected[node]
    verify_peripherals(merged, protected)
    verify_peripherals(merged, {sensor: ["sony,imx519"], lens: ["asahi-kasei,ak7375"]})
    lens_handle = get(merged, lens, "phandle", "x")
    if (not lens_handle or get(merged, sensor, "lens-focus", "x") != lens_handle
            or get(merged, sensor, "reg", "x") != "1a" or get(merged, lens, "reg", "x") != "c"):
        raise ValueError(f"Некорректная привязка IMX519 к AK7375 на {port.upper()}.")
    # Radxa rebuilds the default entry from all active catalog DTBOs. Retire
    # competing profiles even if they only appear in alternate BLS entries.
    catalog_blobs = {"/" + blob.relative_to(esp).as_posix(): blob for blob in sorted(catalog.glob("*.dtbo"))}
    unused = {profile: blob for profile, blob in catalog_blobs.items()
              if profile not in wanted and profile not in retirements}
    for profile in port_profiles(unused, current, bus, phy, known_sensors, optional=True):
        retirements[profile] = hashlib.sha256(unused[profile].read_bytes()).hexdigest()
    for profile in replaced:
        retirements[profile] = hashlib.sha256(old_blobs[profile].read_bytes()).hexdigest()
    check_catalog_removal(catalog_blobs, retirements, merged)
    renames, archives, updates = retire_catalog_profiles(esp, catalog, entry, retirements)
    if previous:
        confirm_replacement(port, compatible, retirements, replace)
        lines = [line for line in lines if not line.startswith(marker)]
    if renames:
        lines = [line for line in lines if not line.startswith(catalog_marker)]
    next_entry = (replace_field(lines, "devicetree-overlay", " ".join(wanted))
                  if wanted != old else "".join(lines).encode())
    if previous:
        markers = (marker + json.dumps([old_node, compatible, profile, digest, boot_id, previous]) + "\n"
                   for profile, digest in retirements.items())
        next_entry = next_entry.rstrip(b"\n") + b"\n" + "".join(markers).encode()
    elif renames:
        # A fresh install can retire a provider before its dependent profiles.
        # Save the validated plan before any rename so retry needs no symbols from it.
        payload = catalog_marker + json.dumps(retirements) + "\n"
        next_entry = next_entry.rstrip(b"\n") + b"\n" + payload.encode()
    files = extra_files
    for p, blob in built.items():
        enabled = catalog / blob.name
        inactive = enabled.with_suffix(".dtbo.disabled")
        if p == port and camera in wanted:
            files[enabled] = selected.read_bytes()
        elif not enabled.exists() and not inactive.exists():
            files[inactive] = blob.read_bytes()
    # Every prerequisite is published before the entry referencing it. If interrupted
    # at any point, the previous or new entry is usable and the install can be retried.
    changed = bool(prepare_driver()) if prepare_driver is not None else False
    catalog.mkdir(exist_ok=True)
    for path, data in files.items():
        if write_if_changed(path, data) and path == catalog / name:
            changed = True
    config = modules_file.read_bytes() if modules_file.exists() else b""
    missing = [m for m in MODULES if m.encode() not in config.splitlines()]
    if missing:
        separator = b"\n" if config and not config.endswith(b"\n") else b""
        write_if_changed(modules_file, config + separator + ("\n".join(missing) + "\n").encode(), backup=True)
    for archive, data in archives.items():
        archive.parent.mkdir(exist_ok=True)
        write_if_changed(archive, data)
    for other, new_config in updates.items():
        write_if_changed(other, new_config, backup=True)
    if write_if_changed(entry, next_entry, backup=True):
        changed = True
    if (next_loader or loader.exists()) and write_if_changed(loader, next_loader, backup=True):
        changed = True
    for source, inactive in renames.items():
        os.replace(source, inactive)
        changed = True
    if enabled_camera in files and inactive_camera.exists() and inactive_camera.read_bytes() == files[enabled_camera]:
        inactive_camera.unlink()
    return entry, changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=str.lower, choices=PORTS, default="cam3",
                        help="разъём IMX519 (по умолчанию cam3/J7)")
    parser.add_argument("--replace", action="store_true",
                        help="подтвердить замену камеры на выбранном порту без диалога")
    args = parser.parse_args()
    if sys.platform != "linux" or os.geteuid() != 0:
        parser.exit(1, "Запустите на Q6A: sudo python3 install.py\n")
    dt_root = Path("/sys/firmware/devicetree/base")
    if b"radxa,dragon-q6a" not in (dt_root / "compatible").read_bytes().split(b"\0"):
        raise ValueError("Ожидается плата Radxa Dragon Q6A.")
    if not ESP.is_mount():
        raise ValueError("EFI System Partition не смонтирован в /boot/efi.")
    kernel = os.uname().release
    token = Path("/etc/kernel/entry-token").read_text().strip()
    import fcntl  # Linux target only.
    # Share the lock used by the IMX296 installer when editing the same EFI files.
    with open("/run/lock/q6a-imx296.lock", "a") as lock, tempfile.TemporaryDirectory() as work:
        fcntl.flock(lock, fcntl.LOCK_EX)
        dependencies()
        entry, changed = install(ESP, token, kernel, Path(work), args.port,
                                 Path("/etc/modules-load.d/q6a-imx519.conf"),
                                 bound_peripherals(dt_root, Path("/sys/bus")), replace=args.replace,
                                 boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                                 prepare_driver=lambda: prepare_modules(kernel, Path(work), atomic_write,
                                                                        cam3=args.port == "cam3"))
    print(f"IMX519 {args.port.upper()}: {entry.name}")
    if not changed:
        from capture import find_camera
        try:
            media, sensor = find_camera(args.port, f"msm_csiphy{PORTS[args.port][1]}")
        except (ValueError, subprocess.SubprocessError) as error:
            bus = (dt_root / "__symbols__" / PORTS[args.port][0]).read_bytes().rstrip(b"\0").decode()
            node = dt_root / bus.lstrip("/") / "imx519@1a/compatible"
            if node.is_file() and b"sony,imx519" in node.read_bytes().split(b"\0"):
                print(f"Оверлей уже загружен. Захват пока недоступен.\n{error}")
                return
        else:
            print(f"Камера доступна: {media}, {sensor}. Можно запускать capture.py.")
            return
    print("При следующей обычной перезагрузке настройки вступят в силу: sudo reboot")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
