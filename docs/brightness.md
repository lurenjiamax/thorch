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
