#!/usr/bin/env python3
"""
exp.py - start and stop experiments so runs get tagged (report pipeline, Dec 3, 2026).

  python3 exp.py new "delivery after carrier fixes"     write the next EXP-xxx spec to fill in
  python3 exp.py new --debug "floating payload"         a debug log (DBG-xxx), never in reports
  python3 exp.py new --domain bench "camera delay"      domain: sim (default) / bench / real
  python3 exp.py start EXP-005                          tag every new episode with EXP-005
  python3 exp.py status                                 what is active, how many runs so far
  python3 exp.py stop                                   stop tagging
  python3 exp.py list                                   every experiment and its tagged runs
  python3 exp.py tag EXP-005 --episodes 19,20           tag past episodes by hand (retro)
  python3 exp.py tag none --episodes 19                 remove a tag
  python3 exp.py sync [EXP-005]                         copy edited specs into the registry

How the pieces fit:
  lab/experiments/EXP-005.yaml   the spec you write (goal, hypothesis, success). In git.
  lab/experiments/active.json    which experiment is running now. Not in git.
  memory_episodes.experiment_id  stamped by memory_db.begin_episode() when a run starts.
  experiment_sessions (table)    each start/stop, so the daily log and media can find them.
  experiments (table)            the registry: one row per id (code), mirrored from the spec,
                                 with domain sim / bench / real, status, first start, last stop.

IDs are one series shared with the Field Lab (experiments.json holds EXP-001..004),
so `new` always picks the next free number across both.
"""

import argparse
import json
import re
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

LAB = Path.home() / 'zeroGravity-rnd' / 'lab'
EXP_DIR = LAB / 'experiments'
ACTIVE = EXP_DIR / 'active.json'
FIELD_LAB = EXP_DIR / 'experiments.json'
DB = LAB / 'database' / 'zerogravity_rnd.db'

ID_RE = re.compile(r'^(EXP|DBG)-(\d{3,})$')

SPEC_TEMPLATE = """\
id: {id}
kind: {kind}             # experiment / debug
domain: {domain}              # sim / bench / real
title: {title}
created: {date}
status: planned          # planned / running / done
# --- fill these in before `exp start` ---
goal: ""                 # what you want to find out, one sentence
hypothesis: ""           # what you expect, so the data can prove you wrong
command: ""              # e.g. pick up the box and come home
runs: 10                 # how many runs you plan
conditions: ""           # what stays fixed: world, start battery, code version
success: ""              # in words, e.g. 2 payloads delivered and a safe return home
success_rule: ""         # the same as a rule the report checks, e.g. deliver_ok >= 2 and home_ok >= 1
                         # names: deliver_ok home_ok steps failed_steps pickup_fails pickup_retries
                         #        grab_timeouts duration_s battery_used
metrics: [success_rate, duration_s, battery_used]
example_episode:         # optional: the run shown as the worked example
notes: ""
"""


# ------------------------------------------------------------------ helpers
def db():
    """Same database the memory writes to. Makes sure the tag column and the
    sessions table exist even if no skill has run since the update."""
    c = sqlite3.connect(str(DB), timeout=5.0)
    c.row_factory = sqlite3.Row
    cols = {r[1] for r in c.execute('PRAGMA table_info(memory_episodes)')}
    if cols and 'experiment_id' not in cols:
        c.execute('ALTER TABLE memory_episodes ADD COLUMN experiment_id TEXT')
    c.execute("""CREATE TABLE IF NOT EXISTS experiment_sessions (
                   id            INTEGER PRIMARY KEY AUTOINCREMENT,
                   experiment_id TEXT NOT NULL,
                   started       REAL NOT NULL,
                   stopped       REAL,
                   note          TEXT)""")
    return c


REG_COLS = {'code': 'TEXT', 'title': 'TEXT', 'domain': 'TEXT', 'kind': 'TEXT',
            'started': 'REAL', 'ended': 'REAL', 'data_source': 'TEXT'}
DATA_SOURCE = {'sim': 'zerogravity_rnd.db: memory_episodes, memory_steps, simulated_telemetry',
               'bench': 'Field Lab bench_vision sessions', 'real': 'real-flight DB + flight logs'}


