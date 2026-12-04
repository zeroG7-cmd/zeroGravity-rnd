#!/usr/bin/env python3
"""
daily_log.py - what you did each day, from the evidence (report pipeline, Dec 3, 2026).

  python3 daily_log.py                 today
  python3 daily_log.py yesterday
  python3 daily_log.py 2026-12-02
  python3 daily_log.py --days 7        the last 7 days (fills in any missing)

For one day it collects, from sources that already exist:
  commits      git log of each repo (message, files changed)
  files        files you changed in the project folders (by modified time),
               including ~/shadow_ws/scripts, which has no git history
  runs         memory_episodes started that day: pass / fail, which experiment
  sim          simulation_runs and skill_attempts that day
  experiments  experiment start/stop sessions that day
  media        videos recorded that day
  reports      reports built that day

It writes lab/logs/daily/YYYY-MM-DD.json and .md. Past days are kept once
written (rerun with --force to redo one); today is rebuilt every time.
The Reports & Evidence room runs this when you open the DAILY LOG tab, so no
cron job is needed. Counts and lists only: it never guesses how long you
worked or what something meant.
"""

import argparse
import datetime as dt
import json
import os
import sqlite3
import subprocess
from pathlib import Path

HOME = Path.home()
LAB = HOME / 'zeroGravity-rnd' / 'lab'
DB = LAB / 'database' / 'zerogravity_rnd.db'
OUT = LAB / 'logs' / 'daily'
REPORTS = LAB / 'reports'
REPOS = {'zeroGravity-rnd': HOME / 'zeroGravity-rnd',
         'shadow_drone': HOME / 'shadow_ws' / 'src' / 'shadow_drone',
         'zero-command-system': HOME / 'zero-command-system'}
WATCH = {'zeroGravity-rnd': HOME / 'zeroGravity-rnd',
         'shadow_drone': HOME / 'shadow_ws' / 'src' / 'shadow_drone',
         'shadow_ws/scripts': HOME / 'shadow_ws' / 'scripts',
         'shadow_ws/ml': HOME / 'shadow_ws' / 'ml',
         'zero-command-system': HOME / 'zero-command-system'}
SKIP_DIRS = {'.git', '__pycache__', 'build', 'install', 'log', 'logs', 'venv', 'cv_env', 'node_modules', 'datasets',
             'dist', 'database', 'runs', 'checkpoints', 'mlruns', '.cache', 'reports', 'backups', 'frames'}
SKIP_EXT = {'.pyc', '.db', '.db-journal', '.db-wal', '.db-shm', '.pt', '.onnx', '.jpg', '.png', '.mp4', '.log', '.jsonl', '.pkl', '.npz'}
MAX_FILES_PER_ROOT = 20000


def day_window(d):
    start = dt.datetime.combine(d, dt.time.min).astimezone()   # local midnight
    return start, start + dt.timedelta(days=1)


def git_commits(start, end):
    out = []
    for name, path in REPOS.items():
        if not (path / '.git').exists():
            continue
        try:
            r = subprocess.run(['git', '-C', str(path), 'log', '--all', f'--since={start.isoformat()}', f'--until={end.isoformat()}',
                                '--pretty=format:@@%h|%cI|%s', '--shortstat'], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            continue
        cur = None
        for line in r.stdout.splitlines():
            if line.startswith('@@'):
                h, t, s = line[2:].split('|', 2)
                cur = {'repo': name, 'hash': h, 'time': t, 'subject': s, 'files': 0, 'insertions': 0, 'deletions': 0}
                out.append(cur)
            elif cur and 'changed' in line:
                for part in line.split(','):
                    part = part.strip()
                    n = int(part.split()[0]) if part.split() and part.split()[0].isdigit() else 0
                    if 'file' in part:
                        cur['files'] = n
                    elif 'insertion' in part:
                        cur['insertions'] = n
                    elif 'deletion' in part:
                        cur['deletions'] = n
    return sorted(out, key=lambda c: c['time'])


def files_touched(start, end):
    s, e = start.timestamp(), end.timestamp()
    by_root, recent, seen_real = {}, [], set()
    reals = {label: root.resolve() for label, root in WATCH.items() if root.exists()}
    for label, root in WATCH.items():
        if not root.exists():
            continue
        # ~/shadow_ws/scripts may be a link into shadow_drone: walk each real folder once
        if any(other != label and reals[label] != reals[other] and reals[other] in reals[label].parents for other in reals) \
                or root.is_symlink():
            continue
        n, seen = 0, 0
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith('.')]
            for f in filenames:
                seen += 1
                if seen > MAX_FILES_PER_ROOT:
                    break
                if os.path.splitext(f)[1].lower() in SKIP_EXT:
                    continue
                p = os.path.join(dirpath, f)
                try:
                    m = os.stat(p).st_mtime
                except OSError:
                    continue
                if s <= m < e:
                    n += 1
                    recent.append((m, label, os.path.relpath(p, root)))
            if seen > MAX_FILES_PER_ROOT:
                break
        if n:
            by_root[label] = n
    recent.sort(reverse=True)
    return by_root, [{'time': m, 'where': l, 'file': f} for m, l, f in recent[:40]]


