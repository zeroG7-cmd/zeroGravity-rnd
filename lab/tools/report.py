#!/usr/bin/env python3
"""
report.py - build a technical report from tagged runs (report pipeline, Dec 3, 2026).

  python3 report.py build EXP-005                     report from every run tagged EXP-005
  python3 report.py build --episodes 1-9,11,17,18 --title "Closing the agent loop" \\
          --success-rule "deliver_ok >= 2 and home_ok >= 1"      retro report, no experiment needed
  python3 report.py build EXP-005 --tr TR-002         choose the report number
  python3 report.py list                              every report and what it covers

This is a small data pipeline, in three stages (the same shape as any ETL job):
  1 EXTRACT    SQL: the runs (memory_episodes), their decisions (memory_steps),
               the flight path (simulated_telemetry), videos (media), plus git.
  2 TRANSFORM  one row of metrics per run, the success rule applied, failure
               causes grouped, figures drawn (matplotlib).
  3 RENDER     HTML (+ figures, CSV, Markdown, PDF) into
               lab/reports/TR-00N_<slug>_<date>/

Who writes what:
  AUTO                generated here from the data (Method, Results, Appendix)
  SYSTEM DESCRIPTION  lab/reports/_system/*.md, written once, pulled into every report
  ZERO                writeup.md in the report folder (Abstract, Introduction,
                      Discussion, Conclusion, Future work). Rebuilding never
                      touches it, so your writing survives every rebuild.

Honesty rules: numbers only come from the database. The machine never writes
interpretation. A metric with no source says "not measured", never a guess.
"""

import argparse
import ast
import csv
import datetime as dt
import html
import json
import math
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
LAB = HOME / 'zeroGravity-rnd' / 'lab'
DB = LAB / 'database' / 'zerogravity_rnd.db'
EXP_DIR = LAB / 'experiments'
REPORTS = LAB / 'reports'
SYSTEM = REPORTS / '_system'
REPOS = {'zeroGravity-rnd': HOME / 'zeroGravity-rnd',
         'shadow_drone': HOME / 'shadow_ws' / 'src' / 'shadow_drone',
         'zero-command-system': HOME / 'zero-command-system'}
# shadow_runway.sdf layout, used to draw the map under the flight path
WORLD = {'home': (0, 0), 'pad': (0, -4, 1.5), 'platforms': [(6, 2, 'platform 1'), (-5, 7, 'platform 2')]}

INK, PASS, FAIL, PART, GREY, BLUE = '#1d2b24', '#1f8a5b', '#c0392b', '#d68910', '#9aa5a0', '#4a6fa5'
ID_RE = re.compile(r'^(EXP|DBG)-\d{3,}$')
TR_RE = re.compile(r'^TR-(\d{3,})')

# Metrics a spec may ask for. Each says where it comes from; anything else is "not measured".
METRICS = {
    'success_rate': 'runs meeting the success rule / runs',
    'duration_s': 'episode end - start (memory_episodes)',
    'battery_used': "Shadow's battery model, start - end (memory_episodes)",
    'steps': 'decisions or stages logged (memory_steps)',
    'failed_steps': 'steps with ok = 0',
    'deliver_ok': 'DELIVER steps that succeeded',
    'home_ok': 'HOME steps that succeeded',
    'pickup_fails': 'PICKUP steps that failed',
    'pickup_retries': 'PICKUP chosen straight after a failed PICKUP',
    'grab_timeouts': "failed PICKUPs whose reason is 'no confirmation from payload_carrier'",
}

WRITEUP_TEMPLATE = """\
<!-- Your sections. Write under each heading; leave the comment lines, they
     are hints and never show in the report. Rebuilding never changes this file. -->

# Abstract
<!-- Write this last. 4 to 6 sentences: what you tested, how, the main result
     (the number from Results), and what it means. -->

# Introduction
<!-- Why this experiment: the problem, what existed before, and the question.
     Your spec's goal and hypothesis are shown next to this as a starting point. -->

# Discussion
<!-- Why the results came out like this. Go through the failures (listed for you
     in the report), what you think caused each, what limits the result
     (small sample, simulation only, code changed between runs). -->

# Conclusion
<!-- 2 to 4 sentences. Answer the question from the Introduction. -->

# Future work
<!-- What you'll do next because of this, as a short list. -->
"""


# ================================================================== helpers
def esc(x):
    return html.escape('' if x is None else str(x))


