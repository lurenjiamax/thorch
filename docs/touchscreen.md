# Thor touchscreen candidate

Thor50 keeps the top FT5426 path unchanged and enables the upstream bulk-read
path for the bottom FT5452, retaining the existing 100 kHz I2C setting. This
removes the per-byte report transactions as an experiment, not a verified
resolution of the hub compatibility issue that motivated the old workaround.
No report-rate, sensitivity or coordinate-range registers are changed.

FT5452 zero-contact reports release every input slot before synchronizing
pointer emulation. This recovers the observed stale slot/BTN_TOUCH state.
Failed reads never enter this recovery path. Other controller models retain
their existing release handling. Out-of-range contact IDs are ignored.

Hardware acceptance remains required: multi-finger release, held fingers,
edge coordinates, read errors and suspend/resume. Bulk reads do not establish
the cause of the original missing UP. This candidate is not yet installed.