def db_part(start, end):
    s, e = start.timestamp(), end.timestamp()
    si, ei = start.astimezone(dt.timezone.utc).isoformat(), end.astimezone(dt.timezone.utc).isoformat()
    out = {'runs': [], 'sessions': [], 'media': [], 'sim_runs': 0, 'skill_attempts': {}}
    try:
        c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True, timeout=5)
    except sqlite3.Error as ex:
        out['error'] = str(ex)
        return out
    with c:
        cols = {r[1] for r in c.execute('PRAGMA table_info(memory_episodes)')}
        x = 'experiment_id' if 'experiment_id' in cols else 'NULL'
        for r in c.execute(f'SELECT id, command, mode, outcome, reason, started, ended, {x} FROM memory_episodes '
                           'WHERE started >= ? AND started < ? ORDER BY id', (s, e)):
            out['runs'].append({'id': r[0], 'command': r[1], 'mode': r[2], 'outcome': r[3], 'reason': r[4],
                                'started': r[5], 'ended': r[6], 'experiment_id': r[7]})
        try:
            for r in c.execute('SELECT experiment_id, started, stopped FROM experiment_sessions '
                               'WHERE started < ? AND (stopped IS NULL OR stopped >= ?) ORDER BY started', (e, s)):
                out['sessions'].append({'experiment_id': r[0], 'started': r[1], 'stopped': r[2]})
        except sqlite3.Error:
            pass
        try:
            for r in c.execute('SELECT path, episode_id, status, bytes, started, ended FROM media WHERE started >= ? AND started < ? ORDER BY started', (s, e)):
                out['media'].append({'file': Path(r[0]).name, 'episode_id': r[1], 'status': r[2], 'bytes': r[3],
                                     'seconds': round(r[5] - r[4]) if r[5] and r[4] else None})
        except sqlite3.Error:
            pass
        try:
            out['sim_runs'] = c.execute('SELECT COUNT(*) FROM simulation_runs WHERE started_at >= ? AND started_at < ?', (si, ei)).fetchone()[0]
            for res, n in c.execute('SELECT result, COUNT(*) FROM skill_attempts WHERE attempted_at >= ? AND attempted_at < ? GROUP BY result', (si, ei)):
                out['skill_attempts'][str(res)] = n
        except sqlite3.Error:
            pass
    return out


def reports_built(start, end):
    out = []
    if REPORTS.exists():
        for d in REPORTS.iterdir():
            try:
                b = json.loads((d / 'build.json').read_text())
            except (OSError, ValueError):
                continue
            if start.timestamp() <= (b.get('built') or 0) < end.timestamp():
                out.append({'tr': b.get('tr'), 'title': b.get('title'), 'builds': b.get('builds')})
    return out


