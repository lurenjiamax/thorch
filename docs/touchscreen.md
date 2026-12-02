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
the cause of the original missing UP.

Installed kernel and matching headers on 2026-12-02; TME and dump-debug DKMS
built successfully and the boot payload passed validation. After correcting a
stale DTB in the initial build export, reboot confirmed `7.1.2-thorch50`, both
controllers bound to `edt_ft5x06`, and absence of `no-regmap-bulk-read` in the
live lower-screen node. The user subsequently tested this candidate and reported
no issues. Exact gesture coverage and suspend/resume coverage were not recorded;
latency improvement remains a theoretical estimate, not a measured result.
