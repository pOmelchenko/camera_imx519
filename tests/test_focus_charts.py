"""Offline checks for the archived charts and P6 focus metric."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


Q6A = Path(__file__).resolve().parents[1] / "target/sbc/radxa_dragon_q6a"
CHARTS = Q6A / "test-charts"


class FocusCharts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def test_supplied_assets_and_print_files(self):
        rows = (CHARTS / "SHA256SUMS").read_text().splitlines()
        self.assertEqual(len(rows), 7)
        for row in rows:
            expected, name = row.split()
            with self.subTest(file=name):
                self.assertEqual(hashlib.sha256((CHARTS / name).read_bytes()).hexdigest(), expected)

    def test_regenerate_af_pdfs(self):
        for name in ("AFTestChart300dpi.png", "make-af-pdf.py", "make-af-mm-pdf.py"):
            shutil.copyfile(CHARTS / name, self.work / name)
        for script, pdf in (("make-af-pdf.py", "AFTestChart300dpi_A4_landscape_100pct.pdf"),
                            ("make-af-mm-pdf.py", "AFTestChart_1mm_depth_45deg_A4_100pct.pdf")):
            with self.subTest(script=script):
                subprocess.run([sys.executable, self.work / script], cwd=self.work,
                               capture_output=True, check=True)
                self.assertEqual((self.work / pdf).read_bytes(), (CHARTS / pdf).read_bytes())

    def score(self, *args):
        return subprocess.run([sys.executable, Q6A / "score-focus.py", *args],
                              cwd=self.work, text=True, capture_output=True)

    def test_sharpness_and_crop(self):
        for name, edge in (("flat", 0), ("edge", 100)):
            pixels = bytes(v for _ in range(4) for x in range(4)
                           for v in (0, 60 + (edge if x == 3 else 0), 0))
            (self.work / name).write_bytes(b"P6\n4 4\n255\n" + pixels)
        run = self.score("--roi", "0", "0", "1", "1", "flat", "edge")
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(result["best"], "edge")
        self.assertEqual(result["results"][0]["normalized_energy"], 0)
        self.assertAlmostEqual(result["results"][1]["normalized_energy"], 10000 / 3 / 60**2)
        crop = self.score("--roi", "0", "0", ".5", "1", "edge")
        self.assertEqual(json.loads(crop.stdout)["results"][0]["normalized_energy"], 0)

    def test_invalid_input(self):
        for size in (2, 3):
            (self.work / str(size)).write_bytes(
                f"P6\n{size} {size}\n255\n".encode() + bytes(3 * size**2))
        sizes = self.score("--roi", "0", "0", "1", "1", "2", "3")
        self.assertIn("matching dimensions", sizes.stderr)
        (self.work / "short").write_bytes(b"P6\n2 2\n255\nabc")
        self.assertIn("incomplete frame", self.score("short").stderr)
        invalid = self.score("--roi", "0.95", "0", ".2", "1", "short")
        self.assertIn("ROI must lie within", invalid.stderr)