def parse_ids(s):
    out = []
    for part in (s or '').split(','):
        part = part.strip()
        if not part:
            continue
        if '-' in part:
            a, b = part.split('-', 1)
            out += list(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return sorted(set(out))


def slugify(s, n=40):
    s = re.sub(r'[^a-z0-9]+', '-', (s or 'report').lower()).strip('-')
    return s[:n].strip('-') or 'report'


def load_spec(eid):
    p = EXP_DIR / f'{eid}.yaml'
    if not p.exists():
        return None
    import yaml
    return yaml.safe_load(p.read_text()) or {}


def safe_rule(rule, names):
    """Turn 'deliver_ok >= 2 and home_ok >= 1' into a checked function.
    Only metric names, numbers, comparisons, and/or/not are allowed: a spec
    can't run code."""
    tree = ast.parse(rule, mode='eval')
    ok = (ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.Compare, ast.Name, ast.Load,
          ast.Constant, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)
    for n in ast.walk(tree):
        if not isinstance(n, ok):
            raise ValueError(f'not allowed in a success rule: {type(n).__name__}')
        if isinstance(n, ast.Name) and n.id not in names:
            raise ValueError(f'unknown name in success rule: {n.id} (known: {", ".join(sorted(names))})')
    code = compile(tree, '<success_rule>', 'eval')
    return lambda row: bool(eval(code, {'__builtins__': {}}, {k: (row.get(k) if row.get(k) is not None else 0) for k in names}))


NOTHING_LEFT = 'searched the whole area'


def nothing_left(s):
    """A SEARCH that 'failed' because every box was already picked up or delivered.
    The search skill did its job; the problem is the Mind choosing SEARCH then."""
    return s['skill'] == 'SEARCH' and s['ok'] is False and NOTHING_LEFT in (s['result'] or '')


def cause_of(result):
    """'PICKUP FAILED: claw grab: missed 3 times (last: ...) in 48 s, 270 mAh'
    -> 'claw grab: missed 3 times'. Groups failures by what went wrong."""
    r = (result or '').strip()
    r = re.sub(r'^[A-Z_]+ FAILED:\s*', '', r)
    if NOTHING_LEFT in r:
        return 'nothing left to find: the Mind chose SEARCH after every box was picked up or delivered'
    r = re.split(r'\s\(|\sin \d+(\.\d+)? s\b|,\s*\d+ mAh', r)[0].strip()
    return r or 'no reason recorded'


def git_info():
    out = {}
    for name, path in REPOS.items():
        if not (path / '.git').exists():
            out[name] = {'commit': None, 'note': 'not a git repo here'}
            continue
        try:
            h = subprocess.run(['git', '-C', str(path), 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True, timeout=5).stdout.strip()
            d = subprocess.run(['git', '-C', str(path), 'status', '--porcelain', '-uall'], capture_output=True, text=True, timeout=10).stdout
            # built reports live inside zeroGravity-rnd: building one rewrites its own files,
            # which isn't code, so don't count lab/reports/TR-* (or the daily logs) as uncommitted code
            d = '\n'.join(l for l in d.splitlines() if 'lab/reports/TR-' not in l and 'lab/logs/' not in l)
            last = subprocess.run(['git', '-C', str(path), 'log', '-1', '--format=%cI'], capture_output=True, text=True, timeout=5).stdout.strip()
            out[name] = {'commit': h or None, 'dirty': len([l for l in d.splitlines() if l.strip()]), 'last_commit': last}
        except (OSError, subprocess.TimeoutExpired) as e:
            out[name] = {'commit': None, 'note': str(e)}
    scripts = HOME / 'shadow_ws' / 'scripts'
    if scripts.exists():
        try:
            inside = subprocess.run(['git', '-C', str(scripts.resolve()), 'rev-parse', '--is-inside-work-tree'],
                                    capture_output=True, text=True, timeout=5).stdout.strip() == 'true'
        except (OSError, subprocess.TimeoutExpired):
            inside = False
        if not inside:
            out['shadow_ws/scripts'] = {'commit': None, 'note': 'not in any git repo: these scripts are not versioned'}
    return out


def md_to_html(md):
    """Small Markdown subset: headings, paragraphs, lists, **bold**, `code`,
    code blocks, links. Enough for the system description and your writeup."""
    md = re.sub(r'<!--.*?-->', '', md, flags=re.S)
    out, para, lst, code = [], [], None, None

    def inline(t):
        t = esc(t)
        t = re.sub(r'`([^`]+)`', r'<code>\1</code>', t)
        t = re.sub(r'\*\*([^*]+)\*\*', r'<b>\1</b>', t)
        t = re.sub(r'(?<!\*)\*([^*\s][^*]*)\*(?!\*)', r'<i>\1</i>', t)
        t = re.sub(r'\[([^\]]+)\]\((https?://[^)\s]+)\)', r'<a href="\2">\1</a>', t)
        return t

    def flush():
        nonlocal para, lst
        if para:
            out.append('<p>' + inline(' '.join(para)) + '</p>')
            para = []
        if lst:
            tag = lst[0]
            out.append(f'<{tag}>' + ''.join(f'<li>{inline(i)}</li>' for i in lst[1]) + f'</{tag}>')
            lst = None

    for line in md.splitlines():
        if code is not None:
            if line.strip().startswith('```'):
                out.append('<pre><code>' + esc('\n'.join(code)) + '</code></pre>')
                code = None
            else:
                code.append(line)
            continue
        s = line.rstrip()
        if s.strip().startswith('```'):
            flush(); code = []
            continue
        m = re.match(r'^(#{1,4})\s+(.*)$', s)
        if m:
            flush()
            lvl = min(4, len(m.group(1)) + 2)
            out.append(f'<h{lvl}>{inline(m.group(2))}</h{lvl}>')
            continue
        m = re.match(r'^\s*(?:[-*]|(\d+)\.)\s+(.*)$', s)
        if m:
            if para:
                flush()
            tag = 'ol' if m.group(1) else 'ul'
            if lst and lst[0] != tag:
                flush()
            lst = lst or (tag, [])
            lst[1].append(m.group(2))
            continue
        if not s.strip():
            flush()
            continue
        if lst and s.startswith('  '):
            lst[1][-1] += ' ' + s.strip()
            continue
        para.append(s.strip())
    flush()
    return '\n'.join(out)


def read_writeup(path):
    """writeup.md -> {'abstract': text, ...} with hint comments removed."""
    if not path.exists():
        return {}
    secs, cur = {}, None
    for line in path.read_text().splitlines():
        m = re.match(r'^#\s+(.*)$', line)
        if m:
            cur = m.group(1).strip().lower()
            secs[cur] = []
        elif cur:
            secs[cur].append(line)
    out = {}
    for k, v in secs.items():
        t = re.sub(r'<!--.*?-->', '', '\n'.join(v), flags=re.S).strip()
        out[k] = t
    return out


def system_diagram():
    """The architecture strip at the top of the System description, drawn as
    SVG from _system/diagram.json (no matplotlib needed, prints cleanly)."""
    try:
        d = json.loads((SYSTEM / 'diagram.json').read_text())
    except (OSError, ValueError):
        return ''
    flow = d.get('flow') or []
    if not flow:
        return ''
    n, bw, gap, top = len(flow), 118, 22, 20
    w = n * bw + (n - 1) * gap + 20
    bh, mem_y = 74, 150
    out = [f'<svg viewBox="0 0 {w} 230" role="img" aria-label="System diagram: ' + esc(' to '.join(f['name'] for f in flow)) +
           '" style="width:100%;height:auto;font-family:Helvetica,Arial,sans-serif;margin:8px 0 4px">',
           '<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
           '<path d="M0,0 L10,5 L0,10 z" fill="#5b6862"/></marker></defs>']

    def wrap(t, chars):
        words, lines, cur = (t or '').split(), [], ''
        for wd in words:
            if len(cur) + len(wd) + 1 > chars and cur:
                lines.append(cur); cur = wd
            else:
                cur = (cur + ' ' + wd).strip()
        return lines + ([cur] if cur else [])
    for i, f in enumerate(flow):
        x = 10 + i * (bw + gap)
        first, last = i == 0, i == n - 1
        fill = '#fff3d6' if first else ('#e6edf7' if last else '#e3f3ea')
        out.append(f'<rect x="{x}" y="{top}" width="{bw}" height="{bh}" rx="4" fill="{fill}" stroke="#9fb3a8"/>')
        out.append(f'<text x="{x + bw / 2}" y="{top + 22}" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1d2b24">{esc(f["name"])}</text>')
        for k, line in enumerate(wrap(f.get('sub'), 19)[:3]):
            out.append(f'<text x="{x + bw / 2}" y="{top + 40 + k * 12}" text-anchor="middle" font-size="9.5" fill="#5b6862">{esc(line)}</text>')
        if not last:
            out.append(f'<line x1="{x + bw + 2}" y1="{top + bh / 2}" x2="{x + bw + gap - 3}" y2="{top + bh / 2}" stroke="#5b6862" stroke-width="1.6" marker-end="url(#ar)"/>')
    # results flow back to the Mind
    names = [f['name'].lower() for f in flow]
    if 'mind' in names and d.get('loop'):
        mi, si = names.index('mind'), n - 1
        mx, sx = 10 + mi * (bw + gap) + bw / 2, 10 + si * (bw + gap) + bw / 2
        yb = top + bh
        out.append(f'<path d="M{sx},{yb} L{sx},{yb + 22} L{mx},{yb + 22} L{mx},{yb + 4}" fill="none" stroke="#4a6fa5" stroke-width="1.4" stroke-dasharray="4 3" marker-end="url(#ar)"/>')
        out.append(f'<text x="{(mx + sx) / 2}" y="{yb + 18}" text-anchor="middle" font-size="9.5" fill="#4a6fa5">{esc(d["loop"])}</text>')
    b = d.get('below')
    if b:
        out.append(f'<rect x="10" y="{mem_y}" width="{w - 20}" height="52" rx="4" fill="#f6f8f7" stroke="#9fb3a8" stroke-dasharray="5 3"/>')
        out.append(f'<text x="{w / 2}" y="{mem_y + 22}" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1d2b24">{esc(b["name"])}</text>')
        out.append(f'<text x="{w / 2}" y="{mem_y + 38}" text-anchor="middle" font-size="9.5" fill="#5b6862">{esc(b.get("sub", ""))}</text>')
    out.append('</svg>')
    return ''.join(out)


def read_system():
    """The system description, in file order (01_..., 02_...). Returns
    (version, [(title, html)])."""
    if not SYSTEM.exists():
        return None, []
    version = None
    vf = SYSTEM / 'VERSION'
    if vf.exists():
        version = vf.read_text().strip()
    secs = []
    for p in sorted(SYSTEM.glob('[0-9]*.md')):
        txt = p.read_text()
        m = re.match(r'^#\s+(.*)$', txt.strip().splitlines()[0]) if txt.strip() else None
        title = m.group(1).strip() if m else p.stem
        body = '\n'.join(txt.strip().splitlines()[1:]) if m else txt
        secs.append((title, md_to_html(body), p.name))
    return version, secs


# ================================================================== 1 EXTRACT
def extract(c, episode_ids):
    q = ','.join('?' * len(episode_ids))
    cols = {r[1] for r in c.execute('PRAGMA table_info(memory_episodes)')}
    xcol = 'experiment_id' if 'experiment_id' in cols else 'NULL'
    eps = {}
    for r in c.execute(f'SELECT id, command, skill, mode, goal_json, outcome, reason, started, ended, battery_start, battery_end,'
                       f' source, simulation_run_id, {xcol} FROM memory_episodes WHERE id IN ({q}) ORDER BY id', episode_ids):
        eps[r[0]] = dict(id=r[0], command=r[1], skill=r[2], mode=r[3], goal=r[4], outcome=r[5], reason=r[6], started=r[7],
                         ended=r[8], b0=r[9], b1=r[10], source=r[11], run=r[12], experiment_id=r[13])
    steps = {}
    for r in c.execute(f'SELECT episode_id, round, t, skill, ok, result, duration_s, world_state, args FROM memory_steps '
                       f'WHERE episode_id IN ({q}) ORDER BY episode_id, round', episode_ids):
        def js(v):
            try:
                return json.loads(v) if v else {}
            except ValueError:
                return {}
        # a step whose result was never saved (older imported runs) is unknown, not a failure
        unknown = r[4] is None or (not r[4] and (not r[5] or r[5].strip() == 'no outcome recorded'))
        steps.setdefault(r[0], []).append(dict(round=r[1], t=r[2], skill=r[3], ok=None if unknown else bool(r[4]),
                                               result=r[5] or '', dur=r[6], ws=js(r[7]), args=js(r[8])))
    media = {}
    try:
        for r in c.execute(f'SELECT episode_id, path, status, bytes FROM media WHERE episode_id IN ({q}) ORDER BY started', episode_ids):
            media.setdefault(r[0], []).append({'path': r[1], 'status': r[2], 'bytes': r[3]})
    except sqlite3.Error:
        pass   # no media table yet: recording has never run
    return eps, steps, media


def telemetry(c, run_id, t0, t1):
    if run_id is None:
        return []
    rows = c.execute('SELECT timestamp, latitude, longitude, altitude, battery_percentage FROM simulated_telemetry '
                     'WHERE simulation_run_id = ? AND latitude IS NOT NULL ORDER BY id', (run_id,)).fetchall()
    out = []
    for ts, la, lo, al, bp in rows:
        try:
            t = dt.datetime.fromisoformat(str(ts).replace('Z', '+00:00'))
            if t.tzinfo is None:
                t = t.replace(tzinfo=dt.timezone.utc)
            t = t.timestamp()
        except ValueError:
            continue
        out.append((t, la, lo, al, bp))
    origin = out[0] if out else None
    win = [x for x in out if t0 <= x[0] <= (t1 or x[0])]
    return win, origin


# ================================================================== 2 TRANSFORM
def transform(eps, steps, rule_fn):
    rows = []
    for eid, e in eps.items():
        st = steps.get(eid, [])
        after_fail_pick = 0
        for i, s in enumerate(st):
            if s['skill'] == 'PICKUP' and s['ok'] is False and i + 1 < len(st) and st[i + 1]['skill'] == 'PICKUP':
                after_fail_pick += 1
        row = {
            'episode': eid,
            'date': dt.datetime.fromtimestamp(e['started']).strftime('%d %b %H:%M'),
            'command': e['command'], 'mode': e['mode'], 'label': e['outcome'],
            'duration_s': round(e['ended'] - e['started'], 1) if e['ended'] else None,
            'battery_start': e['b0'], 'battery_end': e['b1'],
            'battery_used': round((e['b0'] - e['b1']) * 100, 1) if e['b0'] is not None and e['b1'] is not None else None,
            'steps': len(st),
            'failed_steps': sum(1 for s in st if s['ok'] is False),
            'deliver_ok': sum(1 for s in st if s['skill'] == 'DELIVER' and s['ok']),
            'home_ok': sum(1 for s in st if s['skill'] == 'HOME' and s['ok']),
            'pickup_fails': sum(1 for s in st if s['skill'] == 'PICKUP' and s['ok'] is False),
            'pickup_retries': after_fail_pick,
            'grab_timeouts': sum(1 for s in st if s['skill'] == 'PICKUP' and s['ok'] is False and 'no confirmation' in s['result']),
            'still_running': e['outcome'] == 'running',
        }
        row['success'] = None if rule_fn is None else rule_fn(row)
        rows.append(row)
    # failures grouped by cause, and what the agent did next
    causes, fails, after = {}, [], []
    for eid in eps:
        st = steps.get(eid, [])
        for i, s in enumerate(st):
            if s['ok'] is False:
                k = (s['skill'], cause_of(s['result']))
                causes[k] = causes.get(k, 0) + 1
                fails.append((eid, s))
                if i + 1 < len(st):
                    after.append((eid, s['round'], s['skill'], st[i + 1]['skill'], st[i + 1]['ok']))
    by_action, unknown_n, nothing_n = {}, 0, 0
    for eid in eps:
        for s in steps.get(eid, []):
            if s['ok'] is None:
                unknown_n += 1
                continue
            if nothing_left(s):
                nothing_n += 1
                continue
            a = by_action.setdefault(s['skill'], [0, 0])
            a[0] += 1
            a[1] += bool(s['ok'])
    by_action['_notes'] = (unknown_n, nothing_n)
    notes = by_action.pop('_notes')
    return rows, causes, fails, after, by_action, notes


def stats(vals):
    v = [x for x in vals if x is not None]
    if not v:
        return None
    v.sort()
    mid = v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2
    return {'n': len(v), 'mean': sum(v) / len(v), 'median': mid, 'min': v[0], 'max': v[-1]}


def pick_example(rows, steps, prefer=None):
    if prefer and prefer in steps:
        return prefer
    good = [r['episode'] for r in rows if r['success'] and any(s['ws'].get('position') for s in steps.get(r['episode'], []))]
    anyp = [r['episode'] for r in rows if any(s['ws'].get('position') for s in steps.get(r['episode'], []))]
    return (good or anyp or [None])[-1]


def figures(figdir, rows, by_action, steps, example, tel):
    """Draws what it can. Returns {name: (file, alt)}; a missing matplotlib
    just means no figures, and the report says so."""
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        from matplotlib.patches import Patch
    except Exception as e:
        return {}, f'matplotlib not available ({e}): figures skipped'
    figdir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False})
    figs = {}
    n = len(rows)
    # outcome per run
    fig, ax = plt.subplots(figsize=(max(5, 0.62 * n + 2), 2.8))
    for i, r in enumerate(rows):
        col = GREY if r['success'] is None else (PASS if r['success'] else (PART if r['deliver_ok'] else FAIL))
        ax.bar(i, r['deliver_ok'] + 0.08, color=col, width=0.65)
        if r['home_ok']:
            ax.text(i, r['deliver_ok'] + 0.15, 'home', ha='center', fontsize=7, color=INK)
    ax.set_xticks(range(n))
    ax.set_xticklabels([f"#{r['episode']}" for r in rows], fontsize=8)
    ax.set_ylabel('payloads delivered')
    top = max([r['deliver_ok'] for r in rows] + [1])
    ax.set_yticks(range(top + 1)); ax.set_ylim(0, top + 0.7)
    ax.legend(handles=[Patch(color=PASS, label='success'), Patch(color=PART, label='delivered some'), Patch(color=FAIL, label='nothing delivered'),
                       Patch(color=GREY, label='no success rule')][:4 if any(r['success'] is None for r in rows) else 3],
              loc='upper left', ncol=4, frameon=False, fontsize=8)
    fig.tight_layout(); fig.savefig(figdir / 'fig_outcomes.png', dpi=160); plt.close(fig)
    figs['outcomes'] = ('figures/fig_outcomes.png', 'How many boxes each run delivered. Green = full success, orange = delivered some, red = delivered nothing; "home" = it landed back at home')
    # how reliable each step is
    if by_action:
        order = [a for a in ('SEARCH', 'APPROACH', 'PICKUP', 'DELIVER', 'HOME') if a in by_action] + sorted(a for a in by_action if a not in ('SEARCH', 'APPROACH', 'PICKUP', 'DELIVER', 'HOME'))
        fig, ax = plt.subplots(figsize=(7, 0.5 * len(order) + 1.0))
        for i, k in enumerate(order):
            t, ok = by_action[k]
            y = len(order) - 1 - i
            pct = ok / t * 100 if t else 0
            ax.barh(y, 100, color='#e6ebe8', height=0.6)
            ax.barh(y, pct, color=PASS if pct >= 90 else (PART if pct >= 70 else FAIL), height=0.6)
            ax.text(101.5, y, f'{pct:.0f}%  ({ok} of {t})', va='center', fontsize=9)
        ax.set_yticks(range(len(order))); ax.set_yticklabels(list(reversed(order)), fontsize=9)
        ax.set_xlim(0, 125); ax.set_xticks([0, 25, 50, 75, 100]); ax.set_xticklabels(['0%', '25%', '50%', '75%', '100%'], fontsize=8)
        ax.tick_params(axis='y', length=0)
        fig.tight_layout(); fig.savefig(figdir / 'fig_by_action.png', dpi=160); plt.close(fig)
        figs['by_action'] = ('figures/fig_by_action.png', 'How often each kind of step worked when the Mind chose it. Green 90% or more, orange 70 to 89%, red under 70%: the shortest bar is the weakest step. Steps with no recorded result, and searches made when nothing was left to find, are left out (they are counted in the failures table)')

    # every run as a row of its steps: where each run went wrong, at a glance
    if any(steps.get(r['episode']) for r in rows):
        maxr = max([len(steps.get(r['episode'], [])) for r in rows] + [1])
        fig, ax = plt.subplots(figsize=(min(10, 2.2 + 0.52 * maxr), 0.42 * n + 1.1))
        for yi, r in enumerate(rows):
            y = n - 1 - yi
            for xi, s_ in enumerate(steps.get(r['episode'], [])):
                col = PASS if s_['ok'] else (FAIL if s_['ok'] is False else GREY)
                ax.add_patch(plt.Rectangle((xi + 0.06, y + 0.12), 0.88, 0.76, color=col))
                ax.text(xi + 0.5, y + 0.5, (s_['skill'] or '?')[0], ha='center', va='center', fontsize=8, color='white', fontweight='bold')
            end = len(steps.get(r['episode'], []))
            mark = 'success' if r['success'] else ('never ended' if r['still_running'] else ('home, ' + str(r['deliver_ok']) + ' delivered' if r['home_ok'] else str(r['deliver_ok']) + ' delivered'))
            ax.text(end + 0.25, y + 0.5, mark, va='center', fontsize=7.5, color=PASS if r['success'] else INK)
        ax.set_xlim(0, maxr + 3.2); ax.set_ylim(0, n)
        ax.set_yticks([n - 1 - i + 0.5 for i in range(n)]); ax.set_yticklabels([f"#{r['episode']}" for r in rows], fontsize=8)
        ax.set_xticks([i + 0.5 for i in range(maxr)]); ax.set_xticklabels([str(i + 1) for i in range(maxr)], fontsize=7)
        ax.set_xlabel('decision number'); ax.tick_params(length=0)
        for sp in ('left', 'bottom'):
            ax.spines[sp].set_visible(False)
        fig.tight_layout(); fig.savefig(figdir / 'fig_timelines.png', dpi=160); plt.close(fig)
        figs['timelines'] = ('figures/fig_timelines.png', 'Every run, decision by decision. Each square is one step the Mind chose (S search, A approach, P pickup, D deliver, H home): green worked, red failed, grey = result not recorded. Read across a row to see where that run went wrong')

    # worked example: flight path + decisions, battery and Q-values per decision
    if example and steps.get(example):
        st = steps[example]
        win, origin = tel if tel else ([], None)
        fig, ax = plt.subplots(figsize=(5.6, 5.6))
        if win and origin:
            la0, lo0 = origin[1], origin[2]
            X = [(t[2] - lo0) * math.cos(math.radians(la0)) * 111320 for t in win]
            Y = [(t[1] - la0) * 110540 for t in win]
            ax.plot(X, Y, color=BLUE, lw=1.4, label='flight path (telemetry, 1 Hz)')
        px, py, sz = WORLD['pad']
        ax.add_patch(plt.Rectangle((px - sz / 2, py - sz / 2), sz, sz, fill=False, ec=PASS, lw=1.5))
        ax.text(px, py - sz / 2 - 0.55, 'delivery pad', ha='center', fontsize=8, color=PASS)
        for (qx, qy, nm) in WORLD['platforms']:
            ax.add_patch(plt.Rectangle((qx - .15, qy - .15), .3, .3, color=GREY)); ax.text(qx, qy + .5, nm, ha='center', fontsize=8)
        ax.plot(0, 0, 'o', mfc='none', mec=INK); ax.text(0.4, 0.3, 'home', fontsize=8)
        for s in st:
            p = s['ws'].get('position')
            if p and len(p) >= 2:
                ax.plot(p[0], p[1], 'o', color=FAIL if s['ok'] is False else INK, ms=5)
                ax.text(p[0] + .25, p[1] - .45, f"R{s['round']}", fontsize=7)
        ax.set_aspect('equal'); ax.set_xlabel('x east (m)'); ax.set_ylabel('y north (m)'); ax.grid(alpha=.25)
        if win:
            ax.legend(loc='lower right', fontsize=8, frameon=False)
        fig.tight_layout(); fig.savefig(figdir / 'fig_example_path.png', dpi=160); plt.close(fig)
        figs['example_path'] = ('figures/fig_example_path.png', f'Run #{example} seen from above: the blue line is where Shadow flew, each dot is where the Mind made a decision (R1, R2...), red dots are steps that failed')
        bat = [(s['round'], s['ws'].get('battery')) for s in st if isinstance(s['ws'].get('battery'), (int, float))]
        qv = [(s['round'], sorted(s['args']['values'].values())) for s in st
              if isinstance(s['args'].get('values'), dict) and len(s['args']['values']) >= 2]
        if bat or qv:
            fig, axs = plt.subplots(1, 2 if (bat and qv) else 1, figsize=(9 if (bat and qv) else 5, 2.9))
            axs = list(axs) if hasattr(axs, '__len__') else [axs]
            k = 0
            if bat:
                a = axs[k]; k += 1
                a.plot([b[0] for b in bat], [b[1] * 100 for b in bat], marker='o', color=INK)
                for s in st:
                    if s['ok'] is False and isinstance(s['ws'].get('battery'), (int, float)):
                        a.plot(s['round'], s['ws']['battery'] * 100, 'o', color=FAIL, ms=8)
                a.set_xlabel('decision round'); a.set_ylabel('battery at decision (%)'); a.set_ylim(0, 100)
            if qv:
                a = axs[k]
                a.plot([q[0] for q in qv], [q[1][-1] for q in qv], marker='o', color=PASS, label='best action')
                a.plot([q[0] for q in qv], [q[1][-2] for q in qv], marker='s', color=GREY, label='runner-up')
                a.axhline(0, color='#ccc', lw=.8); a.set_xlabel('decision round'); a.set_ylabel('Q-value'); a.legend(frameon=False, fontsize=8)
            fig.tight_layout(); fig.savefig(figdir / 'fig_example_decisions.png', dpi=160); plt.close(fig)
            figs['example_decisions'] = ('figures/fig_example_decisions.png', f'Run #{example}: battery left at each decision (left), and how strongly the Mind preferred its choice over the next best option (right; the closer the two lines, the less sure it was)')
    return figs, None