def register(c, eid, spec, status=None, started=None, ended=None):
    """Mirror the experiment into the old experiments table (the registry).
    Its integer id stays internal; `code` (EXP-005) is what everything else uses."""
    cols = {r[1] for r in c.execute('PRAGMA table_info(experiments)')}
    if not cols:
        return
    for k, t in REG_COLS.items():
        if k not in cols:
            c.execute(f'ALTER TABLE experiments ADD COLUMN {k} {t}')
    c.execute('CREATE UNIQUE INDEX IF NOT EXISTS experiments_code ON experiments(code)')
    title = spec.get('title') or eid
    domain = spec.get('domain')     # blank, not guessed, if the spec doesn't say
    row = c.execute('SELECT id, status FROM experiments WHERE code = ?', (eid,)).fetchone()
    now = datetime.now().isoformat(timespec='seconds')
    if row is None:
        c.execute('INSERT INTO experiments (experiment_name, category, status, hypothesis, method, code, title, domain,'
                  ' kind, started, ended, data_source, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                  (title, spec.get('category'), status or str(spec.get('status') or 'planned').lower(),
                   spec.get('hypothesis') or None, spec.get('conditions') or spec.get('setup') or None,
                   eid, title, domain, spec.get('kind') or 'experiment', started, ended, DATA_SOURCE.get(domain), now))
    else:
        c.execute('UPDATE experiments SET experiment_name = ?, title = ?, domain = ?, hypothesis = COALESCE(?, hypothesis),'
                  ' status = COALESCE(?, status), started = COALESCE(started, ?), ended = COALESCE(?, ended),'
                  ' updated_at = ? WHERE code = ?',
                  (title, title, domain, spec.get('hypothesis') or None, status, started, ended, now, eid))


def active():
    try:
        return json.loads(ACTIVE.read_text())
    except (OSError, ValueError):
        return None


def spec_path(eid):
    return EXP_DIR / f'{eid}.yaml'


def load_spec(eid):
    """The YAML spec, or the Field Lab entry for EXP-001..004, or None."""
    p = spec_path(eid)
    if p.exists():
        try:
            import yaml
            return yaml.safe_load(p.read_text()) or {}
        except Exception as e:    # a typo in the YAML shouldn't block a run
            print(f'warning: could not read {p.name}: {e}', file=sys.stderr)
            return {'id': eid}
    try:
        for x in json.loads(FIELD_LAB.read_text()):
            if x.get('id') == eid:
                return dict(x, kind='experiment', source='field lab')
    except (OSError, ValueError):
        pass
    return None


def all_ids():
    ids = {p.stem for p in EXP_DIR.glob('*.yaml') if ID_RE.match(p.stem)}
    try:
        ids |= {x['id'] for x in json.loads(FIELD_LAB.read_text()) if ID_RE.match(x.get('id', ''))}
    except (OSError, ValueError):
        pass
    return ids


def next_id(prefix):
    nums = [int(ID_RE.match(i).group(2)) for i in all_ids() if i.startswith(prefix)]
    return f'{prefix}-{max(nums, default=0) + 1:03d}'


def count_tagged(c, eid, since=None):
    q = 'SELECT COUNT(*) FROM memory_episodes WHERE experiment_id = ?'
    args = [eid]
    if since:
        q += ' AND started >= ?'
        args.append(since)
    return c.execute(q, args).fetchone()[0]


