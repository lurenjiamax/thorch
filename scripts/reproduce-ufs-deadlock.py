#!/usr/bin/env python3
"""Reproduce UFS query/scaling deadlocks using read-only block I/O.

Run on the device as root. A vulnerable kernel may require a forced reboot.
The script never reboots, writes the tested block device, or prints its data.
"""
import argparse
import json
import os
from pathlib import Path
import selectors
import shutil
import signal
import subprocess
import sys
import time


def emit(value):
    print(json.dumps(value), flush=True)


def worker(args):
    if args.worker == 'query':
        path = args.host / 'health_descriptor/life_time_estimation_a'
        while True:
            path.read_text()
            os.write(1, b'.')
            time.sleep(.02)
    else:
        while True:
            for frequency in args.frequencies:
                (args.devfreq / 'userspace/set_freq').write_text(str(frequency))
                os.write(1, b'.')
                time.sleep(.1)


def evidence(directory, pids):
    lines = []
    for name in ('version', 'uptime', 'pressure/io', 'diskstats'):
        try:
            lines.extend([name, (Path('/proc') / name).read_text()])
        except OSError as error:
            lines.append(str(error))
    for pid in pids:
        try:
            for task in (Path('/proc') / str(pid) / 'task').iterdir():
                lines.extend([str(task), (task / 'status').read_text(),
                              (task / 'stack').read_text()])
        except OSError as error:
            lines.append(str(error))
    (directory / 'stacks.txt').write_text('\n'.join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device', required=True, type=Path)
    parser.add_argument('--host', required=True, type=Path, help='UFS controller sysfs directory')
    parser.add_argument('--devfreq', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path,
                        help='New evidence directory on a different storage device, e.g. SD rootfs')
    parser.add_argument('--seconds', type=int, default=180)
    parser.add_argument('--stall-seconds', type=int, default=20)
    parser.add_argument('--frequencies', nargs=2, type=int, default=[75000000, 300000000])
    parser.add_argument('--acknowledge-deadlock', action='store_true')
    parser.add_argument('--worker', choices=['query', 'scale'], help=argparse.SUPPRESS)
    args = parser.parse_args()
    if os.geteuid() or not args.acknowledge_deadlock:
        parser.error('Requires root and --acknowledge-deadlock; vulnerable kernels can hang all UFS I/O')
    if args.seconds < 1 or args.stall_seconds < 5:
        parser.error('seconds must be positive and stall-seconds at least 5')
    if args.worker:
        worker(args)
        return 0
    if not shutil.which('fio') or not args.device.is_block_device():
        parser.error('Requires fio and an existing block device')
    supported = {int(x) for x in (args.devfreq / 'available_frequencies').read_text().split()}
    if not set(args.frequencies) <= supported:
        parser.error('Requested frequencies are not supported by this controller')
    if (args.host / 'clkscale_enable').read_text().strip() != '1':
        parser.error('UFS clock scaling must already be enabled')
    args.output.mkdir(parents=True, exist_ok=False)
    # Refuse evidence storage on the tested UFS host, including its dm children.
    def physical_leaves(device, visited=None):
        visited = set() if visited is None else visited
        node = Path('/sys/dev/block') / device
        node = node.resolve()
        if node in visited:
            return set()
        visited.add(node)
        slaves = list((node / 'slaves').glob('*'))
        if slaves:
            return set().union(*(physical_leaves(x.joinpath('dev').read_text().strip(), visited)
                                 for x in slaves))
        return {node}
    output_dev = args.output.stat().st_dev
    leaves = physical_leaves(f'{os.major(output_dev)}:{os.minor(output_dev)}')
    if any(str(args.host.resolve()) in str(x) for x in leaves):
        parser.error('Evidence output must not reside on the tested UFS controller')
    old_governor = (args.devfreq / 'governor').read_text().strip()
    metadata = dict(kernel=os.uname().release, boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                    device=str(args.device), host=str(args.host), old_governor=old_governor,
                    seconds=args.seconds, frequencies=args.frequencies)
    (args.output / 'run.json').write_text(json.dumps(metadata, indent=2)+'\n')
    (args.output / 'transitions-before.txt').write_text((args.devfreq / 'trans_stat').read_text())
    children = []
    counts = {'query': 0, 'scale': 0}
    last = {key: time.monotonic() for key in counts}
    result = 'error'
    fio = None
    sel = selectors.DefaultSelector()
    errors = (args.output / 'workers.log').open('w')
    def interrupt(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    try:
        (args.devfreq / 'governor').write_text('userspace')
        for kind in counts:
            proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()),
                                     *sys.argv[1:], '--worker', kind],
                                    stdout=subprocess.PIPE, stderr=errors, start_new_session=True)
            os.set_blocking(proc.stdout.fileno(), False)
            sel.register(proc.stdout, selectors.EVENT_READ, kind)
            children.append(proc)
        fio = subprocess.Popen(['fio', '--name=ufs-readonly-repro', '--readonly',
                                '--filename='+str(args.device), '--rw=randread', '--bs=128k',
                                '--iodepth=8', '--ioengine=libaio', '--direct=1', '--time_based',
                                '--runtime='+str(args.seconds), '--size=1G', '--thinktime=20ms',
                                '--thinktime_blocks=16', '--group_reporting', '--output-format=json',
                                '--output='+str(args.output / 'fio.json')],
                               stdout=errors, stderr=errors, start_new_session=True)
        start = report = time.monotonic()
        while True:
            for key, _ in sel.select(timeout=1):
                data = os.read(key.fd, 4096)
                if not data:
                    raise RuntimeError(f'{key.data} worker exited; inspect workers.log')
                counts[key.data] += len(data)
                last[key.data] = time.monotonic()
            now = time.monotonic()
            if any(now-stamp > args.stall_seconds for stamp in last.values()):
                result = 'stalled'
                break
            if any(child.poll() is not None for child in children):
                raise RuntimeError('A worker exited unexpectedly')
            if fio.poll() is not None:
                result = 'passed' if fio.returncode == 0 else 'error'
                break
            if now-start > args.seconds+args.stall_seconds:
                result = 'stalled'
                break
            if now-report >= 5:
                emit({'current': min(int(now-start), args.seconds), 'total': args.seconds,
                      'unit': 's', 'message': f"queries={counts['query']}, scales={counts['scale']}"})
                report = now
    except KeyboardInterrupt:
        result = 'interrupted'
    finally:
        processes = children + ([fio] if fio is not None else [])
        if result != 'passed':
            evidence(args.output, [p.pid for p in processes])
        for proc in processes:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
        # Do not let a D-state worker or its inherited streams trap the controller.
        for proc in processes:
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
                result = 'stalled'
        if result != 'stalled':
            # Bound restoration too: a wedged devfreq lock must not hang reporting.
            restore = subprocess.Popen([sys.executable, '-c',
                                        'from pathlib import Path; import sys; Path(sys.argv[1]).write_text(sys.argv[2])',
                                        str(args.devfreq / 'governor'), old_governor],
                                       stdout=errors, stderr=errors, start_new_session=True)
            try:
                restore.wait(timeout=5)
                if restore.returncode:
                    result = 'restore-error'
            except subprocess.TimeoutExpired:
                os.killpg(restore.pid, signal.SIGKILL)
                result = 'stalled'
        remaining = [p.pid for p in processes if p.poll() is None]
        summary = dict(result=result, completed=counts, remaining_pids=remaining,
                       governor_restored=result not in ('stalled', 'restore-error'))
        (args.output / 'result.json').write_text(json.dumps(summary, indent=2)+'\n')
        emit(summary)
        errors.close()
        sel.close()
    return 0 if result == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
