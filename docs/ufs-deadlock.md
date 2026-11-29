# UFS query / clock-scaling deadlock

## Reproduce on the device

Requirements: root, Python 3, fio, a supported UFS controller with clock scaling
enabled, and an evidence directory on a different storage device. Close apps
using UFS first. On an affected kernel this can stop **all UFS I/O** and require
a forced reboot; the script never reboots automatically. It reads the block
device and health descriptors, without mounting it, writing it, or exporting
partition contents.

The reproducer is a local diagnostic tool, not part of the repository or image.
On the verified Thor device (SD root filesystem), its installed local copy is:

```sh
sudo python3 /usr/local/libexec/thorch/reproduce-ufs-deadlock.py \
  --device /dev/sda17 \
  --host /sys/bus/platform/devices/1d84000.ufshc \
  --devfreq /sys/class/devfreq/1d84000.ufshc \
  --seconds 180 \
  --output /var/log/thorch/ufs-repro-before \
  --acknowledge-deadlock
```

Use a new output directory for each run. Increase `--seconds` to 600 for
post-fix coverage. Frequencies default to the supported Thor 75/300 MHz pair;
other devices must supply their supported low/high pair with `--frequencies`.

The controller runs independent query and scaling workers, alternating UFS
frequency requests every 100 ms alongside bursty read-only direct I/O. Worker
completion counters are aggregated rather than logged per operation. A 20s
lack of progress records stacks and reports failure. Blocked kernel tasks may
remain despite signals; their PIDs are reported. The original governor is
restored on a clean exit, but restoration is not attempted after a deadlock.
Exit 0 means the bounded run completed, not that a race is impossible.

## Confirmed Thor48 failure

Read-only I/O with natural scaling completed 180s and 8,304 management queries,
but exercised few frequency transitions. Forced scaling reproduced the stall
after about 32s, 1,301 queries and 278 completed scaling requests. No game,
device-mapper target or mounted userdata filesystem was needed.

The management thread holds the reader side of `clk_scaling_lock` while waiting
in `blk_execute_rq()`. The scaling thread has quiesced the shared tagset and
waits for the writer side. The queued command cannot dispatch; neither side
can finish. Disassembly of the running kernel confirms that the blocked
`ufshcd_devfreq_scale+0x7c` is the return address of `down_write()`.

## Upstream provenance and fix

The enabling change is upstream
[`08b12cda6c44`](https://git.kernel.org/torvalds/c/08b12cda6c44dc015bcc152613c35ee0ae8f37b9),
"scsi: ufs: core: Switch to scsi_get_internal_cmd()", introduced in Linux 6.19.
It dispatches internal commands through the pseudo SCSI device's queue, which
shares the host tagset. This is an upstream UFS regression inherited by our
7.1.2 baseline, not an algorithm in the userdata converter or mapper.

Thor49 backports
[`2327df6d2a29`](https://git.kernel.org/torvalds/c/2327df6d2a290af62a6da21b2ad301848bb86002),
"scsi: ufs: core: Fix a deadlock between clock scaling and device commands",
included in Linux v7.4-rc1. Git ancestry checks confirm the enabling commit is
absent from v6.18 and present in v6.19, and the fix is absent from v7.3 and
present in v7.4-rc1. See the
[patch and discussion](https://lore.kernel.org/all/20261016124608.46-1-26rote@gmail.com/).

Acquire `wb_mutex` and `clk_scaling_lock` before quiescing; unquiesce before
releasing them. Apply the corresponding ordering to pause/resume command
processing and failure unwind paths. This preserves clock scaling and queue
draining rather than disabling them or extending request timeouts.

The related upstream error-handler fix `b52d695d0620` addresses another path;
it is not a substitute for this clock-scaling fix. Post-fix hardware verification
must repeat the reproducer and confirm worker progress and governor restoration.

## Thor49 hardware verification — 2026-11-29

Installed matching kernel and native headers, successfully built TME DKMS,
validated the boot payload, and rebooted into `7.1.2-thorch49`.
The standalone reproducer passed 600 seconds: 24,702 management queries,
5,322 completed frequency-setting requests and 44,888,358,912 read bytes
(fio error 0). Devfreq reported 5,325 total transitions after the run;
`simple_ondemand` was restored and no worker PIDs remained.
Evidence is in `artifacts/ufs-stall-20261129/ufs-repro-after49/`.

This exceeds the Thor48 failure coverage (about 32 seconds, 1,301 queries,
278 scaling requests), but does not prove all UFS races are absent. The run
did not mount userdata or validate its encrypted filesystem/converter path.
The boot journal also contains non-UFS SMMU, firmware, audio and USB errors;
this result does not establish those unrelated paths as regression-free.
