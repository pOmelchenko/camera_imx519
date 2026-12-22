# Comparing focus on a fixed scene

## Print and align

Print one [target](README.md) per A4 sheet in landscape orientation.
Choose **Actual size** at 100% and disable automatic scaling. Measure the
100 mm reference on the flat chart or the millimetre chart before use.
If the scale is wrong, correct the printer settings and print again.

Mount the flat chart on a rigid, matte surface parallel to the sensor.
Compare centre and corner crops separately. For the folded AF target,
face the centre target squarely towards the lens and incline the ruler
by 45° to that plane. At this angle, √2 mm on the paper spans 1 mm in
depth. The pitch of the marks alone cannot establish focus accuracy.

## Compare repeated trials

Fix the camera position, framing, light, exposure, gain and processing.
Record the distance, target, focus mode and lens codes. Start on the near
side, trigger one scan and save a frame after settling. Repeat from the
far side. Take several pairs and a manual sweep around the selected
position. Read the ruler separately to estimate the direction of error.

From the Q6A directory, compare a fixed crop of 8-bit binary PPM images
from `cam` with the same dimensions. The four values specify the left
edge, top edge, width and height as fractions of the frame.

```sh
python3 score-focus.py --roi 0.25 0.25 0.5 0.5 near.ppm auto.ppm far.ppm
```

The [scorer](../score-focus.py) averages squared green-channel differences
to the right and below each sample, then divides by the squared mean
green level with a floor of one. The last row and column of the image
cannot start a difference. A higher score indicates stronger local
gradients. Noise, sharpening or a change of exposure can also raise the
score. Compare the distributions across repeated trials and inspect
the images before drawing a conclusion. The score has no physical units.
