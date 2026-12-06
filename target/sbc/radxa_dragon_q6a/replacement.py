"""Inspect the selected connector and establish which DTBO can be removed safely."""
from functools import cache
from pathlib import PurePosixPath
import posixpath
import subprocess


def get(tree, node, prop, kind="s"):
    result = subprocess.run(["fdtget", "-t", kind, tree, node, prop],
                            capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def listing(tree, node, flag="-l"):
    return subprocess.check_output(["fdtget", flag, tree, node], text=True).split()


def walk(tree, node):
    yield node
    for child in listing(tree, node):
        yield from walk(tree, posixpath.join(node, child))


def under(path, parent):
    return path == parent or path.startswith(parent + "/")


def endpoints(tree, bus):
    for child in listing(tree, bus):
        device = bus + "/" + child
        for node in walk(tree, device):
            if PurePosixPath(node).name.split("@")[0] == "endpoint":
                yield device, node


def routes(tree, bus, phy):
    """Compare links by device path. Overlay order can renumber every phandle."""
    if not exists(tree, phy):
        return {}
    senders = {get(tree, node, "phandle", "x"): node for _, node in endpoints(tree, bus)}
    result = {}
    for child in listing(tree, phy):
        if child.split("@")[0] != "endpoint":
            continue
        rx = phy + "/" + child
        remote = get(tree, rx, "remote-endpoint", "x")
        tx = senders.get(remote) if remote else None
        back = tx and get(tree, tx, "remote-endpoint", "x") == get(tree, rx, "phandle", "x")
        result[rx] = (tx, bool(back), remote is not None)
        for ep in (rx, tx):
            if ep:
                for prop in ("data-lanes", "clock-lanes", "clock-noncontinuous", "link-frequencies", "status"):
                    result[ep, prop] = get(tree, ep, prop, "bx")
    return result


def sensor_on_port(tree, bus, phy, port):
    error = f"{port.upper()} занят. Не удалось выделить единственный двусторонний маршрут прежнего сенсора."
    if not exists(tree, phy):
        raise ValueError(error)
    receivers = [phy + "/" + n for n in listing(tree, phy) if n.split("@")[0] == "endpoint"]
    if len(receivers) != 1:
        raise ValueError(error)
    rx = receivers[0]
    endpoint = get(tree, rx, "remote-endpoint", "x")
    receiver = get(tree, rx, "phandle", "x")
    if not endpoint or not receiver:
        raise ValueError(error)
    matches = []
    for device, child in endpoints(tree, bus):
        if (get(tree, child, "phandle", "x") == endpoint
                and get(tree, child, "remote-endpoint", "x") == receiver):
            compatible = get(tree, device, "compatible")
            if compatible:
                matches.append((device, compatible.split(), rx))
    if len(matches) != 1:
        raise ValueError(error)
    return matches[0]


def overlay_fragments(blob):
    roots = listing(blob, "/")
    targets = {}
    if "__fixups__" in roots:
        for symbol in listing(blob, "/__fixups__", "-p"):
            for fixup in get(blob, "/__fixups__", symbol).split():
                fragment, prop, offset = fixup.rsplit(":", 2)
                if prop == "target" and offset == "0":
                    targets[fragment] = symbol
    for name in roots:
        fragment = "/" + name
        if "__overlay__" in listing(blob, fragment):
            yield fragment + "/__overlay__", get(blob, fragment, "target-path"), targets.get(fragment)


def fragment_paths(blob, destinations):
    paths = {}
    for root, destination in destinations:
        for node in walk(blob, root):
            path = destination.rstrip("/") + node[len(root):] or "/"
            paths.setdefault(path, []).append(node)
    return paths


def overlay_paths(blob, tree):
    """Map fragments from an applied overlay. All its targets must be known."""
    destinations = []
    for root, path, symbol in overlay_fragments(blob):
        destination = path or (get(tree, "/__symbols__", symbol) if symbol else None)
        if not destination or not destination.startswith("/"):
            raise ValueError(f"Не удалось определить назначение фрагмента {root} в {blob.name}.")
        destinations.append((root, destination))
    return fragment_paths(blob, destinations)


def catalog_paths(blobs, tree):
    """Resolve optional DTBOs using symbols exported by their catalog peers."""
    fragments = {}
    exports = {}
    for profile, blob in blobs.items():
        local = list(overlay_fragments(blob))
        fragments.update({(profile, root): (path, symbol) for root, path, symbol in local})
        if "__symbols__" in listing(blob, "/"):
            for label in listing(blob, "/__symbols__", "-p"):
                source = get(blob, "/__symbols__", label)
                for root, _, _ in local:
                    if source and under(source, root):
                        exports.setdefault(label, []).append(((profile, root), source[len(root):]))
                        break

    @cache
    def tree_symbol(symbol):
        value = get(tree, "/__symbols__", symbol)
        return value if value and value.startswith("/") else None

    def resolve(fragment, visiting):
        path, symbol = fragments[fragment]
        if path:
            return path if path.startswith("/") else None
        if not symbol or fragment in visiting:
            return None
        direct = tree_symbol(symbol)
        if direct:
            return direct
        candidates = set()
        for provider, child in exports.get(symbol, ()):
            parent = resolve(provider, visiting | {fragment})
            if parent:
                candidates.add(parent.rstrip("/") + child or "/")
        return next(iter(candidates)) if len(candidates) == 1 else None

    destinations = {profile: [] for profile in blobs}
    for profile, root in fragments:
        destination = resolve((profile, root), set())
        if destination:
            destinations[profile].append((root, destination))
    # Optional overlays may need an unavailable or ambiguous provider. Retain
    # their unresolved fragments, while still classifying any known targets.
    return {profile: fragment_paths(blob, destinations[profile]) for profile, blob in blobs.items()}


def check_catalog_removal(blobs, retirements, tree):
    """Reject retirements that would break a retained overlay at the next boot rebuild."""
    removing = blobs.keys() & retirements.keys()
    if not removing:
        return

    def symbols(blob, table):
        if table not in listing(blob, "/"):
            return set()
        return set(listing(blob, "/" + table, "-p"))

    removed_exports = {symbol: profile for profile in sorted(removing)
                       for symbol in symbols(blobs[profile], "__symbols__")}
    if not removed_exports:
        return

    retained = {profile: blob for profile, blob in blobs.items() if profile not in removing}
    retained_exports = set().union(*(symbols(blob, "__symbols__") for blob in retained.values()))
    removed_symbols = removed_exports.keys() - retained_exports
    for blob in retained.values():
        for symbol in sorted(symbols(blob, "__fixups__") & removed_symbols):
            if not get(tree, "/__symbols__", symbol):
                provider = PurePosixPath(removed_exports[symbol]).name
                raise ValueError(f"{provider} экспортирует {symbol}, который нужен {blob.name}. "
                                 "Автозамена невозможна.")


def camera_devices(tree, sensor):
    """The sensor and a lens actuator referenced exclusively by that sensor."""
    devices = {sensor: get(tree, sensor, "compatible").split()}
    bus = posixpath.dirname(sensor)
    lens = get(tree, sensor, "lens-focus", "x")
    if lens:
        others = [bus + "/" + name for name in listing(tree, bus) if name != posixpath.basename(sensor)]
        if all(get(tree, child, "lens-focus", "x") != lens for child in others):
            for child in others:
                if get(tree, child, "phandle", "x") == lens and get(tree, child, "compatible"):
                    devices[child] = get(tree, child, "compatible").split()
    return devices


def resource_property(prop):
    return (prop.endswith("-supply") or prop == "clocks"
            or prop.startswith("pinctrl-") and prop[8:].isdigit())


def catalog_device_dependencies(blobs, paths, tree, bus, pins):
    """Resolve phandles even when the sensor and its providers are inactive."""
    sources = {profile: {source: path for path, nodes in fragments.items() for source in nodes}
               for profile, fragments in paths.items()}
    exported = {}
    compatible = {}
    for profile, blob in blobs.items():
        for source, path in sources[profile].items():
            value = get(blob, source, "compatible")
            if value:
                compatible[path] = value
        if "__symbols__" in listing(blob, "/"):
            for label in listing(blob, "/__symbols__", "-p"):
                path = sources[profile].get(get(blob, "/__symbols__", label))
                if path:
                    exported.setdefault(label, set()).add(path)

    @cache
    def external_target(label):
        current = get(tree, "/__symbols__", label)
        candidates = exported.get(label, set())
        return current or (next(iter(candidates)) if len(candidates) == 1 else None)

    def dependency_property(prop):
        return prop == "lens-focus" or resource_property(prop)

    def reference_paths(blob, nodes):
        if "__fixups__" in listing(blob, "/"):
            for label in listing(blob, "/__fixups__", "-p"):
                for fixup in get(blob, "/__fixups__", label).split():
                    source, prop, _ = fixup.rsplit(":", 2)
                    if source in nodes and dependency_property(prop) and (target := external_target(label)):
                        yield nodes[source], prop, target

        if "__local_fixups__" in listing(blob, "/"):
            handles = {get(blob, source, "phandle", "x"): path for source, path in nodes.items()}
            for fixup in walk(blob, "/__local_fixups__"):
                source = fixup.removeprefix("/__local_fixups__")
                if source not in nodes:
                    continue
                for prop in listing(blob, fixup, "-p"):
                    if not dependency_property(prop):
                        continue
                    cells = get(blob, source, prop, "x").split()
                    for offset in get(blob, fixup, prop, "x").split():
                        target = handles.get(cells[int(offset, 16) // 4])
                        if target:
                            yield nodes[source], prop, target

    dependencies = {}
    for profile, blob in blobs.items():
        for source, prop, target in reference_paths(blob, sources[profile]):
            parent = posixpath.dirname(target)
            lens = prop == "lens-focus" and parent == bus and target in compatible
            power_or_clock = parent == "/" and compatible.get(target) in ("regulator-fixed", "fixed-clock")
            if lens or resource_property(prop) and (parent == pins or power_or_clock):
                dependencies.setdefault(source, set()).add(target)
    return dependencies


def dependency_paths(roots, dependencies):
    reached = set(roots)
    pending = list(roots)
    while pending:
        node = pending.pop()
        for target in dependencies.get(node, ()):
            if target not in reached:
                reached.add(target)
                pending.append(target)
    return reached


def private_dependencies(devices, dependencies):
    """Keep providers with consumers outside the connector being replaced."""
    owned = dependency_paths(devices, dependencies)
    shared = dependency_paths(set(dependencies) - owned, dependencies)
    return owned - shared


def port_profiles(blobs, tree, bus, phy, known_sensors, *, optional=False):
    """Find route owners, sensor extensions and CCI timing overlays on one port."""
    paths = (catalog_paths(blobs, tree) if optional else
             {profile: overlay_paths(blob, tree) for profile, blob in blobs.items()})
    devices = set(known_sensors)
    for fragments in paths.values():
        for node in fragments:
            if node.startswith(bus + "/"):
                parts = node[len(bus) + 1:].split("/")
                if any(part.split("@")[0] == "endpoint" for part in parts[1:]):
                    devices.add(bus + "/" + parts[0])
    # Power and clock fragments can be shipped separately from the sensor graph.
    all_paths = {path for fragments in paths.values() for path in fragments}
    pins = get(tree, "/__symbols__", "tlmm")
    if optional:
        owned = devices | private_dependencies(devices, catalog_device_dependencies(blobs, paths, tree, bus, pins))
    else:
        active_devices = set()
        for device in devices:
            if get(tree, device, "compatible"):
                active_devices.update(camera_devices(tree, device))
        resources = camera_resources(tree, active_devices, all_paths, pins, None)
        if resources:
            retained = {path for path in all_paths - resources
                        if all(not under(path, node) for node in active_devices)}
            shared = camera_resources(tree, retained, resources, pins, None)
            # Fixup offsets distinguish every clock phandle from its arguments.
            shared.update(dependency_paths(retained, catalog_device_dependencies(blobs, paths, tree, bus, pins)))
            resources -= shared
        owned = devices | active_devices | resources
    return {
        profile: fragments for profile, fragments in paths.items()
        if any(under(path, phy) or any(under(path, node) for node in owned) for path in fragments)
        or any("clock-frequency" in listing(blobs[profile], source, "-p")
               for source in fragments.get(bus, ()))
    }


def camera_resources(tree, devices, paths, pins, power_gpio):
    """Only clocks, regulators and pin groups actually referenced by the old camera."""
    candidates = {}
    resources = set()
    for path in paths:
        parent = posixpath.dirname(path)
        if ((parent == "/" and get(tree, path, "compatible") in ("regulator-fixed", "fixed-clock"))
                or parent == pins):
            handle = get(tree, path, "phandle", "x")
            if handle:
                candidates[handle] = path
        # Some Radxa profiles drive CAM_POWER_EN with an always-on regulator
        # without a sensor supply phandle, e.g. IMX219 on J16.
        if parent == "/" and get(tree, path, "compatible") == "regulator-fixed" and power_gpio:
            gpio = get(tree, path, "gpios", "x") or get(tree, path, "gpio", "x")
            if (gpio and gpio.split()[:2] == power_gpio.split()[:2]
                    and get(tree, path, "regulator-always-on", "bx") == ""):
                resources.add(path)
    pending = [*devices, *resources]
    while pending:
        node = pending.pop()
        for prop in listing(tree, node, "-p"):
            if resource_property(prop):
                refs = get(tree, node, prop, "x").split()
                # For clocks only the first cell is unambiguously a provider.
                for ref in refs[:1] if prop == "clocks" else refs:
                    target = candidates.get(ref)
                    if target and target not in resources:
                        resources.add(target)
                        pending.append(target)
    return resources


def check_removal(blob, paths, all_paths, current, merged, prior, devices, new_devices, rx, bus, port):
    """Everything besides the old route and its private resources must survive."""
    pins = get(current, "/__symbols__", "tlmm")
    power_gpio = get(merged, f"/imx519-{port}-enable", "gpios", "x")
    private = {p for p in camera_resources(current, devices, all_paths, pins, power_gpio)
               if not exists(prior, p) and not exists(merged, p)}
    for path, sources in paths.items():
        if under(path, rx) or any(under(path, node) for node in (*devices, *private)):
            continue
        if not exists(merged, path):
            raise ValueError(f"{blob.name} также настраивает {path}. Автозамена невозможна.")
        for source in sources:
            for prop in listing(blob, source, "-p"):
                # Changing CCI timing is safe only when the bus belongs to this camera.
                if (prop == "clock-frequency" and path == bus
                        and set(listing(current, bus)) <= {posixpath.basename(node) for node in devices}
                        and set(listing(merged, bus)) <= {posixpath.basename(node) for node in new_devices}):
                    continue
                if prop in ("phandle", "linux,phandle"):
                    continue
                if get(current, path, prop, "bx") != get(merged, path, prop, "bx"):
                    raise ValueError(f"{blob.name} также изменяет {path} ({prop}). Автозамена невозможна.")


def exists(tree, path):
    return subprocess.run(["fdtget", "-p", tree, path], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def preserve_cma(tree, node, work):
    """Reproduce the board-wide CMA pool with exactly the original size in cells."""
    props = set(listing(tree, node, "-p"))
    size = get(tree, node, "size", "x")
    if (props != {"compatible", "size", "reusable", "linux,cma-default"} or listing(tree, node)
            or get(tree, node, "compatible") != "shared-dma-pool" or not size):
        raise ValueError("Оверлей также задаёт нестандартный пул CMA. Автозамена невозможна.")
    cells = ["0x" + cell for cell in size.split()]
    target = work / ("q6a-camera-cma-" + "-".join(size.split()) + ".dtbo")
    source = f"""/dts-v1/; /plugin/;
        / {{ metadata {{
            title = "Keep camera CMA pool"; compatible = "radxa,dragon-q6a"; category = "camera";
            description = "Retain shared DMA memory when replacing a camera.";
        }}; }};
        &{{/reserved-memory}} {{ linux,cma {{
            compatible = "shared-dma-pool"; size = <{' '.join(cells)}>; reusable; linux,cma-default;
        }}; }};
    """
    subprocess.run(["dtc", "-@", "-O", "dtb", "-o", target, "-"], input=source, text=True, check=True)
    return target
