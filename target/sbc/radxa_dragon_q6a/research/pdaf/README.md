# Phase capture on the Dragon Q6A

[Issue #11](https://github.com/pOmelchenko/camera_imx519/issues/11) preserves a September 2026 experiment on
CAM3/J7 with IMX519, AK7375, Ubuntu 24.04.4 and kernel `7.0.11-6-qcom`.
The operator loaded a temporary CAMSS module in memory. The
[current package](../../README.md) uses stock CAMSS on a different kernel.
Its installer and runtime build leave this experiment untouched.

## What was measured

| Capture | Samples | Result on this fixture |
| --- | --- | --- |
| [Embedded + phase](evidence/2026-09-25-pdaf-five-modes.json) | 16 sequence pairs per mode | 4656×3496, 3840×2160, 2328×1748, 1920×1080 and 1280×720 at about 9, 18, 30, 60 and 80 fps |
| [RAW + phase](evidence/2026-09-25-concurrent-raw-phase-five-modes.json) | Four seconds of RAW and two seconds of phase per mode | RAW continued after the phase stream stopped in every short trial |
| [Focus sweep](evidence/2026-09-25-snapshot-pdaf.json) | Separate captures at several lens positions | A static-scene reference for phase and sharpness |
| [In-stream focus](evidence/2026-09-25-libcamera-pdaf.json) | 360 frames each for Auto and Continuous | On one lit, fixed scene the lens reached raw codes 1788 and 1766. An earlier mixed-depth scene triggered contrast fallback |

The focus record separates the initial `pdaf4` trials from a later
`pdaf5` smoke test. Raw lens codes depend on the fixture. The separate
[9,000-frame RGB run](https://github.com/pOmelchenko/camera_imx519/blob/d8e0258fc0d557f7da85dc606529c9321a048ec5/docs/guides/sbc/radxa_dragon_q6a.md)
used contrast autofocus on stock CAMSS. It provides no duration evidence
for phase detection. No trial here establishes simultaneous RAW,
embedded and phase capture or moving-subject tracking.

## Inspect the records offline

Run the following command at the repository root with Python 3 and Git.

```sh
python3 -m unittest discover -s tests -p test_pdaf_records.py -v
```

The tests check the archived bytes, both mode tables and the focus
record. They exercise packet decoding and timestamp pairing on synthetic
data. Original frame dumps stay outside Git. With a matching private
capture, set `run` and `raw_run` to the two capture directories and run
the following commands here. Use the actual image width for each trial.

```sh
python3 analyze-meta.py "$run/embedded" --image-width 1920
python3 analyze-phase.py "$run/phase" --center
python3 pair-meta.py "$run/embedded" "$run/phase"
python3 pair-image-phase.py "$raw_run"
```

[Embedded and phase pairing](evidence/2026-09-25-dual-meta-pairing.json)
uses common sequence numbers. [RAW and phase pairing](evidence/2026-09-25-image-phase-pairing.json)
uses nearest V4L2 completion timestamps and checks for a unique match
and a consistent sequence offset. Completion times include transfer
latency. Do not equate them with exposure times.

## Source and limits

The [patch](camss-pdaf.patch) targets
[Radxa kernel 657c0f7](https://github.com/radxa/kernel/tree/657c0f722940cd9d3b51abfa7383655ec7d2c795/drivers/media/platform/qcom/camss).
Run `git -C "$kernel_checkout" apply --check "$PWD/camss-pdaf.patch"`
here against a clean copy of that revision. The patch routes embedded
data (VC0, DT 0x12) to RDI1 and phase data (VC0, DT 0x36) to RDI2
alongside RAW10 on RDI0.

The three Linux C utilities set pad formats, capture MET8 samples and
record RAW timestamps. They require the experimental graph and matching
headers. Use fresh output directories. See the [build notes](https://github.com/pOmelchenko/camera_imx519/blob/d8e0258fc0d557f7da85dc606529c9321a048ec5/target/sbc/radxa_dragon_q6a/research/pdaf-bringup.md),
[historical setup](https://github.com/pOmelchenko/camera_imx519/blob/d8e0258fc0d557f7da85dc606529c9321a048ec5/target/sbc/radxa_dragon_q6a/kernel/prepare-phase.sh) and
[raw capture sequence](https://github.com/pOmelchenko/camera_imx519/blob/d8e0258fc0d557f7da85dc606529c9321a048ec5/target/sbc/radxa_dragon_q6a/kernel/capture-raw-phase.sh).
The [archive](https://github.com/pOmelchenko/camera_imx519/tree/d8e0258fc0d557f7da85dc606529c9321a048ec5/target/sbc/radxa_dragon_q6a/kernel) retains the original activation
and rollback scripts. A reboot restored the packaged module on this fixture.

Before considering deployment, repeat near/far transitions, measure
low-confidence fallback, run all five modes with color and metadata for
five minutes each, and test independent stream stops, interrupted capture,
restart and rollback. See the [qualification plan](https://github.com/pOmelchenko/camera_imx519/blob/d8e0258fc0d557f7da85dc606529c9321a048ec5/docs/development/00214-qualify-q6a-imx519-pdaf.md),
[deferred pause finding](https://github.com/pOmelchenko/camera_imx519/blob/d8e0258fc0d557f7da85dc606529c9321a048ec5/docs/development/q6a-pdaf-deferred-pause.md),
[#7](https://github.com/pOmelchenko/camera_imx519/issues/7) and [#12](https://github.com/pOmelchenko/camera_imx519/issues/12).