def build_day(d):
    start, end = day_window(d)
    commits = git_commits(start, end)
    by_root, recent = files_touched(start, end)
    dbp = db_part(start, end)
    runs = dbp['runs']
    labels = {}
    for r in runs:
        labels[r['outcome']] = labels.get(r['outcome'], 0) + 1
    times = [r['started'] for r in runs] + [f['time'] for f in recent]
    times += [dt.datetime.fromisoformat(cm['time']).timestamp() for cm in commits]
    summary = {
        'commits': len(commits), 'repos_committed': sorted({cm['repo'] for cm in commits}),
        'files_changed': sum(by_root.values()), 'runs': len(runs), 'run_labels': labels,
        'tagged_runs': sum(1 for r in runs if r['experiment_id']),
        'experiments': sorted({s['experiment_id'] for s in dbp['sessions']}),
        'videos': len(dbp['media']), 'reports_built': len(reports_built(start, end)),
        'first_activity': min(times) if times else None, 'last_activity': max(times) if times else None,
    }
    return {'date': d.isoformat(), 'built': dt.datetime.now().timestamp(), 'summary': summary, 'commits': commits,
            'files_by_root': by_root, 'recent_files': recent, 'runs': runs, 'sessions': dbp['sessions'], 'media': dbp['media'],
            'sim_runs': dbp['sim_runs'], 'skill_attempts': dbp['skill_attempts'], 'reports': reports_built(start, end),
            'error': dbp.get('error')}


def hm(t):
    return dt.datetime.fromtimestamp(t).strftime('%H:%M') if t else '–'


def to_md(L):
    S = L['summary']
    lines = [f"# Daily log {L['date']}", '']
    parts = [f"{S['commits']} commit{'s' * (S['commits'] != 1)}"
             + (f" ({', '.join(S['repos_committed'])})" if S['repos_committed'] else ''),
             f"{S['files_changed']} files changed", f"{S['runs']} runs"
             + (f" ({', '.join(f'{v} {k}' for k, v in S['run_labels'].items())})" if S['run_labels'] else ''),
             f"{S['videos']} videos", f"{S['reports_built']} reports built"]
    lines += ['- ' + ' · '.join(parts)]
    if S['experiments']:
        lines.append(f"- Experiments active: {', '.join(S['experiments'])} ({S['tagged_runs']} tagged runs)")
    if S['first_activity']:
        lines.append(f"- First and last activity seen: {hm(S['first_activity'])} to {hm(S['last_activity'])}")
    lines.append('')
    if L['commits']:
        lines += ['## Commits', ''] + [f"- {c['repo']} `{c['hash']}` {c['subject']} ({c['files']} files)" for c in L['commits']] + ['']
    if L['files_by_root']:
        lines += ['## Files changed', ''] + [f'- {k}: {v}' for k, v in L['files_by_root'].items()] + ['']
        lines += [f"  - {hm(f['time'])} {f['where']}/{f['file']}" for f in L['recent_files'][:15]] + ['']
    if L['runs']:
        lines += ['## Runs', ''] + [f"- #{r['id']} {hm(r['started'])} {r['command']} ({r['mode']}): {r['outcome']}"
                                    + (f" [{r['experiment_id']}]" if r['experiment_id'] else '') for r in L['runs']] + ['']
    if L['media']:
        lines += ['## Videos', ''] + [f"- {m['file']}" for m in L['media']] + ['']
    if L['reports']:
        lines += ['## Reports', ''] + [f"- {r['tr']} {r['title']}" for r in L['reports']] + ['']
    return '\n'.join(lines)


def write_day(d, force=False):
    OUT.mkdir(parents=True, exist_ok=True)
    jp = OUT / f'{d.isoformat()}.json'
    if jp.exists() and not force and d < dt.date.today():
        return json.loads(jp.read_text()), False
    L = build_day(d)
    jp.write_text(json.dumps(L, indent=1))
    (OUT / f'{d.isoformat()}.md').write_text(to_md(L))
    return L, True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('day', nargs='?', default='today')
    ap.add_argument('--days', type=int, default=0, help='also fill in this many past days')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--json', action='store_true', help='print the day as JSON (used by Zero Command)')
    a = ap.parse_args()
    today = dt.date.today()
    d = {'today': today, 'yesterday': today - dt.timedelta(days=1)}.get(a.day) or dt.date.fromisoformat(a.day)
    if a.days:
        for i in range(a.days, 0, -1):
            write_day(today - dt.timedelta(days=i), a.force)
    L, fresh = write_day(d, a.force)
    if a.json:
        print(json.dumps(L))
    else:
        print(to_md(L))
        print(f"\n({'written' if fresh else 'already written'}: {OUT / (d.isoformat() + '.md')})")


if __name__ == '__main__':
    main()