# ================================================================== 3 RENDER
CSS = """
body{margin:0;background:#eef1ef;color:#1d2b24;font:16px/1.6 Georgia,'Times New Roman',serif}
main{max-width:860px;margin:32px auto;background:#fff;padding:56px 64px;box-shadow:0 1px 3px rgba(0,0,0,.08)}
h1{font:700 30px/1.25 Helvetica,Arial,sans-serif;margin:8px 0 6px} h2{font:700 19px Helvetica,Arial,sans-serif;margin:40px 0 8px;padding-top:12px;border-top:1px solid #dfe5e1}
h3,h4{font:700 15px Helvetica,Arial,sans-serif;margin:22px 0 6px}
.meta{font:13px/1.6 Helvetica,Arial,sans-serif;color:#5b6862} .kicker{font:600 12px Helvetica,Arial,sans-serif;letter-spacing:.14em;color:#5b6862}
table{border-collapse:collapse;width:100%;font:13px/1.4 Helvetica,Arial,sans-serif;margin:10px 0} th,td{border-bottom:1px solid #e3e8e5;padding:6px 8px;text-align:left;vertical-align:top} th{background:#f4f7f5}
figure{margin:18px 0;break-inside:avoid} figure img{width:100%;border:1px solid #e3e8e5} figcaption{font:13px/1.5 Helvetica,Arial,sans-serif;color:#5b6862;margin-top:6px}
.tag{display:inline-block;font:600 10px Helvetica,Arial,sans-serif;letter-spacing:.1em;padding:2px 7px;margin-left:8px;vertical-align:middle;border-radius:2px}
.zero{background:#fff3d6;color:#8a5a00} .auto{background:#e3f3ea;color:#16663f} .sys{background:#e6edf7;color:#2d4f80}
.runs td{white-space:nowrap}.yes{color:#1f8a5b;font-weight:700} .no{color:#c0392b;font-weight:700} .na{color:#9aa5a0}
.gap{border:2px dashed #e0c27a;background:#fffbf0;padding:14px 18px;font:14px/1.5 Helvetica,Arial,sans-serif;color:#6b5420}
.gap b{display:block;margin-bottom:4px}
.box{background:#f6f8f7;border-left:3px solid #4a6fa5;padding:12px 16px;font-size:15px;margin:10px 0}
code{font:12.5px Menlo,Consolas,monospace;background:#f2f4f3;padding:1px 4px} pre{background:#f2f4f3;padding:10px 12px;overflow:auto;font-size:12.5px}
.legend{font:12px Helvetica,Arial,sans-serif;color:#5b6862;background:#fafbfa;border:1px solid #e3e8e5;padding:10px 14px;margin-bottom:24px}
.small{font:12px/1.5 Helvetica,Arial,sans-serif;color:#5b6862}
@media (max-width:700px){main{padding:28px 20px;margin:0}}
@media print{body{background:#fff}main{box-shadow:none;margin:0;padding:0 8mm;max-width:none}h2{break-after:avoid}table{break-inside:auto}tr{break-inside:avoid}.noprint{display:none}}
@page{size:A4;margin:16mm 14mm}
"""

