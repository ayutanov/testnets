#!/usr/bin/env python3
"""Opt-in auto Enter for Herdr Desktop (hc 0.1.22)."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

ROOT = Path.home() / '.local' / 'state' / 'herdr-auto-approve'
FLAG = ROOT / 'enabled'
LOG = ROOT / 'activity.log'


def log(message):
    print(time.strftime('%Y-%m-%d %H:%M:%S'), message, flush=True)


def hc_path():
    hc = shutil.which('hc')
    if not hc:
        raise RuntimeError('hc not found in PATH; run from the same shell as hc ls')
    return hc


def terminals(hc):
    result = subprocess.run([hc, 'ls', '--json'], check=True,
                            capture_output=True, text=True, timeout=5)
    return json.loads(result.stdout)['terminals']


def candidate(t, remote):
    addr = t.get('address', '')
    s = t.get('status')
    if not isinstance(s, dict) or t.get('state') != 'live':
        return None
    if s.get('state') != 'blocked' or s.get('kind') == 'auth':
        return None
    if not re.fullmatch(r't\d+' if not remote else r'(?:[^/]+/)?t\d+', addr):
        return None
    return (addr, t['created_ms'], t.get('turn', 0), t.get('status_ms'))


def worker(hc, remote, minutes, lockfd):
    # The inherited descriptor holds an exclusive lock for this process's lifetime.
    os.set_inheritable(lockfd, False)
    seen = set()
    deadline = time.monotonic() + minutes * 60
    log('ON; scope=' + ('local+remote' if remote else 'local'))
    try:
        while FLAG.exists() and time.monotonic() < deadline:
            snapshot = terminals(hc)
            for t in snapshot:
                key = candidate(t, remote)
                if key is None or key in seen:
                    continue
                # Recheck after a short delay to avoid stale prompts.
                time.sleep(0.5)
                if not FLAG.exists() or time.monotonic() >= deadline:
                    break
                fresh = terminals(hc)
                if not any(candidate(x, remote) == key for x in fresh):
                    continue
                if not FLAG.exists() or time.monotonic() >= deadline:
                    break
                seen.add(key)  # Never retry an ambiguous/failed key delivery.
                log(f'Enter attempt: {key[0]} turn={key[2]}')
                subprocess.run([hc, 'keys', key[0], 'enter'], check=True,
                               capture_output=True, text=True, timeout=5)
                log(f'Enter sent: {key[0]} turn={key[2]}')
            time.sleep(1)
    except Exception as exc:
        log(f'Stopped on error: {exc}')
    finally:
        FLAG.unlink(missing_ok=True)
        log('OFF')
        os.close(lockfd)


def acquire(handle):
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', default='toggle',
                        choices=['toggle', 'on', 'off', 'status', 'preview'])
    parser.add_argument('--minutes', type=int, default=30)
    parser.add_argument('--include-remote', action='store_true')
    args = parser.parse_args()
    if args.minutes <= 0:
        parser.error('--minutes must be positive')
    os.umask(0o077)
    ROOT.mkdir(parents=True, exist_ok=True)
    if args.action == 'preview':
        for t in terminals(hc_path()):
            key = candidate(t, args.include_remote)
            if key:
                print(f'{key[0]} turn={key[2]} kind={t["status"].get("kind")}')
        return
    with (ROOT / 'control.lock').open('a') as ctl:
        fcntl.flock(ctl, fcntl.LOCK_EX)
        with (ROOT / 'worker.lock').open('a') as lock:
            free = acquire(lock)
            if args.action == 'status':
                print('OFF' if free else ('ON' if FLAG.exists() else 'STOPPING'))
                return
            if args.action == 'off' or (args.action == 'toggle' and not free):
                FLAG.unlink(missing_ok=True)
                deadline = time.monotonic() + 12
                while not free and time.monotonic() < deadline:
                    time.sleep(0.1)
                    free = acquire(lock)
                print('OFF' if free else 'STOPPING; check status again')
                return
            if not free:
                print('ON' if FLAG.exists() else 'STOPPING')
                return
            hc = hc_path()
            terminals(hc)  # Validate connection before enabling.
            FLAG.touch()
            fd = lock.fileno()
            cmd = [sys.executable, str(Path(__file__).resolve()), '_worker',
                   hc, str(int(args.include_remote)), str(args.minutes), str(fd)]
            try:
                with LOG.open('a') as output:
                    subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                     stdout=output, stderr=output,
                                     start_new_session=True, pass_fds=(fd,))
            except Exception:
                FLAG.unlink(missing_ok=True)
                raise
            print(f'ON ({args.minutes} min; ' + ('local+remote)' if args.include_remote else 'local sessions)'))


if __name__ == '__main__':
    if len(sys.argv) == 6 and sys.argv[1] == '_worker':
        worker(sys.argv[2], bool(int(sys.argv[3])), int(sys.argv[4]), int(sys.argv[5]))
    else:
        try:
            main()
        except Exception as exc:
            print(f'Error: {exc}', file=sys.stderr)
            sys.exit(1)
