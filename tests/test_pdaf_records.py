"""Offline checks for Q6A experiment records and packet processing."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "target/sbc/radxa_dragon_q6a/research/pdaf"
MODES = {"4656x3496": 9, "3840x2160": 18, "2328x1748": 30,
         "1920x1080": 60, "1280x720": 80}


def record(name):
    return json.loads((KIT / "evidence" / f"2026-09-25-{name}.json").read_text())


class PhaseRecords(unittest.TestCase):
    def test_archived_evidence_and_patch(self):
        manifest = (KIT / "SHA256SUMS").read_text().splitlines()
        self.assertEqual(len(manifest), 7)
        for row in manifest:
            expected, name = row.split()
            with self.subTest(path=name):
                self.assertEqual(hashlib.sha256((KIT / name).read_bytes()).hexdigest(), expected)
        result = subprocess.run(["git", "apply", "--numstat", KIT / "camss-pdaf.patch"],
                                cwd=ROOT, capture_output=True, check=True, text=True)
        self.assertEqual(len(result.stdout.splitlines()), 5)

    def test_two_distinct_capture_series(self):
        embedded = record("pdaf-five-modes")
        raw = record("concurrent-raw-phase-five-modes")
        focus = record("libcamera-pdaf")
        self.assertEqual(embedded["module_sha256"], raw["module_sha256"])
        self.assertEqual(raw["module_sha256"], focus["camss_module_sha256"])
        for series in (embedded, raw):
            self.assertCountEqual([row["mode"] for row in series["modes"]], MODES.keys())
        for row in embedded["modes"]:
            fps = MODES[row["mode"]]
            self.assertEqual(row["target_fps"], fps)
            self.assertLess(abs(row["measured_fps"] / fps - 1), 0.02)
            for key in ("embedded_frames", "phase_frames", "paired_sequences"):
                self.assertEqual(row[key], 16)
            self.assertLess(row["phase_minus_embedded_timestamp_us"]["max_absolute"], 200)
        for row in raw["modes"]:
            fps = MODES[row["mode"]]
            self.assertEqual(row["raw_frames"], 4 * fps)
            self.assertEqual(row["phase_frames"], 2 * fps)
            self.assertGreater(row["raw_frames_after_last_phase"], 0)
            bounds = row["phase_minus_raw_completion_timestamp_us"]
            self.assertLess(max(abs(bounds[k]) for k in ("min", "max")),
                            row["raw_median_period_us"] / 3)

    def test_static_scene_and_fallback(self):
        focus = record("libcamera-pdaf")
        for mode, code in (("auto", 1788), ("continuous", 1766)):
            self.assertEqual(focus[mode]["final_af_state"], "Focused")
            self.assertEqual(focus[mode]["focused_raw_code"], code)
            self.assertFalse(focus[mode]["contrast_fallback"])
        control = focus["manual_sharpness_control"]
        best = max(control["samples"], key=lambda sample: sample["normalized_energy"])
        self.assertEqual(best["raw_code"], focus["auto"]["focused_raw_code"])
        self.assertEqual(focus["fallback_trial"]["final_af_state"], "Focused")
        self.assertIn("Unstable phase", focus["fallback_trial"]["fallback_reason"])

    def test_phase_sign_and_confidence(self):
        decode = runpy.run_path(str(KIT / "analyze-phase.py"))["summarize"]
        with tempfile.TemporaryDirectory() as tmp:
            packet = Path(tmp) / "frame-0000.bin"
            packet.write_bytes(bytes(10) + bytes([2, 31, 252, 0, 0]) * 192)
            self.assertEqual(decode(packet)["median_phase"], -1)
            self.assertEqual(decode(packet, center=True)["qualified_regions"], 48)
            packet.write_bytes(bytes(970))
            self.assertIsNone(decode(packet)["median_phase"])
            packet.write_bytes(bytes(969))
            with self.assertRaises(ValueError):
                decode(packet)

    def test_completion_pairing(self):
        header = "sequence,timestamp_sec,timestamp_usec\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "phase").mkdir()
            (path / "embedded").mkdir()
            (path / "embedded/frames.csv").write_text(header + "0,0,0\n1,0,10000\n")
            (path / "raw-frames.csv").write_text(header + "5,0,0\n6,0,10000\n7,0,20000\n")
            phase = path / "phase/frames.csv"
            phase.write_text(header + "0,0,50\n1,0,10050\n")
            proc = subprocess.run([sys.executable, KIT / "pair-meta.py", path / "embedded",
                                   path / "phase"], check=True, capture_output=True)
            self.assertEqual(json.loads(proc.stdout)["paired_sequences"], 2)
            cmd = [sys.executable, KIT / "pair-image-phase.py", path]
            paired = json.loads(subprocess.check_output(cmd))
            self.assertEqual(paired["raw_minus_phase_sequence_offset"], 5)
            self.assertEqual(paired["raw_frames_after_last_phase"], 1)
            phase.write_text(header + "0,0,50\n1,0,60\n")
            failed = subprocess.run(cmd, capture_output=True)
            self.assertIn(b"ambiguous", failed.stderr)