ZERO_HINTS = {
    'abstract': 'Write this last: what you tested, how, the main result and what it means.',
    'introduction': 'Why this experiment, what existed before, and the question it answers.',
    'discussion': 'Why the results came out like this: go through the failures below, the causes, and the limits.',
    'conclusion': 'Answer the question from the Introduction in 2 to 4 sentences.',
    'future work': 'What you will do next because of this.',
}


def zero_section(writeup, key, extra=''):
    t = (writeup.get(key) or '').strip()
    if t:
        return md_to_html(t) + extra
    return f'<div class="gap"><b>Zero writes this section.</b>{esc(ZERO_HINTS[key])} Write it in <code>writeup.md</code> in this report\'s folder (or in the Reports room), then rebuild.</div>' + extra


def fmt(v, nd=1, suf=''):
    if v is None:
        return '<span class="na">–</span>'
    if isinstance(v, float):
        return f'{v:.{nd}f}{suf}'
    return f'{v}{suf}'


def tr(cells, tag='td'):
    return '<tr>' + ''.join(f'<{tag}>{x}</{tag}>' for x in cells) + '</tr>'


def render(ctx):
    S, rows, figs = ctx['spec'], ctx['rows'], ctx['figs']
    n = len(rows)
    has_rule = ctx['rule'] is not None
    ns = sum(1 for r in rows if r['success'])
    AUTO = SYS = ZERO = ''   # Zer0: no working labels in the report itself
    W = ctx['writeup']
    tr_id, title = ctx['tr'], S.get('title') or 'Untitled'

    def fig(key, num):
        if key not in figs:
            return ''
        f, alt = figs[key]
        return f'<figure><img src="{f}" alt="{esc(alt)}"><figcaption>Figure {num}. {esc(alt)}.</figcaption></figure>'

    # --- method
    cmds = {}
    for r in rows:
        cmds[r['command']] = cmds.get(r['command'], 0) + 1
    in_sim = all(ctx['eps'][r['episode']]['run'] is not None for r in rows)
    spec_rows = [('Experiment', esc(', '.join(ctx['experiments'])) if ctx['experiments'] else 'None: these runs were chosen from past history, not run as a planned experiment'),
                 ('Where', esc({'sim': 'Simulation', 'bench': 'Bench', 'real': 'Real flight'}.get(S.get('domain'), S.get('domain') or ('Simulation' if in_sim else '')))),
                 ('Command', esc(S.get('command') or '')),
                 ('Commands used', '; '.join(f'“{esc(k)}” ({v} run{"s" if v != 1 else ""})' for k, v in cmds.items())),
                 ('Runs', f'{n}' + (f' (planned {esc(S["runs"])})' if S.get('runs') else '') + ': ' + ', '.join(f'#{r["episode"]}' for r in rows)),
                 ('What stayed the same', esc(S.get('conditions') or '')),
                 ('Success means', esc(S.get('success') or '')),
                 ('Success rule (checked against the data)', f'<code>{esc(ctx["rule"])}</code>' if has_rule else '<span class="no">none set, so no run is marked success or fail</span>'),
                 ('Dates', esc(ctx['date_range']))]
    spec_rows = [(k, v) for k, v in spec_rows if str(v).strip()]
    metrics_req = S.get('metrics') or []
    mrows = ''.join(tr([f'<code>{esc(m)}</code>', esc(METRICS.get(m, 'not measured: no source in the data yet'))]) for m in metrics_req)
    if ctx['rule']:
        mrows = mrows or ''
    rule_words = (f'<p class="small">How to read the rule: <code>deliver_ok</code> = boxes delivered, <code>home_ok</code> = landed home safely. '
                  f'So <code>{esc(ctx["rule"])}</code> means a run only counts as a success if that is true.</p>' if ctx['rule'] else '')
    warn = ''
    if S.get('runs') and isinstance(S.get('runs'), int) and n < S['runs']:
        warn += f'<p class="small">Fewer runs than planned ({n} of {S["runs"]}).</p>'
    if any(r['still_running'] for r in rows):
        warn += '<p class="small">Some runs never recorded an end (still marked running): their duration and battery are blank.</p>'
    codev = ctx['code_versions']
    if codev:
        warn += f'<p class="small">Runs span {codev} days; code may have changed between them unless the conditions say otherwise.</p>'

    # --- results
    if has_rule:
        head = f'<p><b>Success: {ns} of {n} runs ({ns / n * 100:.0f}%)</b> by the rule above.</p>' if n else ''
    else:
        head = '<p>No success rule, so this section shows what happened without marking success or fail.</p>'
    mstats = []
    for k, lab, suf in (('duration_s', 'Duration', ' s'), ('battery_used', 'Battery used', '%'), ('steps', 'Steps', ''),
                        ('failed_steps', 'Failed steps', ''), ('deliver_ok', 'Delivered', ''), ('pickup_retries', 'Pickup retries', '')):
        s = stats([r[k] for r in rows])
        if s:
            mstats.append(tr([lab, s['n'], fmt(round(s['mean'], 1), 1, suf), fmt(s['median'], 1, suf) if isinstance(s['median'], float) else fmt(s['median'], 1, suf), fmt(s['min'], 1, suf), fmt(s['max'], 1, suf)]))
    stat_t = ('<h3>Averages</h3><table><thead>' + tr(['Measure', 'Runs with data', 'Average', 'Middle value', 'Lowest', 'Highest'], 'th') + '</thead><tbody>' + ''.join(mstats) + '</tbody></table>'
              '<p class="small">“Runs with data” is how many runs had this recorded; the rest are left out rather than counted as zero. The middle value (median) is less thrown off by one unusual run than the average.</p>') if mstats else ''

    def vid(eid):
        m = [x for x in ctx['media'].get(eid, []) if x['status'] != 'failed']
        if not m:
            return '<span class="na">–</span>'
        return ' '.join(f'<a href="/lab/media/file/{esc(Path(x["path"]).name)}">{esc(Path(x["path"]).name)}</a>' for x in m)
    has_vid = any(ctx['media'].get(r['episode']) for r in rows)
    run_t = '<h3>Every run</h3><p class="small">One row per run. Steps = decisions the Mind made; Failed = how many of those failed; Delivered = boxes put on the pad; Home = landed back home; Battery used = share of the pack used, from Shadow\'s battery model (– = not recorded); Success = met the rule in the Method.</p><table class="runs"><thead>' + tr(['Run', 'Date', 'Steps', 'Failed', 'Delivered', 'Home', 'Time (s)', 'Battery used', 'Memory label', 'Success'] + (['Video'] if has_vid else []), 'th') + '</thead><tbody>' + ''.join(
        tr([f"#{r['episode']}", r['date'], r['steps'], r['failed_steps'], r['deliver_ok'], 'yes' if r['home_ok'] else 'no', fmt(r['duration_s']), fmt(r['battery_used'], 1, '%'),
            esc(r['label']), '<span class="na">–</span>' if r['success'] is None else ('<span class="yes">yes</span>' if r['success'] else '<span class="no">no</span>')] + ([vid(r['episode'])] if has_vid else []))
        for r in rows) + '</tbody></table>'
    cause_t = ''
    if ctx['causes']:
        un, nl = ctx['step_notes']
        un_note = (f' {un} more step{"s" if un != 1 else ""} had no result recorded (older runs rebuilt from logs) and {"are" if un != 1 else "is"} not counted as failures.' if un else '')
        cause_t = '<h3>Failures by cause</h3><p class="small">Every failed step across all runs, grouped by what went wrong.' + un_note + '</p><table><thead>' + tr(['Step', 'What went wrong', 'Count'], 'th') + '</thead><tbody>' + ''.join(
            tr([esc(k[0]), esc(k[1]), v]) for k, v in sorted(ctx['causes'].items(), key=lambda kv: -kv[1])) + '</tbody></table>'
    after_t = ''
    if ctx['after']:
        nxt = {}
        for _, _, a, b, _ in ctx['after']:
            nxt.setdefault(a, {}).setdefault(b, 0)
            nxt[a][b] += 1
        after_t = '<h3>What the Mind chose after a failed step</h3><p class="small">After each kind of failure, what the Mind decided to do next: try the same step again, try something else, or go home.</p><table><thead>' + tr(['Failed step', 'Next step chosen', 'Times'], 'th') + '</thead><tbody>' + ''.join(
            tr([esc(a), esc(b), v]) for a, d in nxt.items() for b, v in sorted(d.items(), key=lambda kv: -kv[1])) + '</tbody></table>'
    ex = ctx['example']
    ex_html = ''
    if ex:
        st = ctx['steps'].get(ex, [])
        e = ctx['eps'][ex]
        stp = '<table><thead>' + tr(['Round', 'Phase', 'Step', 'Result', 'Time (s)', 'Battery', 'Q best / runner-up'], 'th') + '</thead><tbody>' + ''.join(
            tr([s['round'], esc(s['ws'].get('phase', '')), esc(s['skill']), 'ok' if s['ok'] else ('<span class="no">failed</span>' if s['ok'] is False else '–'), fmt(s['dur']),
                fmt(s['ws']['battery'] * 100, 1, '%') if isinstance(s['ws'].get('battery'), (int, float)) else '–',
                (lambda v: f'{v[-1]:.1f} / {v[-2]:.1f}' if len(v) >= 2 else '–')(sorted(s['args']['values'].values())) if isinstance(s['args'].get('values'), dict) else '–'])
            for s in st) + '</tbody></table>'
        ex_html = (f'<h3>Worked example: run #{ex}</h3><p class="small">Command “{esc(e["command"])}”. {len(st)} steps'
                   + (f' in {e["ended"] - e["started"]:.0f} s' if e['ended'] else '') + '. Chosen as the latest successful run with positions recorded'
                   + (' (set in the spec).' if S.get('example_episode') == ex else '.') + '</p>' + stp)
    tel_note = ''
    if ctx['tel_battery'] and ex:
        tel_note = (f'<p class="small">Autopilot telemetry battery during run #{ex}: {", ".join(str(b) + "%" for b in ctx["tel_battery"])}. '
                    f'Shadow\'s battery model: {fmt(ctx["eps"][ex]["b0"] * 100 if ctx["eps"][ex]["b0"] is not None else None, 1, "%")} to {fmt(ctx["eps"][ex]["b1"] * 100 if ctx["eps"][ex]["b1"] is not None else None, 1, "%")}.</p>')

    fignum = iter(range(2 if (SYSTEM / 'diagram.json').exists() else 1, 20))
    results = (head + run_t + fig('outcomes', next(fignum)) + fig('timelines', next(fignum)) + stat_t + fig('by_action', next(fignum))
               + cause_t + after_t + ex_html + fig('example_path', next(fignum)) + fig('example_decisions', next(fignum)) + tel_note)
    if ctx['fig_note']:
        results += f'<p class="small">{esc(ctx["fig_note"])}</p>'

    # --- discussion helper: failures with verbatim reasons (data, not interpretation)
    flist = ''.join(f'<li>#{eid} R{s["round"]} {esc(s["skill"])}: {esc(s["result"][:220])}</li>' for eid, s in ctx['fails'][:40])
    disc_help = (f'<div class="box small noprint"><b>From the data, for you to explain:</b><ul>{flist}</ul></div>' if flist and ctx['status'] != 'final' else '')

    # --- intro helper: the spec
    intro_help = ''
    if (S.get('goal') or S.get('hypothesis')) and ctx['status'] != 'final':
        intro_help = f'<div class="box small"><b>From your spec:</b> Goal: {esc(S.get("goal") or "–")}<br>Hypothesis: {esc(S.get("hypothesis") or "–")}</div>'

    # --- system description
    sv, secs = ctx['system']
    if secs:
        dia = system_diagram()
        sys_html = ((f'<figure style="margin:6px 0 14px">{dia}<figcaption>Figure 1. How Shadow\'s parts connect.</figcaption></figure>' if dia else '')
                    + f'<p class="small">System description version {esc(sv or "unversioned")}, from <code>lab/reports/_system/</code>.</p>'
                    + ''.join(f'<h3>2.{i + 1} {esc(t)}</h3>{h}' for i, (t, h, _) in enumerate(secs)))
    else:
        sys_html = '<div class="gap"><b>No system description yet.</b>Write it once in <code>lab/reports/_system/</code>; every report pulls it in.</div>'

    # --- appendix
    g = ctx['git']
    git_t = '<table><thead>' + tr(['Repository', 'Commit', 'Uncommitted files', 'Note'], 'th') + '</thead><tbody>' + ''.join(
        tr([esc(k), f'<code>{esc(v.get("commit"))}</code>' if v.get('commit') else '<span class="na">–</span>', esc(v.get('dirty', '')), esc(v.get('note', ''))]) for k, v in g.items()) + '</tbody></table>'
    src_t = '<table><thead>' + tr(['Source', 'Rows used'], 'th') + '</thead><tbody>' + ''.join(tr([f'<code>{esc(k)}</code>', v]) for k, v in ctx['sources'].items()) + '</tbody></table>'
    fail_v = ''.join(f'<li>#{eid} R{s["round"]} {esc(s["skill"])}: {esc(s["result"])}</li>' for eid, s in ctx['fails'])

    status = esc(ctx['status'])
    draft_note = ('' if ctx['status'] == 'final' else
                  '<div class="legend noprint">Draft: this note disappears when the report is marked final.</div>')
    built = dt.datetime.now().strftime('%d %B %Y %H:%M')
    return f'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{esc(tr_id)} {esc(title)}</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style></head><body><main>
{draft_note}
<div class="kicker">ZEROGRAVITY R&amp;D · TECHNICAL REPORT {esc(tr_id)}</div>
<h1>{esc(title)}</h1>
<div class="meta">Author: {esc(ctx["author"])} · Built: {built} · Status: {status} · Experiment: {esc(", ".join(ctx["experiments"]) or "retro")} · Runs: {n} · Data: {esc(ctx["date_range"])}</div>

