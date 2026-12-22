# IMX519 preview with GPU denoising

This optional Linux viewer compares the original and filtered RGB image
from one IMX519. It uses libcamera, SDL2 and OpenGL ES 3. It runs from
a source checkout independently of `deploy.sh`. See [issue #9](https://github.com/pOmelchenko/camera_imx519/issues/9).

## Build and test

Install a C++17 compiler, Make, pkg-config and development files for
libcamera, SDL2 and GLES. From the repository root in a graphical session,
run the following commands. The synthetic test needs a working ES 3
context with a renderable half-float texture. It does not open a camera.

```sh
cd target/sbc/radxa_dragon_q6a
make demo
make check
```

The test measures noise reduction on static and moving patterns, dark
detail, bias and outlier rejection. CI runs it with Mesa software rendering
under Xvfb. The [original Q6A GPU results](https://github.com/pOmelchenko/camera_imx519/blob/93c6e57ca556b0f96ca250a1414a4347fc280b2b/target/sbc/radxa_dragon_q6a/validation/2026-10-11.json)
describe a separate run on the board.

## View a live camera

Use the installed camera profile. Close other capture applications first.
With exactly one IMX519, omit the camera option. Otherwise copy its full
ID from the first command and add `--camera=ID` to the second.

```sh
sh tools/preview.sh --list-cameras
sh tools/preview.sh --compare --frames=600 --snapshot=build/preview.ppm
```

The viewer requests 1920 × 1080. Check the negotiated size and stride in
`STREAM`. In comparison mode the left side shows the input and the right
side shows the filtered image. Press **C** to switch views, **N** to
toggle filtering, **1–3** to change strength, **F** for full screen and
**Q** or **Esc** to exit. Omit both `--frames` and `--snapshot` for an
interactive session.

Read `RESULT` after the run. `frames` counts displayed frames.
`dropped` counts valid older frames skipped to keep the view current.
`errors` counts failed captures, including superseded requests. Check all
three before comparing with the
[October CAM3 record](../validation/cam3-2026-10-11.json). That run used
a 400 kHz experimental configuration. The [current CAM3 guide](../../../../docs/guides/sbc/radxa_dragon_q6a.md)
documents the 100 kHz profile separately.

## Source

The [archived IMX519 viewer](https://github.com/pOmelchenko/camera_imx519/blob/93c6e57ca556b0f96ca250a1414a4347fc280b2b/target/sbc/radxa_dragon_q6a/demo/imx519-demo.cpp)
was adapted from the [AR0234 viewer](https://github.com/pOmelchenko/camera_ar0234/blob/019ef0ab11345eaf0ee44bddd44cef9c89b72957/target/sbc/radxa_dragon_q6a/demo/ar0234-demo.cpp).
See the [MIT license](../LICENSE.MIT) and [original source manifest](https://github.com/pOmelchenko/camera_imx519/blob/93c6e57ca556b0f96ca250a1414a4347fc280b2b/target/sbc/radxa_dragon_q6a/sources.json).
