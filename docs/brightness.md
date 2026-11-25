# Thor brightness calibration

The panel drivers expose relative optical output through the existing
backlight ranges: top 0..3413, bottom 0..65535. Both report `scale=linear`.
The drivers invert measured light/DBV tables with integer linear interpolation.

Tables are specific to the Thor panel descriptors. They derive from the
2026-11-25 full RAW sweeps (ISO50, 1/160s), dark-subtracted and independently
normalized at maximum.

Top-panel hardware readback is translated back to logical units. The bottom
panel has no verified hardware readback; its callback reports the most recent
successful logical setting rather than introducing an unverified DCS read.

The sysfs `brightness` value represents logical brightness rather than raw
panel DBV.

## Matched brightness in userspace

The full-range RAW sweeps measured black-subtracted maximum signals of
382.11806 DN for the top panel and 302.44236 DN for the bottom panel, using
ISO 50 and a 1/160 s exposure. Their ratio is 1.26344:1.

For a shared matched-brightness control `p` in the range 0..100, use:

```text
bottom_fraction = p / 100
top_fraction    = bottom_fraction * 302.44236 / 382.11806

bottom_brightness = round(bottom_max_brightness * bottom_fraction)
top_brightness    = round(top_max_brightness * top_fraction)
```

Read each `max_brightness` from sysfs. With the current ranges, shared 100%
sets the bottom panel to 65535 and the top panel to approximately 2701
(79.149% of its logical range). Shared 50% sets approximately 32768 and
1351, respectively. Shared 0% turns both panels off.

Apply this conversion only when both backlights report `scale=linear`.
Do not apply the old DBV response curves again: the drivers already invert
those tables. If the UI uses a nonlinear slider response, apply that response
once to the shared target before the per-panel conversion above.

The shared control uses the bottom panel's maximum as its 100% reference.
Independent panel controls retain access to each panel's full hardware range,
including top brightness 3413. Thus a shared matched 100% and an independent
top-panel 100% are distinct settings and should be labeled accordingly.

## Measurement fits

For plotting the original DBV sweeps, use the endpoint-constrained cubic
`y = 3*c1*x*(1-x)^2 + 3*c2*x^2*(1-x) + x^3`, where `x=p/100` and
`y` is light output divided by that panel's measured maximum:

| Panel | c1 | c2 | RMS error (% of maximum) |
| --- | --- | --- | --- |
| Top | 0.01013681 | 0.18295138 | 0.449 |
| Bottom | 0.31921968 | 0.58667316 | 0.737 |

These monotonic fits pass through both `(0,0)` and `(100,100%)`. The previous
offset-power fits did not pass through zero because of their constant term;
that was a model limitation, not evidence of a discontinuity. The interval
between 0% and 1% has no intermediate measurements. The driver continues to
use the measured LUT, not this plotting approximation.
