#!/usr/bin/env python3
"""
media.py - the robotics media library (report pipeline, Dec 3, 2026).

  python3 media.py init          make ~/shadow_media/{sim,bench,real,stills} and the recording settings
  python3 media.py check         is recording ready? (ffmpeg, the sim display, settings)
  python3 media.py scan          add files you copied in by hand to the media index
  python3 media.py list [-n 20]  newest media first

Naming rule (so a file links itself to its run):
    YYYY-MM-DD_<id>_<what>.<ext>
    2026-12-03_ep018_delivery.mp4     ep018    -> memory episode 18
    2026-12-15_EXP-001_box-2m.jpg     EXP-001  -> experiment
    2026-12-20_fl003_hover.mp4        anything else is kept as a label

Sim videos are recorded automatically (shadow/media_recorder.py, started by
every run). Bench and real clips: copy them into bench/ or real/ with the
naming rule, then `media.py scan`. The library lives outside git; the NAS is
its long-term home and backup.
"""

import argparse
import json
import os
import re
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

HOME = Path.home()
MEDIA = HOME / 'shadow_media'
KINDS = ('sim', 'bench', 'real', 'stills')
DB = HOME / 'zeroGravity-rnd' / 'lab' / 'database' / 'zerogravity_rnd.db'
CONFIG = HOME / 'shadow_sim_runtime' / 'config' / 'recording.json'
NAME_RE = re.compile(r'^(\d{4}-\d{2}-\d{2})_([A-Za-z0-9-]+)_(.+)\.([A-Za-z0-9]+)$')
EXTS = {'.mp4', '.mkv', '.mov', '.webm', '.avi', '.jpg', '.jpeg', '.png'}

sys.path.insert(0, str(HOME / 'shadow_ws' / 'src' / 'shadow_drone'))
try:
    from shadow import media_recorder as rec   # one schema and one config, shared with the recorder
except Exception:
    rec = None

SCHEMA = rec.MEDIA_SCHEMA if rec else """
CREATE TABLE IF NOT EXISTS media (id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT UNIQUE NOT NULL, kind TEXT,
  episode_id INTEGER, experiment_id TEXT, started REAL, ended REAL, bytes INTEGER, status TEXT, note TEXT);
"""


def db():
    c = sqlite3.connect(str(DB), timeout=5.0)
    c.executescript(SCHEMA)
    return c


def cmd_init(a):
    for k in KINDS:
        (MEDIA / k).mkdir(parents=True, exist_ok=True)
    cfg = rec.config() if rec else None
    print(f'media library: {MEDIA} ({", ".join(KINDS)})')
    print(f'recording settings: {CONFIG}' + ('' if cfg else ' (recorder module not found)'))
    with db():
        pass
    print('media table ready in zerogravity_rnd.db')


def cmd_check(a):
    ok = True
    ff = shutil.which('ffmpeg')
    print(f"ffmpeg            {'found: ' + ff if ff else 'MISSING (sudo apt install ffmpeg)'}")
    ok &= bool(ff)
    cfg = rec.config() if rec else {}
    disp = cfg.get('display', ':99')
    up = rec.display_ok(disp) if rec else False
    print(f"sim display {disp:5} {'running' if up else 'not running (start the sim; recording only works while it is up)'}")
    print(f"recording         {'enabled' if cfg.get('enabled') else 'DISABLED in ' + str(CONFIG)}")
    print(f"saves to          {os.path.expanduser(cfg.get('dir', '~/shadow_media/sim'))}")
    try:
        st = json.loads((HOME / 'shadow_sim_runtime' / 'state' / 'recording_status.json').read_text())
        if st.get('last_error'):
            print(f"last problem      {st['last_error']}")
        if st.get('last_saved'):
            print(f"last saved        {st['last_saved']}")
    except (OSError, ValueError):
        pass
    if rec:
        for r in rec.active():
            print(f"RECORDING NOW     ep{r['episode_id']} -> {r['path']}")
    print(('ready: records every run while the sim display is up' if up else 'ready: will record once the sim is running') if ok and cfg.get('enabled') else 'not ready')


def parse_name(name):
    m = NAME_RE.match(name)
    if not m:
        return None
    d, ident, what, _ = m.groups()
    ep = re.fullmatch(r'ep(\d+)', ident)
    exp = re.fullmatch(r'(EXP|DBG)-\d{3,}', ident.upper())
    return {'date': d, 'episode_id': int(ep.group(1)) if ep else None, 'experiment_id': ident.upper() if exp else None, 'what': what}


def cmd_scan(a):
    added, bad = 0, []
    with db() as c:
        have = {r[0] for r in c.execute('SELECT path FROM media')}
        for k in KINDS:
            for p in sorted((MEDIA / k).glob('*')):
                if not p.is_file() or p.suffix.lower() not in EXTS or str(p) in have:
                    continue
                info = parse_name(p.name)
                if not info:
                    bad.append(p.name)
                    continue
                t = p.stat().st_mtime
                kind = 'still' if k == 'stills' or p.suffix.lower() in ('.jpg', '.jpeg', '.png') else k
                c.execute('INSERT INTO media (path, kind, episode_id, experiment_id, started, ended, bytes, status, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                          (str(p), kind, info['episode_id'], info['experiment_id'], t, t, p.stat().st_size, 'imported', info['what']))
                added += 1
    print(f'{added} added to the media index.')
    if bad:
        print(f'{len(bad)} skipped (name does not follow YYYY-MM-DD_<id>_<what>.<ext>):')
        for b in bad[:20]:
            print('  ', b)


def cmd_list(a):
    with db() as c:
        rows = c.execute('SELECT path, kind, episode_id, experiment_id, started, bytes, status FROM media ORDER BY started DESC LIMIT ?', (a.n,)).fetchall()
    if not rows:
        print('No media yet.')
    for p, k, ep, ex, t, b, st in rows:
        print(f"{datetime.fromtimestamp(t or 0):%d %b %H:%M}  {k or '':6} {('ep' + str(ep)) if ep else '':6} {ex or '':8} "
              f"{(b or 0) / 1e6:6.1f} MB  {st or '':9} {Path(p).name}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('init'); sub.add_parser('check'); sub.add_parser('scan')
    p = sub.add_parser('list'); p.add_argument('-n', type=int, default=20)
    a = ap.parse_args()
    {'init': cmd_init, 'check': cmd_check, 'scan': cmd_scan, 'list': cmd_list}[a.cmd](a)


if __name__ == '__main__':
    main()
