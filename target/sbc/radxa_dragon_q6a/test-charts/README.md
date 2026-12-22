# Printable IMX519 focus targets

Use the [flat chart](Mira600dpi_A4_landscape_100pct.pdf) to compare detail
across the field. For repeatability at the centre, print either the
[original focus scale](AFTestChart300dpi_A4_landscape_100pct.pdf) or the
[scale with 1 mm depth marks](AFTestChart_1mm_depth_45deg_A4_100pct.pdf).
Follow the [setup and scoring guide](INSTRUCTIONS.md) before comparing frames.
See [issue #10](https://github.com/pOmelchenko/camera_imx519/issues/10).

## Provenance and print size

The owner supplied the [archived chart set](https://github.com/pOmelchenko/camera_imx519/tree/d8e0258fc0d557f7da85dc606529c9321a048ec5/target/sbc/radxa_dragon_q6a/test-charts) on 2026-09-26.
The original DOC and PNG files are unchanged. The DOC metadata credits
Victor Savushkin. The charts identify Fotosav. Its [resolution chart](https://www.fotosav.ru/articles/faq/lens/lensvs.aspx)
and [focus target](https://www.fotosav.ru/articles/faq/back_focus/back_focus_testing.aspx)
pages provide background. The original download URLs are unknown.

| Chart | Supplied files | Image at actual size |
| --- | --- | --- |
| Flat | [DOC](Mira600dpi.doc) · [PNG](Mira600dpi.png) | 6376 × 4252 pixels at 600 dpi, 269.9 × 180.0 mm |
| Focus | [DOC](AFTestChart.doc) · [PNG](AFTestChart300dpi.png) | 2884 × 1781 pixels at 300 dpi, 244.2 × 150.8 mm |

All three PDFs are A4 landscape. The flat PDF is the supplied export.
The first generator embeds the indexed PNG without resampling. The
millimetre version redraws the scale, bars, target and folding tabs as
vectors. Both generators use the Python standard library. Run these
commands from this directory to regenerate the two AF PDFs in place.

```sh
python3 make-af-pdf.py
python3 make-af-mm-pdf.py
shasum -a 256 -c SHA256SUMS
```

The [manifest](SHA256SUMS) covers the four originals and all three PDFs.
The package tests regenerate the two AF PDFs in a temporary directory.
