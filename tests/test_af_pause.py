"""Run the packaged autofocus state machine with synthetic frame inputs."""

import subprocess
import tempfile
import unittest
from pathlib import Path


TESTS = Path(__file__).resolve().parent
RECIPE = TESTS.parent / "target/sbc/radxa_dragon_q6a/libcamera"
ALGORITHMS = Path("src/ipa/simple/algorithms")


class AutofocusPauseTest(unittest.TestCase):
    def test_continuous_pause(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            # The first AF patch creates the sources. Apply subsequent changes
            # to those same files in runtime recipe order.
            recipe = (RECIPE / "build-inside.sh").read_text()
            names = recipe.split("patches=(", 1)[1].split(")", 1)[0].split()
            for name in names:
                subprocess.run(
                    ["git", "apply", f"--include={ALGORITHMS}/af.*", RECIPE / name],
                    cwd=work, check=True,
                )
            fixture = TESTS / "af"
            binary = work / "af_pause"
            subprocess.run(
                ["c++", "-std=c++17", "-I", fixture, "-I", work / ALGORITHMS,
                 work / ALGORITHMS / "af.cpp", fixture / "af_pause.cpp", "-o", binary],
                cwd=work, check=True,
            )
            subprocess.run([binary], cwd=work, check=True)