<h2>Abstract {ZERO}</h2>{zero_section(W, "abstract")}
<h2>1. Introduction {ZERO}</h2>{zero_section(W, "introduction", intro_help)}
<h2>2. System description {SYS}</h2>{sys_html}
<h2>3. Method {AUTO}</h2><table><tbody>{"".join(tr([k, v]) for k, v in spec_rows)}</tbody></table>
{"<h3>Metrics</h3><table><thead>" + tr(["Metric", "Where it comes from"], "th") + "</thead><tbody>" + mrows + "</tbody></table>" if mrows else ""}
{rule_words}<p class="small">Each run also has a pass / fail label in memory, but that only says whether the run ended normally. Success in this report is decided by the rule above.</p>{warn}
<h2>4. Results {AUTO}</h2>{results}
<h2>5. Discussion {ZERO}</h2>{zero_section(W, "discussion", disc_help)}
<h2>6. Conclusion {ZERO}</h2>{zero_section(W, "conclusion")}
<h2>7. Future work {ZERO}</h2>{zero_section(W, "future work")}
<h2>Appendix {AUTO}</h2>
<h3>A. Code versions at build time</h3>{git_t}
<h3>B. Data sources</h3>{src_t}
<h3>C. Spec</h3><pre>{esc(ctx["spec_text"])}</pre>
<h3>D. Failure messages (verbatim)</h3>{"<ul class=small>" + fail_v + "</ul>" if fail_v else "<p class=small>None.</p>"}
<p class="small">Generated {dt.datetime.now(dt.timezone.utc).strftime("%d %b %Y %H:%M UTC")} by report.py.</p>
</main></body></html>'''


def render_md(ctx):
    S, rows = ctx['spec'], ctx['rows']
    W = ctx['writeup']
    out = [f"# {ctx['tr']}: {S.get('title') or 'Untitled'}", '',
           f"Author: {ctx['author']} · Status: {ctx['status']} · Experiment: {', '.join(ctx['experiments']) or 'retro'} · Runs: {len(rows)}", '']
    for key, head in (('abstract', 'Abstract'), ('introduction', '1. Introduction')):
        out += [f'## {head}', '', W.get(key) or '_Zero writes this section._', '']
    out += ['## 2. System description', '', 'See `lab/reports/_system/`.', '', '## 3. Method', '',
            f"- Command: {S.get('command') or 'not stated'}", f"- Success rule: `{ctx['rule']}`" if ctx['rule'] else '- Success rule: not set',
            f"- Episodes: {', '.join('#' + str(r['episode']) for r in rows)}", '', '## 4. Results', '']
    if ctx['rule'] is not None and rows:
        ns = sum(1 for r in rows if r['success'])
        out += [f'Success: {ns} of {len(rows)} runs ({ns / len(rows) * 100:.0f}%).', '']
    out += ['| Run | Steps | Failed | Delivered | Home | Time (s) | Battery used | Success |', '|---|---|---|---|---|---|---|---|']
    for r in rows:
        out.append(f"| #{r['episode']} | {r['steps']} | {r['failed_steps']} | {r['deliver_ok']} | {'yes' if r['home_ok'] else 'no'} | "
                   f"{r['duration_s'] if r['duration_s'] is not None else '–'} | {str(r['battery_used']) + '%' if r['battery_used'] is not None else '–'} | "
                   f"{'–' if r['success'] is None else ('yes' if r['success'] else 'no')} |")
    out.append('')
    for key, f in ctx['figs'].items():
        out += [f'![{f[1]}]({f[0]})', '']
    for key, head in (('discussion', '5. Discussion'), ('conclusion', '6. Conclusion'), ('future work', '7. Future work')):
        out += [f'## {head}', '', W.get(key) or '_Zero writes this section._', '']
    return '\n'.join(out)


def find_chrome():
    for n in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser'):
        p = shutil.which(n)
        if p:
            return p
    for p in ('/snap/bin/chromium', '/usr/bin/google-chrome'):
        if Path(p).exists():
            return p
    return None


def make_pdf(folder):
    chrome = find_chrome()
    if not chrome:
        return 'no Chrome/Chromium found: PDF skipped (open index.html and print to PDF instead)'
    try:
        r = subprocess.run([chrome, '--headless=new', '--disable-gpu', '--no-sandbox', '--no-pdf-header-footer',
                            f'--print-to-pdf={folder / "report.pdf"}', (folder / 'index.html').as_uri()],
                           capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f'PDF failed: {e}'
    return None if (folder / 'report.pdf').exists() else f'PDF failed: {r.stderr.strip()[-200:]}'


# ================================================================== commands
def report_folders():
    REPORTS.mkdir(parents=True, exist_ok=True)
    return [d for d in sorted(REPORTS.iterdir()) if d.is_dir() and TR_RE.match(d.name)]


def build(a):
    eid = a.id.upper() if a.id else None
    if eid and not ID_RE.match(eid):
        sys.exit(f'{eid} is not an experiment id like EXP-005')
    if eid and eid.startswith('DBG'):
        sys.exit(f'{eid} is a debug log: debug runs never go into reports. Prove the fix with an experiment.')
    spec, spec_text = {}, ''
    if eid:
        spec = load_spec(eid)
        if spec is None:
            sys.exit(f'No spec lab/experiments/{eid}.yaml')
        spec_text = (EXP_DIR / f'{eid}.yaml').read_text()
    if a.title:
        spec['title'] = a.title
    if a.success_rule:
        spec['success_rule'] = a.success_rule
    if not eid and not a.episodes:
        sys.exit('Give an experiment id, or --episodes for a retro report.')
    if not eid:
        spec.setdefault('title', 'Retro report')
        spec_text = '\n'.join(f'{k}: {v}' for k, v in spec.items()) + f'\nepisodes: {a.episodes}\n'

    with sqlite3.connect(f'file:{DB}?mode=ro', uri=True, timeout=5) as c:
        ids = []
        if eid:
            cols = {r[1] for r in c.execute('PRAGMA table_info(memory_episodes)')}
            if 'experiment_id' in cols:
                ids = [r[0] for r in c.execute('SELECT id FROM memory_episodes WHERE experiment_id = ? ORDER BY id', (eid,))]
        ids = sorted(set(ids) | set(parse_ids(a.episodes)))
        if not ids:
            sys.exit(f'No runs tagged {eid} yet. Start the experiment, do the runs, then build.' if eid else 'No episodes given.')
        eps, steps, media = extract(c, ids)
        missing = [i for i in ids if i not in eps]
        if missing:
            sys.exit(f'No such episode: {missing}')
        names = set(METRICS) | {'duration_s', 'battery_used', 'steps', 'failed_steps', 'deliver_ok', 'home_ok'}
        rule = spec.get('success_rule') or None
        rule_fn = safe_rule(rule, names - {'success_rate'}) if rule else None
        rows, causes, fails, after, by_action, step_notes = transform(eps, steps, rule_fn)
        example = pick_example(rows, steps, spec.get('example_episode'))
        tel, tel_batt = None, []
        if example:
            e = eps[example]
            got = telemetry(c, e['run'], e['started'], e['ended'])
            if got:
                tel = got
                tel_batt = sorted({round(t[4]) for t in got[0] if t[4] is not None})
        n_tel = len(tel[0]) if tel else 0

    # report folder: reuse the one already built for this experiment (keeps writeup.md and the number)
    folders = report_folders()
    folder = None
    for d in folders:
        bj = d / 'build.json'
        try:
            b = json.loads(bj.read_text())
        except (OSError, ValueError):
            continue
        if a.tr and d.name.startswith(a.tr.upper() + '_'):
            folder = d
            break
        if not a.tr and eid and eid in (b.get('experiments') or []):
            folder = d
            break
        if not a.tr and not eid and b.get('episodes') == ids and not b.get('experiments'):
            folder = d
            break
    if folder is None:
        if a.tr:
            if not re.fullmatch(r'TR-\d{3,}', a.tr.upper()):
                sys.exit('--tr must look like TR-002')
            trid = a.tr.upper()
        else:
            nums = [int(TR_RE.match(d.name).group(1)) for d in folders]
            trid = f'TR-{max(nums, default=0) + 1:03d}'
        folder = REPORTS / f'{trid}_{slugify(spec.get("title"))}_{dt.date.today().isoformat()}'
    trid = TR_RE.match(folder.name).group(0)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'data').mkdir(exist_ok=True)
    wf = folder / 'writeup.md'
    if not wf.exists():
        wf.write_text(WRITEUP_TEMPLATE)
    old = {}
    try:
        old = json.loads((folder / 'build.json').read_text())
    except (OSError, ValueError):
        pass

    if (folder / 'figures').exists():
        shutil.rmtree(folder / 'figures')
    figs, fig_note = figures(folder / 'figures', rows, by_action, steps, example, tel)

    t0 = min(e['started'] for e in eps.values())
    t1 = max((e['ended'] or e['started']) for e in eps.values())
    days = (dt.date.fromtimestamp(t1) - dt.date.fromtimestamp(t0)).days + 1
    ctx = {
        'tr': trid, 'spec': spec, 'spec_text': spec_text, 'experiments': [eid] if eid else [], 'rows': rows, 'eps': eps, 'steps': steps,
        'media': media, 'figs': figs, 'fig_note': fig_note, 'rule': rule, 'causes': causes, 'fails': fails, 'after': after,
        'example': example, 'tel_battery': tel_batt, 'step_notes': step_notes, 'writeup': read_writeup(wf), 'system': read_system(), 'git': git_info(),
        'status': old.get('status', 'draft'), 'author': spec.get('author') or 'Zero (Sidyfon-Nseabasi Afangide)',
        'date_range': f'{dt.datetime.fromtimestamp(t0):%d %b %Y} to {dt.datetime.fromtimestamp(t1):%d %b %Y}',
        'code_versions': days if days > 1 else 0,
        'sources': {'memory_episodes': len(eps), 'memory_steps': sum(len(v) for v in steps.values()),
                    f'simulated_telemetry (run #{eps[example]["run"]})' if example else 'simulated_telemetry': n_tel,
                    'media': sum(len(v) for v in media.values())},
    }
    (folder / 'index.html').write_text(render(ctx))
    (folder / 'report.md').write_text(render_md(ctx))
    (folder / 'spec.yaml').write_text(spec_text)
    with open(folder / 'data' / 'runs.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    with open(folder / 'data' / 'steps.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['episode', 'round', 'skill', 'ok', 'duration_s', 'phase', 'battery', 'result'])
        for e in ids:
            for s in steps.get(e, []):
                w.writerow([e, s['round'], s['skill'], s['ok'], s['dur'], s['ws'].get('phase'), s['ws'].get('battery'), s['result']])
    pdf_note = None if a.no_pdf else make_pdf(folder)
    ns = sum(1 for r in rows if r['success'])
    b = {'tr': trid, 'title': spec.get('title'), 'experiments': ctx['experiments'], 'episodes': ids, 'status': ctx['status'],
         'built': dt.datetime.now().timestamp(), 'first_built': old.get('first_built') or dt.datetime.now().timestamp(),
         'builds': (old.get('builds') or 0) + 1, 'runs': len(rows), 'success': ns if rule else None, 'rule': rule,
         'figures': len(figs), 'pdf': (folder / 'report.pdf').exists() and not a.no_pdf, 'notes': [x for x in (fig_note, pdf_note) if x],
         # for the Write step's helper boxes (facts only)
         'goal': spec.get('goal') or '', 'hypothesis': spec.get('hypothesis') or '', 'command': spec.get('command') or '',
         'causes': [[k[0], k[1], v] for k, v in sorted(causes.items(), key=lambda kv: -kv[1])][:10],
         'failed_steps': len(fails), 'example': example,
         'date_range': ctx['date_range']}
    (folder / 'build.json').write_text(json.dumps(b, indent=1))
    print(f'{trid} built: {folder}')
    print(f"  {len(rows)} runs" + (f', success {ns}/{len(rows)}' if rule else ', no success rule') + f', {len(figs)} figures'
          + (', PDF' if b['pdf'] else ''))
    for x in b['notes']:
        print('  note:', x)
    empty = [k for k in ('abstract', 'introduction', 'discussion', 'conclusion', 'future work') if not ctx['writeup'].get(k)]
    if empty:
        print(f"  your sections still empty: {', '.join(empty)} (writeup.md)")


def cmd_list(a):
    for d in report_folders():
        try:
            b = json.loads((d / 'build.json').read_text())
        except (OSError, ValueError):
            b = {}
        print(f"{d.name:55} {b.get('status', '?'):6} {', '.join(b.get('experiments') or ['retro']):10} {b.get('runs', '?')} runs")


def final_checks(d, b):
    """What a careful reader would catch. Run before a report is marked final."""
    out = []
    if not b.get('rule'):
        out.append('No success rule: the Results can\'t mark any run as a success or a failure.')
    wu = read_writeup(d / 'writeup.md')
    empty = [k for k in ('abstract', 'introduction', 'discussion', 'conclusion', 'future work') if not wu.get(k)]
    if empty:
        out.append('Empty sections: ' + ', '.join(empty) + '.')
    text = '\n'.join(wu.values())
    runs, succ = b.get('runs'), b.get('success')
    for m in re.finditer(r'\b(\d+)\s+(?:of|out of)\s+(?:the\s+|my\s+)?(\d+)\s+(?:\w+\s+){0,2}?runs\b', text):
        x, y = int(m.group(1)), int(m.group(2))
        if runs is not None and y == runs and succ is not None and x != succ and 'succe' in text[max(0, m.start() - 80):m.end() + 40]:
            out.append(f'Your text says "{m.group(0)}" but the Results show {succ} of {runs} successful.')
        elif runs is not None and y != runs and y > 2:
            out.append(f'Your text says "{m.group(0)}" but this report has {runs} runs.')
    vf = SYSTEM / 'VERSION'
    if vf.exists() and 'draft' in vf.read_text().lower():
        out.append('The system description is still marked draft (lab/reports/_system/VERSION).')
    dirty = [f'{k} ({v["dirty"]} files)' for k, v in git_info().items() if v.get('dirty')]
    if dirty:
        out.append('Uncommitted code, so the commit codes in the appendix are not the code that ran: ' + ', '.join(dirty) + '.')
    if 'shadow_ws/scripts' in git_info():
        out.append('~/shadow_ws/scripts is not in any git repo.')
    return out


def cmd_status(a):
    for d in report_folders():
        if d.name.startswith(a.tr.upper() + '_'):
            p = d / 'build.json'
            b = json.loads(p.read_text())
            if a.status == 'final' and not a.force:
                problems = final_checks(d, b)
                if problems:
                    print(f'{d.name}: NOT marked final. Check these first:')
                    for x in problems:
                        print('- ' + x)
                    print('Fix them and rebuild, or mark final anyway with --force.')
                    sys.exit(2)
            b['status'] = a.status
            p.write_text(json.dumps(b, indent=1))
            print(f'{d.name}: {a.status} (rebuild to show it in the report)')
            return
    sys.exit(f'No report {a.tr}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('build')
    p.add_argument('id', nargs='?')
    p.add_argument('--episodes', default='')
    p.add_argument('--title')
    p.add_argument('--success-rule', dest='success_rule')
    p.add_argument('--tr')
    p.add_argument('--no-pdf', action='store_true')
    sub.add_parser('list')
    p = sub.add_parser('status'); p.add_argument('tr'); p.add_argument('status', choices=['draft', 'final']); p.add_argument('--force', action='store_true')
    a = ap.parse_args()
    {'build': build, 'list': cmd_list, 'status': cmd_status}[a.cmd](a)


if __name__ == '__main__':
    main()