def ago(t):
    m = int((time.time() - t) // 60)
    return f'{m // 60}h {m % 60}m' if m >= 60 else f'{m}m'


# ------------------------------------------------------------------ commands
def cmd_new(a):
    prefix = 'DBG' if a.debug else 'EXP'
    eid = next_id(prefix)
    p = spec_path(eid)
    EXP_DIR.mkdir(parents=True, exist_ok=True)
    title = a.title.replace('"', "'")
    p.write_text(SPEC_TEMPLATE.format(id=eid, kind='debug' if a.debug else 'experiment', domain=a.domain,
                                      title=f'"{title}"', date=datetime.now().strftime('%Y-%m-%d')))
    with db() as c:
        register(c, eid, load_spec(eid) or {}, status='planned')
    print(f'{eid} created: {p}')
    if not a.debug:
        print('Fill in goal, hypothesis and success, then: exp start', eid)


def cmd_start(a):
    eid = a.id.upper()
    if not ID_RE.match(eid):
        sys.exit(f'{eid} is not an id like EXP-005 or DBG-001')
    cur = active()
    if cur:
        sys.exit(f"{cur['id']} is still active (since {ago(cur['started'])} ago). Run `exp stop` first.")
    spec = load_spec(eid)
    if spec is None:
        sys.exit(f'No spec for {eid}. Create one with `exp new "title"`.')
    if spec.get('kind') != 'debug' and not str(spec.get('success') or '').strip() and spec.get('source') != 'field lab':
        print(f'warning: {eid} has no success definition yet; the report will need one.', file=sys.stderr)
    t = time.time()
    with db() as c:
        sid = c.execute('INSERT INTO experiment_sessions (experiment_id, started, note) VALUES (?, ?, ?)',
                        (eid, t, a.note)).lastrowid
        before = count_tagged(c, eid)
        register(c, eid, spec, status='running', started=t)
    ACTIVE.write_text(json.dumps({'id': eid, 'title': spec.get('title'), 'started': t, 'session': sid}, indent=1))
    print(f'{eid} active: every new run is tagged until `exp stop`.')
    if before:
        print(f'({before} runs were already tagged {eid} from earlier sessions.)')


def cmd_stop(a):
    cur = active()
    if not cur:
        sys.exit('No experiment is active.')
    t = time.time()
    with db() as c:
        c.execute('UPDATE experiment_sessions SET stopped = ? WHERE id = ?', (t, cur.get('session')))
        n = count_tagged(c, cur['id'], since=cur['started'])
        running = c.execute("SELECT COUNT(*) FROM memory_episodes WHERE experiment_id = ? AND outcome = 'running'",
                            (cur['id'],)).fetchone()[0]
        total = count_tagged(c, cur['id'])
        register(c, cur['id'], load_spec(cur['id']) or {}, status='stopped', ended=t)
    ACTIVE.unlink(missing_ok=True)
    print(f"{cur['id']} stopped after {ago(cur['started'])}: {n} runs tagged this session, {total} in total.")
    if running:
        print(f'note: {running} tagged run(s) still marked running; they keep the tag when they finish.')


def cmd_status(a):
    cur = active()
    if not cur:
        print('No experiment active: runs are recorded but not tagged.')
        return
    with db() as c:
        n = count_tagged(c, cur['id'], since=cur['started'])
    print(f"{cur['id']} active for {ago(cur['started'])}: {cur.get('title') or ''}")
    print(f'{n} runs tagged this session.')
    if time.time() - cur['started'] > 12 * 3600:
        print('warning: active for over 12 hours. Forgot `exp stop`?')


def cmd_list(a):
    cur = active()
    with db() as c:
        counts = dict(c.execute('SELECT experiment_id, COUNT(*) FROM memory_episodes '
                                'WHERE experiment_id IS NOT NULL GROUP BY experiment_id').fetchall())
        try:
            reg = {r[0]: (r[1], r[2]) for r in c.execute('SELECT code, status, domain FROM experiments WHERE code IS NOT NULL')}
        except sqlite3.Error:
            reg = {}
    for eid in sorted(all_ids() | set(counts), key=lambda i: (i[:3], int(i.split('-')[1]))):
        s = load_spec(eid) or {}
        status, domain = reg.get(eid, (s.get('status', ''), s.get('domain')))
        mark = '*' if cur and cur['id'] == eid else ' '
        print(f"{mark} {eid:8} {str(status).lower():8} {domain or '-':6} {counts.get(eid, 0):3} runs  {s.get('title', '')}")


def cmd_tag(a):
    eid = None if a.id.lower() == 'none' else a.id.upper()
    if eid and not ID_RE.match(eid):
        sys.exit(f'{eid} is not an id like EXP-005')
    if eid and load_spec(eid) is None:
        sys.exit(f'No spec for {eid}.')
    ids = [int(x) for x in a.episodes.split(',') if x.strip()]
    with db() as c:
        rows = {r['id']: r['experiment_id'] for r in
                c.execute(f"SELECT id, experiment_id FROM memory_episodes WHERE id IN ({','.join('?' * len(ids))})", ids)}
        missing = [i for i in ids if i not in rows]
        clash = [i for i in ids if rows.get(i) and eid and rows[i] != eid]
        if missing:
            sys.exit(f'No such episode: {missing}')
        if clash and not a.force:
            sys.exit(f'Already tagged with another experiment: '
                     f"{', '.join(f'#{i}={rows[i]}' for i in clash)}. Use --force to move them.")
        if eid:
            register(c, eid, load_spec(eid) or {})
        c.executemany('UPDATE memory_episodes SET experiment_id = ? WHERE id = ?', [(eid, i) for i in ids])
    print(f"{len(ids)} episodes {'tagged ' + eid if eid else 'untagged'}: {', '.join('#' + str(i) for i in ids)}")


def cmd_sync(a):
    """Re-copy specs into the registry (after editing a YAML by hand or in the app)."""
    ids = [a.id.upper()] if a.id else sorted(p.stem for p in EXP_DIR.glob('*.yaml') if ID_RE.match(p.stem))
    with db() as c:
        for eid in ids:
            spec = load_spec(eid)
            if spec is None:
                sys.exit(f'No spec for {eid}.')
            register(c, eid, spec)
    print(f"synced {len(ids)}: {', '.join(ids)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('new'); p.add_argument('title'); p.add_argument('--debug', action='store_true')
    p.add_argument('--domain', choices=['sim', 'bench', 'real'], default='sim')
    p = sub.add_parser('start'); p.add_argument('id'); p.add_argument('--note')
    sub.add_parser('stop')
    sub.add_parser('status')
    sub.add_parser('list')
    p = sub.add_parser('tag'); p.add_argument('id'); p.add_argument('--episodes', required=True)
    p.add_argument('--force', action='store_true')
    p = sub.add_parser('sync'); p.add_argument('id', nargs='?')
    a = ap.parse_args()
    {'new': cmd_new, 'start': cmd_start, 'stop': cmd_stop, 'status': cmd_status,
     'list': cmd_list, 'tag': cmd_tag, 'sync': cmd_sync}[a.cmd](a)


if __name__ == '__main__':
    main()
