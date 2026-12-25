#!/usr/bin/env python3
"""mdv-tui — the study desk in the terminal: a clone of the study-desk website screens.

    mdv --tui    opens it. Tabs: Study, Plan, Board, History, Practice, Library.

The screens read the same data as `mdv --desk`: the study-desk export in
09_Study_Desk_Data, the plan files in 00_Plan, the local timer and the flashcard
state. Actions write through the same tested mdv functions the commands use, so
the timer, mistakes and chapter ticks behave exactly like the commands.

Keys: h and l (or the left and right arrows, or Tab) switch tabs. j and k (or the
up and down arrows) scroll, PgUp and PgDn page, g and G go to the top and the
bottom. 1 to 5 start a subject timer on the Study tab, x stops, p starts a
pomodoro, L logs minutes. On Plan, t ticks a chapter (it asks for your words).
On Practice, f fixes a mistake, m logs one, s starts a suggested drill's
timer, o opens its notes, c runs the flashcard quiz. On Library, Enter opens a
folder or a note in neovim, u goes up. Esc cancels any question these keys ask
at the bottom, and nothing changes.

a opens the AI panel on any tab: pi on the local qwen4 with the study brief and
the text of the tab you are on. Press i or Enter, type a question, Enter sends; the answer
streams in beside the tab while the TUI keeps running. a closes the panel, A
leaves for the full interactive agent and comes back. ? shows all keys, q leaves.
"""
import contextlib
import curses
import importlib.machinery
import importlib.util
import io
import json
import os
import queue
import re
import signal
import subprocess
import sys
import textwrap
import threading
import time
import unicodedata
import uuid
import datetime

os.environ.setdefault('ESCDELAY', '25')  # Esc answers at once, not after a second

HERE = os.path.dirname(os.path.realpath(__file__))

# run under the rich venv when there is one, like mdv itself does
_v = os.path.expanduser('~/.local/share/mdv-studio-venv/bin/python')
if os.path.exists(_v) and os.path.realpath(sys.executable) != os.path.realpath(_v):
    os.execv(_v, [_v, os.path.realpath(__file__)] + sys.argv[1:])

_loader = importlib.machinery.SourceFileLoader('mdv_core', os.path.join(HERE, 'mdv'))
spec = importlib.util.spec_from_loader('mdv_core', _loader)
mdv = importlib.util.module_from_spec(spec)
_loader.exec_module(mdv)

TABS = ['Study', 'Plan', 'Board', 'History', 'Practice', 'Library']
NAV = 'a AI · h/l tabs · j/k scroll · g/G top/end · ? help · q quit'
FOOT = {
    'Study': '1-5 start · x stop · p pomodoro · L log time · ' + NAV,
    'Plan': 't tick a group · ' + NAV,
    'Board': NAV,
    'History': NAV,
    'Practice': 'f fix · m log mistake · s/o drill timer/notes · c quiz · ' + NAV,
    'Library': 'Enter open · u up · j/k select · g/G first/last · a AI · h/l tabs · ? help · q quit',
}
HELP = [
    ('Study', ['1 to 5   start the subject timer (asks for a topic)', 'x   stop the timer and log the time',
               'p   pomodoro blocks (asks which subject)', 'L   log minutes studied away from the PC']),
    ('Plan', ['t   tick a group: subject, number, your own words',
              '   (goes into 02_STATUS.md, logged in TICK_LOG.md)']),
    ('Board and History', ['   read only: exam countdown, pace per subject, weeks', '   to the last exam, papers; the last 7 days',
                           '   recorded mocks (add one with mdv --mock)']),
    ('Practice', ['f   fix the mistake you name (adds a check a week later)', 'm   log a new mistake',
                  's   start the timer for a drill · o   open its notes',
                  'c   the flashcard quiz (comes back here after)']),
    ('Library', ['Enter   open a folder, or a note in neovim', 'u   go up one folder',
                 'j/k   move the selection; g/G first and last']),
    ('AI panel', ['a   open or close the panel on any tab', 'i or Enter   type a question (Enter sends)',
                  '   (a question without an answer stays in the input line)',
                  'K   stop the answer · N   new conversation', '[ ]   scroll the panel up and down',
                  'A   the full interactive agent, then back here']),
    ('Moving around', ['h l   previous and next tab (also arrows, Tab)', 'j k   scroll (also up and down arrows)',
                       'PgUp PgDn   a page (also Ctrl-U, Ctrl-D, Space)', 'g G   top and bottom (also Home, End)',
                       'Esc   cancel a question at the bottom (nothing changes)',
                       '?   this page · q   leave']),
]


# ---------------------------------------------------------------- colour

# A row is a plain string or a list of (text, style) pieces. Styles: '' normal, h header,
# dim, faint, ok (green, done), due (yellow), late (red), acc (accent), key (a key chip),
# sel (the selected line). ATTR maps them to curses attributes once colour is set up.
ATTR = {}


def init_colours():
    """Colour pairs on a dark background. Falls back to bold, dim and reverse without colour."""
    A = curses
    base = {'': A.A_NORMAL, 'h': A.A_BOLD, 'dim': A.A_DIM, 'faint': A.A_DIM, 'ok': A.A_BOLD,
            'due': A.A_BOLD, 'late': A.A_BOLD | A.A_UNDERLINE, 'acc': A.A_BOLD, 'key': A.A_REVERSE,
            'sel': A.A_REVERSE, 'bar': A.A_REVERSE, 'tabon': A.A_BOLD, 'taboff': A.A_REVERSE,
            'brand': A.A_REVERSE | A.A_BOLD, 'foot': A.A_DIM, 'msg': A.A_BOLD, 'you': A.A_BOLD,
            'run': A.A_BOLD, 'panel': A.A_NORMAL, 'rule': A.A_DIM, 'fkey': A.A_REVERSE | A.A_BOLD}
    ATTR.clear()
    ATTR.update(base)
    if not curses.has_colors():
        return
    try:
        curses.start_color()
        curses.use_default_colors()
    except curses.error:
        return
    rich = curses.COLORS >= 256
    bg = 234 if rich else curses.COLOR_BLACK
    bar = 236 if rich else curses.COLOR_BLACK
    pbg = 235 if rich else curses.COLOR_BLACK
    C = (lambda n256, n8: n256 if rich else n8)
    spec = {  # style: (fg, bg, extra attribute)
        '': (C(252, curses.COLOR_WHITE), bg, 0),
        'h': (C(117, curses.COLOR_CYAN), bg, A.A_BOLD),
        'dim': (C(245, curses.COLOR_WHITE), bg, 0 if rich else A.A_DIM),
        'faint': (C(239, curses.COLOR_WHITE), bg, 0 if rich else A.A_DIM),
        'ok': (C(114, curses.COLOR_GREEN), bg, 0),
        'due': (C(221, curses.COLOR_YELLOW), bg, 0),
        'late': (C(203, curses.COLOR_RED), bg, A.A_BOLD),
        'acc': (C(117, curses.COLOR_CYAN), bg, 0),
        'key': (C(234, curses.COLOR_BLACK), C(117, curses.COLOR_CYAN), A.A_BOLD),
        'sel': (C(255, curses.COLOR_WHITE), C(24, curses.COLOR_BLUE), A.A_BOLD),
        'bar': (C(250, curses.COLOR_WHITE), bar, 0),
        'tabon': (C(234, curses.COLOR_BLACK), C(117, curses.COLOR_CYAN), A.A_BOLD),
        'taboff': (C(246, curses.COLOR_WHITE), bar, 0),
        'brand': (C(117, curses.COLOR_CYAN), bar, A.A_BOLD),
        'foot': (C(246, curses.COLOR_WHITE), bar, 0),
        'msg': (C(221, curses.COLOR_YELLOW), bar, A.A_BOLD),
        'you': (C(117, curses.COLOR_CYAN), pbg, A.A_BOLD),
        'run': (C(114, curses.COLOR_GREEN), bg, A.A_BOLD),
        'panel': (C(252, curses.COLOR_WHITE), pbg, 0),
        'rule': (C(238, curses.COLOR_WHITE), bg, 0 if rich else A.A_DIM),
        'pdim': (C(245, curses.COLOR_WHITE), pbg, 0 if rich else A.A_DIM),
        'perr': (C(203, curses.COLOR_RED), pbg, A.A_BOLD),
        'ptitle': (C(234, curses.COLOR_BLACK), C(114, curses.COLOR_GREEN), A.A_BOLD),
        'fkey': (C(117, curses.COLOR_CYAN), bar, A.A_BOLD),
    }
    for i, (name, (fg, b, extra)) in enumerate(spec.items(), 1):
        try:
            curses.init_pair(i, fg, b)
            ATTR[name] = curses.color_pair(i) | extra
        except curses.error:
            pass
    ATTR.setdefault('pdim', curses.A_DIM)
    ATTR.setdefault('perr', curses.A_BOLD)
    ATTR.setdefault('ptitle', curses.A_REVERSE)
    ATTR.setdefault('fkey', curses.A_BOLD)


def plain(row):
    return row if isinstance(row, str) else ''.join(t for t, _ in row)


def safe(text):
    """Text curses can draw: tabs and control codes become spaces, broken file-name bytes a ?."""
    if text.isascii() and text.isprintable():
        return text
    text = text.encode('utf-8', 'replace').decode('utf-8')
    return ''.join(' ' if unicodedata.category(c) == 'Cc' else c for c in text)


def cells(text):
    """Screen columns a text takes: emoji and Chinese letters take two, joined accents none."""
    if text.isascii():
        return len(text)
    return sum(0 if unicodedata.category(c) in ('Mn', 'Me', 'Cf') else
               2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in text)


def cut_cells(text, width):
    """The start of a text that fits in this many columns."""
    if cells(text) <= width:
        return text
    n = 0
    while n < len(text) and cells(text[:n + 1]) <= width:
        n += 1
    return text[:n]


def tail_cells(text, width):
    """The end of a text that fits in this many columns (what you are typing)."""
    while text and cells(text) > width:
        text = text[1:]
    return text


def put(win, y, x, row, width, fill=None):
    """Draw one row of pieces at (y, x), cut to width. fill pads the rest in that style."""
    if width <= 0:
        return
    pieces = [(row, '')] if isinstance(row, str) else row
    pieces = [(safe(t), style) for t, style in pieces]
    cut = sum(cells(t) for t, _ in pieces) > width  # a cut row ends in … so it does not look whole
    used = 0
    for text, style in pieces:
        if used >= width:
            break
        whole, text = text, cut_cells(text, width - used)
        if cut and text.strip() and (text != whole or used + cells(text) == width):
            text = cut_cells(text, width - used - 1) + '…'
            pieces = None  # nothing fits after the …
        try:
            win.addstr(y, x + used, text, ATTR.get(style, 0))
        except curses.error:
            pass  # writing the very last cell of the screen raises; the text is drawn
        used += cells(text)
        if pieces is None:
            break
    if fill is not None and used < width:
        try:
            win.addstr(y, x + used, ' ' * (width - used), ATTR.get(fill, 0))
        except curses.error:
            pass


def bar(pct, width=16, style='ok'):
    """A coloured progress bar with the percentage after it."""
    pct = max(0, min(100, int(round(pct))))
    n = round(pct * width / 100)
    return [('█' * n, style), ('░' * (width - n), 'faint'), (f' {pct:3d}%', 'dim')]


def head(title, note=''):
    return [(title, 'h')] + ([('   ' + note, 'dim')] if note else [])


def clean(text):
    """Markdown links and stray spaces out, so a line reads like the website shows it."""
    return ' '.join(re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', text or '').replace('**', '').split())


def days_style(days, soon=7):
    if days is None:
        return 'dim'
    return 'late' if days < 0 else 'due' if days <= soon else 'dim'


def days_text(days):
    if days is None:
        return ''
    if days < 0:
        return f'{-days} day late' if days == -1 else f'{-days} days late'
    return 'today' if days == 0 else '1 day' if days == 1 else f'{days} days'


# ---------------------------------------------------------------- data and rows

CACHE = {}


def notes_signature():
    """The study notes and their edit times, looked at every two seconds at most."""
    if time.time() - CACHE.get('notes_at', 0) > 2:
        CACHE['notes'] = mdv.signature(mdv.default_study())
        CACHE['notes_at'] = time.time()
    return CACHE['notes']


def data():
    """The desk data, cached until one of its inputs, a note (flashcards live there) or the day changes."""
    sig = (mdv.desk_inputs(), notes_signature(), mdv.today())
    if CACHE.get('sig') != sig:
        CACHE['sig'] = sig
        CACHE['D'] = mdv.desk_data()
        CACHE['cards'] = mdv.find_cards([mdv.default_study()])
        CACHE['srs'] = mdv.load_srs()
        CACHE['A'] = None  # mistake patterns: worked out when Practice is first drawn
    return CACHE['D'], CACHE['cards'], CACHE['srs']


def analysis():
    """Mistake patterns and drills, cached with the desk data."""
    D = data()[0]
    if CACHE.get('A') is None:
        CACHE['A'] = mdv.mistake_analysis(D)
    return CACHE['A']


def today_minutes(D, tstr):
    per = {}
    for s in D['timer']['sessions']:
        if s.get('day') == tstr:
            per[s['subject']] = per.get(s['subject'], 0) + mdv.session_minutes(s)
    tabs = (D['export'] or {}).get('tables', {})
    for (day, subj), v in mdv.export_minutes(tabs).items():
        if day == tstr:
            per[subj] = per.get(subj, 0) + v
    return per


def running_block(D):
    """The running timer, or None when there is none or the timer file is damaged."""
    run = D['timer'].get('running')
    try:
        datetime.datetime.fromisoformat(run['start'])
        if run.get('until'):
            datetime.datetime.fromisoformat(run['until'])
        return run if run.get('kind') == 'break' or run['subject'] else None
    except (TypeError, KeyError, ValueError, AttributeError):
        return None


def live_minutes(run, at):
    """Minutes the running block adds to today: only its part since midnight, and never past
    the planned end of a pomodoro whose window was closed."""
    if not run or run.get('kind') == 'break':
        return 0
    start = max(datetime.datetime.fromisoformat(run['start']), datetime.datetime.combine(at.date(), datetime.time()))
    return max(0, (mdv.block_end(run, at) - start).total_seconds() / 60)


def stopwatch_rows(run, at):
    """The live stopwatch: hours, minutes and seconds since the timer started."""
    start = datetime.datetime.fromisoformat(run['start'])
    if run.get('kind') == 'break':
        end = run.get('until', '')
        left = ''
        try:
            secs = int((datetime.datetime.fromisoformat(end) - at).total_seconds())
            left = f'   {max(0, secs) // 60:02d}:{max(0, secs) % 60:02d} left' if end else ''
        except ValueError:
            pass
        return [[('  ON A BREAK  ', 'key'), (f'  since {start:%H:%M}', 'due'),
                 (f', until {end[11:16]}' if end else '', 'due'), (left, 'due')]]
    end = mdv.block_end(run, at)
    secs = max(0, int((end - start).total_seconds()))
    clock = f'{secs // 3600:02d}:{secs % 3600 // 60:02d}:{secs % 60:02d}'
    topic = f' - {run["topic"]}' if run.get('topic') else ''
    if end < at:  # the pomodoro window was closed before the block was logged
        return [[('  ENDED  ', 'key'), ('  ' + mdv.desk_name(run['subject']) + topic, 'due'),
                 (f'   pomodoro {start:%H:%M} to {end:%H:%M}, not logged yet · x logs it', 'due')]]
    how = 'POMODORO' if run.get('kind') == 'pomo' else 'RUNNING'
    return [[(f'  {how}  ', 'tabon'), ('  ' + mdv.desk_name(run['subject']) + topic, 'run'),
             ('   ' + clock, 'run'), (f'   since {start:%H:%M} · {secs // 60} min so far · x stops', 'dim')]]


def study_rows(D, at):
    t = at.date()
    tstr = t.isoformat()
    L = [head(f'{t:%A %d %B %Y}', 'the study desk in the terminal, same data as the website')]
    B = mdv.board(D, t)
    nx = B['next']
    if nx:
        n = nx['to_exam']
        L.append([(mdv.countdown_line(B), 'late' if n <= 14 else 'due' if n <= 30 else 'acc')])
    L.append('')
    run = running_block(D)
    if run:
        L += stopwatch_rows(run, at)
    else:
        L.append([('No timer running. ', 'dim'), ('Press 1 to 5 to start a subject.', 'dim')])
    per = today_minutes(D, tstr)
    live = dict(per)
    mins = live_minutes(run, at)
    if mins:
        live[run['subject']] = live.get(run['subject'], 0) + mins
    tot = sum(live.values())
    L.append([('Studied today: ', 'dim')] + (
        [(', '.join(f'{mdv.desk_name(k)} {mdv.hm(v)}' for k, v in sorted(live.items())), ''),
         (f'   total {mdv.hm(tot)}', 'ok')] if tot else [('nothing timed yet.', 'dim')]))
    L += ['', head('Subjects', '1-5 start · x stop'), '']
    for i, key in enumerate(mdv.SUBJECT_ORDER, 1):
        g = D['status'].get(key, [])
        done = sum(1 for x in g if x['done'])
        pct = 100 * done / len(g) if g else 0
        on = run and run.get('subject') == key and run.get('kind') != 'break'
        L.append([(f' {i} ', 'key'), (f'  {mdv.desk_name(key):<18}', 'run' if on else ''),
                  *bar(pct, 16, 'ok' if done == len(g) and g else 'acc'),
                  (f'  {done:>2} of {len(g):<2} groups', 'dim'),
                  (f'   today {mdv.hm(live.get(key, 0))}', 'ok' if live.get(key) else 'faint')])
    sess = [s for s in D['timer']['sessions'] if s.get('day') == tstr]
    if sess:
        L += ['', head('Sessions on this PC today'), '']
        for s in sess:
            topic = f' - {s["topic"]}' if s.get('topic') else ''
            L.append([('  ' + mdv.desk_name(s['subject']) + topic, ''),
                      (f'  {mdv.hm(mdv.session_minutes(s))}', 'ok')])
    day = next((d for d in (D['export'] or {}).get('tables', {}).get('days', {}).get('rows', [])
                if d.get('date') == tstr), None)
    if day:
        L += ['', [('Study day: ', 'dim'), (f'started {day.get("started_local", "?")}', ''),
                   ((f', ended {day.get("ended_local", "?")}' if day.get('ended_local')
                     else ' (still open)'), 'dim')]]
    return L


def plan_rows(D, at):
    t = at.date()
    tstr = t.isoformat()
    L = [head('Plan', 'today, tomorrow and what is coming up'), '']
    win = mdv.current_window(D['plan']['windows'], t)
    if win:
        L.append([('Main work: ', 'dim'), (win['main'], 'h')])
        if win['also']:
            L.append([('Also:      ', 'dim'), (win['also'], '')])
        L.append('')
    else:
        L += [[('No study window in 07_COMPLETION_PLAN.md covers today.', 'due')], '']
    tabs = (D['export'] or {}).get('tables', {})
    items = tabs.get('plan_items', {}).get('rows', [])
    for label, want in (('study-desk plan for today', tstr),
                        ('study-desk plan for tomorrow', (t + datetime.timedelta(days=1)).isoformat())):
        rows = [p for p in items if p.get('plan_date') == want]
        if rows:
            L += [head(label), '']
            for p in sorted(rows, key=lambda x: x.get('position') or 0):
                text = clean(p.get('text'))
                done = p.get('done')
                L.append([('  [x] ' if done else '  [ ] ', 'ok' if done else 'due'),
                          (f'{mdv.desk_name(p.get("subject"))}: ', 'dim' if done else 'acc'),
                          (text, 'dim' if done else '')])
            L.append('')
    L += [head('Next unticked group per subject', 't ticks one, with your words'), '']
    for key in mdv.SUBJECT_ORDER:
        g = D['status'].get(key, [])
        nxt = next((x for x in g if not x['done']), None)
        if nxt:
            n = g.index(nxt) + 1
            L.append([(f'  {mdv.desk_name(key):<18}', 'acc'), (f'group {n:<3}', 'dim'), (clean(nxt['text']), '')])
        elif g:
            L.append([(f'  {mdv.desk_name(key):<18}', 'acc'), ('all groups ticked', 'ok')])
    return L


STATE_STYLE = {'today': 'late', 'on track': 'ok', 'done': 'ok', 'later': 'dim', 'behind': 'due', 'late': 'late',
               'danger': 'late', 'over': 'faint', 'unknown': 'dim'}


def short_day(d):
    return f'{d:%a} {d.day:>2} {d:%b}' if d else '-'


def timeline_rows(B, t):
    """One row per subject, one cell per week from this week to the last exam:
    ━ chapter study, · revision, P a paper, ◆ the exam, ▼ marks this week."""
    if not B['last']:
        return []
    monday = t - datetime.timedelta(days=t.weekday())
    weeks = []
    d = monday
    while d <= B['last']:
        weeks.append(d)
        d += datetime.timedelta(days=7)
    weeks = weeks[:18]  # 18 weeks x 3 = 54 columns, fits 80 with the names
    top = [('  ' + ' ' * 18, '')]
    for i, w in enumerate(weeks):
        lab = '▼  ' if i == 0 else (f'{w:%b}' if w.day <= 7 else '   ')
        top.append((lab[:3], 'acc' if i == 0 else 'dim'))
    out = [top]
    for s in B['by_exam']:
        row = [(f'  {s["name"]:<18}', STATE_STYLE.get(s['state'], ''))]
        for w in weeks:
            end = w + datetime.timedelta(days=6)
            inside = (lambda x: x and w <= x <= end)
            if inside(s['exam']):
                cell = (' ◆ ', 'late' if s['to_exam'] <= 14 else 'h')
            elif any(inside(p['date']) for p in s['papers']):
                cell = (' P ', 'due')
            elif s['exam'] and w > s['exam']:
                cell = ('   ', '')
            elif s['start'] and s['finish'] and end >= s['start'] and w <= s['finish'] and s['left']:
                cell = ('━━━', 'acc')
            elif s['finish'] and w > s['finish'] or not s['left']:
                cell = (' · ', 'faint')
            else:
                cell = ('   ', '')
            row.append(cell)
        out.append(row)
    out.append([('  ━ chapters   · revision   P paper   ◆ exam   ▼ this week', 'faint')])
    return out


def mock_rows(D, most=None):
    """The recorded test and mock marks, newest first (Board shows a few, History all)."""
    mocks = mdv.recorded_mocks(D)
    L = ['', head('Recorded mocks', 'newest first; mdv --mock adds one'), '']
    if not mocks:
        return L + [[('  No test or mock marks recorded yet.', 'dim')]]
    for m in mocks[:most]:
        L.append([(f'  {m["date"]}  ', 'dim'), (f'{mdv.desk_name(m["subject"]):<18}', 'acc'),
                  (mdv.mock_mark(m), 'h'), (f'  {clean(m["title"])[:60]}', '')])
    if most and len(mocks) > most:
        L.append([(f'  {len(mocks) - most} older on the History tab', 'dim')])
    return L


def board_rows(D, at):
    t = at.date()
    B = mdv.board(D, t)
    L = [head('Board', 'board exam countdown, pace and papers'), '']
    if not B['by_exam']:
        return L + [[('No exam dates found: add an Exam column to 07_COMPLETION_PLAN.md.', 'due')]] + mock_rows(D, 5)
    for w in B['warnings']:
        L.append([(' ! ', 'key'), ('  ' + w, 'due')])
    if B['warnings']:
        L.append('')
    nx = B['next']
    if nx:
        n = nx['to_exam']
        L.append([('  NEXT  ', 'tabon'), (f'  {nx["name"]}  ', 'h'), (mdv.nice_day(nx['exam'], t), ''),
                  (f'   {mdv.exam_left_text(n)}', 'late' if n <= 14 else 'due' if n <= 30 else 'ok'),
                  (f' · {mdv.weeks_days(n)}' if n > 1 else '', 'dim')])
    else:
        L.append([('  All board exams are over.', 'ok')])
    nd = (lambda d: f'{d:%a} {d.day} {d:%b}')
    L.append([(f'  Exams {nd(B["first"])} to {nd(B["last"])}', 'dim')]
             + ([(f' · about {B["hours_left"]:g} h of chapters left at {B["budget"]:g} h a day', 'dim')]
                if B['hours_left'] else []))
    now_s = next((s for s in B['by_exam'] if s['state'] in ('on track', 'behind')), None)
    if now_s and now_s['need_h'] is not None:
        real = B['week_hours_per_day']
        L.append([('  Timed in the 7 days before today: ', 'dim'),
                  (f'{mdv.hm(B["week_minutes"])} ({real:.1f} h a day)', 'ok' if real >= now_s['need_h'] else 'due'),
                  (f' · {now_s["name"]} needs {now_s["need_h"]:.1f}', 'dim')])
    L += ['', head('Exams', 'date, days left, days since the exam before'), '']
    for s in B['by_exam']:
        d = s['to_exam']
        st = 'faint' if d < 0 else 'late' if d <= 14 else 'due' if d <= 30 else ''
        L.append([(f'  {s["name"]:<18}', 'faint' if d < 0 else 'h' if s is nx else ''),
                  (f'{short_day(s["exam"])}   ', 'dim'), (f'{mdv.exam_left_text(d):<14}', st),
                  ('' if s['gap'] is None else f'{s["gap"]:>2} days after the one before', 'faint' if d < 0 else 'dim'),
                  ('   ← next' if s is nx else '', 'acc')])
    L += ['', head('Chapters and pace', 'groups from 02_STATUS.md, dates from 07_COMPLETION_PLAN.md'), '']
    for s in B['by_exam']:
        finished = s['total'] and not s['left']
        pct = 100 * s['done'] / s['total'] if s['total'] else 0
        row = [(f'  {s["name"]:<18}', ''), *bar(pct, 10, 'ok' if finished else 'acc'),
               (f' {s["done"]:>2} of {s["total"]:<2}', 'dim')]
        if s['finish'] and s['left'] and s['state'] != 'over':
            row += [(f' by {short_day(s["finish"])} ', 'dim'),
                    (f'{days_text(s["to_finish"]):<9}', days_style(s['to_finish']))]
        row.append((f'  {s["state"].upper()}', STATE_STYLE.get(s['state'], '')))
        L.append(row)
        if s['state'] != 'over':
            more = [s['why']] + mdv.buffer_words(s)
            L.append([('      ' + ' · '.join(more), 'dim')])
    L += ['', head('Weeks to the last exam'), ''] + timeline_rows(B, t)
    papers = [p for p in D['plan']['papers'] if p['date'] and 0 <= (p['date'] - t).days <= 21]
    if papers:
        L += ['', head('Papers in the next 21 days', 'sit one only when the subject is all ticked'), '']
        for p in papers:
            d = (p['date'] - t).days
            L.append([(f'  {short_day(p["date"])}  ', days_style(d, 3)), (f'{days_text(d):<9}', days_style(d, 3)),
                      (f'{mdv.desk_name(p["subject"])}: ', 'acc'),
                      (clean(p['paper'].split(', then')[0])[:60], '')])
    return L + mock_rows(D, 5)


def history_rows(D, at):
    L = [head('History', 'the last seven study days, minutes per subject'), '']
    per_day = {}
    tabs = (D['export'] or {}).get('tables', {})
    for (day, subj), v in mdv.export_minutes(tabs).items():
        per_day.setdefault(day, {})[subj] = per_day.get(day, {}).get(subj, 0) + v
    for s in D['timer']['sessions']:
        per_day.setdefault(s.get('day', ''), {})[s['subject']] = \
            per_day.get(s.get('day', ''), {}).get(s['subject'], 0) + mdv.session_minutes(s)
    run = running_block(D)
    live = live_minutes(run, at)
    if live:  # the running timer counts, as on Study
        today = per_day.setdefault(at.date().isoformat(), {})
        today[run['subject']] = today.get(run['subject'], 0) + live
    days = sorted(d for d in per_day if d)[-7:]
    if not days:
        L.append([('No study days recorded yet.', 'dim')])
        return L + mock_rows(D)
    most = max(sum(per_day[d].values()) for d in days) or 1
    for day in days:
        mins = per_day[day]
        total = sum(mins.values())
        n = max(1 if total else 0, round(36 * total / most))
        parts = ', '.join(f'{mdv.desk_name(k)} {mdv.hm(v)}' for k, v in sorted(mins.items()))
        L.append([(f'  {day}  ', 'dim'), ('█' * n, 'ok' if total >= 180 else 'acc'),
                  ('░' * (36 - n), 'faint'), (f'  {mdv.hm(total)}', 'h')])
        L.append([('              ' + parts, 'dim')])
    week = sum(sum(per_day[d].values()) for d in days)
    L += ['', [(f'Total over these {len(days)} days: ', 'dim'), (f'{mdv.hm(week)}', 'ok'),
               (f' ({week / 60:.1f} hours)', 'dim')]]
    if live:
        L.append([(f'Today includes the running {mdv.desk_name(run["subject"])} timer ({mdv.hm(live)} so far).', 'dim')])
    return L + mock_rows(D)


def practice_rows(D, cards, srs, at):
    t = at.date()
    tstr = t.isoformat()
    L = [head('Practice', 'mistakes, flashcards and papers'), '']
    open_m = [m for m in D['mistakes'] if not m['fixed']]
    due_m = [m for m in open_m if m['redo'] <= tstr]
    L.append(head('Mistakes', 'f fixes one, m logs one'))
    L.append([(f'  {len(open_m)} open, ', ''), (f'{len(due_m)} due for redo today', 'due' if due_m else 'dim')])
    L.append('')
    for i, m in enumerate(open_m, 1):  # all of them: f takes any number
        st = 'late' if m['redo'] < tstr else 'due' if m['redo'] == tstr else 'dim'
        L.append([(f'  {i:>2}. ', 'dim'), (f'{mdv.desk_name(m["subject"])}', 'acc'),
                  (f' · {m["chapter"]}' if m['chapter'] else '', 'dim'), (f' [{m["type"]}] ', 'dim'),
                  (m['text'][:60], ''), (f'  redo {m["redo"]}', st)])
    A = analysis()
    L += ['', head('Patterns', 'from MISTAKES.md and study-desk; mdv --mistakes prints them'), '']
    if not A['entries']:
        L.append([('  No mistakes logged yet, so no patterns. Press m after every wrong question.', 'dim')])
    width = max(40, min(100, getattr(curses, 'COLS', 100) - 8))
    for p in A['patterns']:
        for k, part in enumerate(textwrap.wrap(p, width)):
            L.append([('  - ' if k == 0 else '    ', 'dim'), (part, '')])
    L += ['', head('Drills', 's starts the timer for one, o opens its notes'), '']
    if A['entries'] and not A['drills']:
        L.append([('  None: every logged mistake is fixed.', 'ok')])
    for i, d in enumerate(A['drills'], 1):
        where = ' · '.join(x for x in (mdv.desk_name(d['subject']) if d['subject'] else '', d['chapter']) if x)
        L.append([(f'  {i:>2}. ', 'dim'), (where or 'Habit', 'acc'), (f'  ({d["why"]})',
                  'due' if 'due' in d['why'] else 'dim')])
        for part in textwrap.wrap(d['do'], width - 4):
            L.append([('      ', ''), (part, '')])
    L += ['', head('Flashcards', 'c starts the quiz'), '']
    due = sum(1 for c in cards if c['id'] in srs and srs[c['id']]['due'] <= tstr)
    new = sum(1 for c in cards if c['id'] not in srs)
    weak = sum(1 for c in cards if c['id'] in srs and srs[c['id']]['box'] <= 2)
    L.append([(f'  {len(cards)} cards: ', ''), (f'{due} due', 'due' if due else 'dim'), (', ', 'dim'),
              (f'{new} never asked', 'acc'), (', ', 'dim'), (f'{weak} weak', 'late' if weak else 'dim'),
              ('. Press c for the quiz.', 'dim')])
    return L


def library_rows(D, stack, at_idx):
    while stack and not os.path.isdir(stack[-1]):  # a folder moved or deleted meanwhile
        stack.pop()
    cur = stack[-1] if stack else mdv.default_study()
    L = [head('Library', cur.replace(str(os.path.expanduser('~')), '~', 1)), '']
    dirs, files = [], []
    try:
        names = sorted(os.listdir(cur))
    except OSError as e:
        return L + [[(f'Cannot open this folder: {e.strerror or e}', 'late')]], [], []
    for name in names:
        full = os.path.join(cur, name)
        if name.startswith('.') or name.startswith('_'):
            continue
        if os.path.isdir(full):
            dirs.append(name)
        elif name.endswith('.md'):
            files.append(name)
    entries = dirs + files
    for i, name in enumerate(entries):
        is_dir = i < len(dirs)
        if i == at_idx:
            L.append([(f' > {"[dir] " if is_dir else "[note]"} {name}{"/" if is_dir else ""} ', 'sel')])
        else:
            L.append([('   ', ''), ('[dir] ' if is_dir else '[note]', 'faint'),
                      (f' {name}{"/" if is_dir else ""}', 'acc' if is_dir else '')])
    if not entries:
        L.append([('   No folders or notes here.', 'dim')])
    if stack:
        L += ['', [('u goes up.', 'dim')]]
    return L, dirs, files


# ---------------------------------------------------------------- actions

def captured(fn, *a, **k):
    """Run an mdv function that prints, and return (output, result). Nothing it prints may
    reach the terminal: a stray line scrolls the whole curses screen up by one row."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        result = fn(*a, **k)
    return buf.getvalue().strip(), result


def one_line(text):
    """A message for the one-line footer: newlines and runs of spaces become single spaces."""
    return ' '.join(str(text or '').split())


def act(state, fn, *a, pick=None, **k):
    """Run an mdv action for a key: its output (or its refusal) goes in the footer, never on
    the terminal. pick(output) chooses the words to show; the default is all of it."""
    try:
        out, result = captured(fn, *a, **k)
    except SystemExit as e:
        # the first line says what is wrong; a list of groups after it cannot fit one line
        state['msg'] = one_line(str(e.code or '').split('\n')[0].rstrip(':').removesuffix('. Groups')) or 'refused.'
        return None
    except OSError as e:
        state['msg'] = one_line(f'mdv: {e}')
        return None
    except (ValueError, KeyError, TypeError, AttributeError) as e:  # a damaged data file
        state['msg'] = one_line(f'mdv: a data file is damaged ({type(e).__name__}: {e}). Nothing changed.')
        return None
    state['msg'] = one_line(pick(out) if pick else out) or 'done.'
    return result


class Cancel(Exception):
    """Esc in a question: the action stops and nothing changes."""


def move_cursor(stdscr, y, x):
    try:
        stdscr.move(max(0, y), max(0, x))
    except curses.error:
        pass  # the window is too small to show it


def ask(stdscr, label):
    """A one-line question at the bottom. Enter answers, Esc cancels (raises Cancel).
    The live redraw pauses meanwhile."""
    h, w = stdscr.getmaxyx()
    label = label.rstrip() + ' '
    full = label
    text = ''
    stdscr.timeout(-1)
    curses.curs_set(1)
    try:
        while True:
            label = full if len(full) <= w - 21 else full[:max(0, w - 23)] + '… '  # keep room to type
            room = max(1, w - 1 - len(label))
            shown = tail_cells(text, room)
            put(stdscr, h - 2, 0, [(label, 'msg'), (shown, 'sel')], w - 1, fill='sel')
            put(stdscr, h - 1, 0, [(' Enter', 'fkey'), (' answers   ', 'foot'), ('Esc', 'fkey'),
                                   (' cancels', 'foot')], w, fill='bar')
            move_cursor(stdscr, h - 2, min(w - 2, cells(label) + cells(shown)))
            stdscr.refresh()
            try:
                k = stdscr.get_wch()
            except curses.error:
                continue
            if k in ('\x1b', 27):
                raise Cancel()
            if k in ('\n', '\r', 10, 13, curses.KEY_ENTER):
                return text.strip()
            if k in ('\x7f', '\b', 127, 8, curses.KEY_BACKSPACE):
                text = text[:-1]
            elif k in ('\x15', 21):  # Ctrl-U clears
                text = ''
            elif k == curses.KEY_RESIZE:
                h, w = stdscr.getmaxyx()
            elif isinstance(k, str) and k.isprintable() and len(text) < 300:
                text += k
    finally:
        curses.curs_set(0)
        stdscr.timeout(TICK_MS)


def mdv_bin():
    return os.path.realpath(os.path.join(HERE, 'mdv'))


# ---------------------------------------------------------------- the AI panel

TICK_MS = 200  # the loop wakes this often, so the stopwatch and the AI panel stay live


def screen_text(tab, body):
    """The current tab as plain text, for the agent."""
    return '\n'.join([f'Tab: {tab}', ''] + [plain(r) for r in body])


SLOW = 20  # seconds without a word before the panel says why


class Agent:
    """pi on the local qwen4 with the study brief, run as a child process per question.

    The answer streams in as JSON lines (`pi -p --mode json`), read by a thread, so the
    TUI keeps drawing while the model works. A private session id keeps the follow-ups
    in one conversation without touching Sparsh's own `mdv --agent` sessions."""

    SESSION_DIR = os.path.expanduser('~/.local/share/mdv-studio/tui-sessions')

    def __init__(self):
        self.log = []          # [kind, text]; kind is you, ai, tool, err, info
        self.proc = None
        self.q = queue.Queue()
        self.session = str(uuid.uuid4())
        self.backup = None
        self.backed_up = False
        self.err = []
        self.started = 0.0
        self.asked = ''        # the question that is being answered
        self.kept = ''         # a question that got no answer, for the input line
        self.doing = ''        # starting, waiting (no word from Qwen yet), thinking, answering, working, retrying
        self.since = 0.0       # when it began to wait
        self.trouble = ''      # why the last try failed, in pi's words
        self.again = 0.0       # when pi tries again

    def busy(self):
        """True until the last words of the answer are in the transcript, not only until pi exits."""
        return self.proc is not None

    def new_chat(self):
        self.stop()
        self.log = [['info', 'New conversation.']]
        self.session = str(uuid.uuid4())

    def argv(self, question, tab, body):
        pi = mdv.find_pi()
        if not pi:
            raise RuntimeError('pi not found. Install it, or set MDV_PI to its path.')
        brief = mdv.agent_brief_path()
        if not os.path.exists(brief):
            raise RuntimeError(f'the agent brief is missing: {brief}')
        if not self.backed_up:  # one copy of 00_Plan per TUI run, like one `mdv --agent` run
            self.backed_up = True
            self.backup = mdv.backup_plan()
        screen = ('## On screen now\n\nSparsh is asking from `mdv --tui`, the study desk in the '
                  f'terminal. He is looking at the {tab} tab. It shows exactly this:\n\n```\n'
                  + screen_text(tab, body) + '\n```\n\nWhen he says "this", "here" or "on screen", '
                  'he means the text above. Keep answers short: they show in a narrow side panel.')
        return [pi, '--model', 'qwen4', '--append-system-prompt', brief,
                '--append-system-prompt', mdv.agent_context(self.backup),
                '--append-system-prompt', screen,
                *mdv.ONE_QUESTION, '--mode', 'json', '--session-dir', self.SESSION_DIR,
                '--session-id', self.session, '--', question]

    def ask(self, question, tab, body):
        if self.busy():
            return 'Still answering, so your question waits in the input line. K stops the answer.'
        self.asked, self.kept = question, ''
        self.doing, self.trouble = 'starting', ''
        try:
            argv = self.argv(question, tab, body)
        except (RuntimeError, OSError, SystemExit) as e:
            self.log.append(['err', str(e)])
            self.kept = question
            return None
        except (ValueError, KeyError, TypeError, AttributeError) as e:  # a damaged data file, as in act()
            self.log.append(['err', f'a data file is damaged ({type(e).__name__}: {e}).'])
            self.kept = question
            return None
        env = mdv.agent_env(one_question=True)
        cwd = mdv.default_study()
        os.makedirs(cwd, exist_ok=True)
        os.makedirs(self.SESSION_DIR, exist_ok=True)
        self.log.append(['you', question])
        self.log.append(['ai', ''])
        self.err = err = []
        try:
            self.proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         start_new_session=True)
        except OSError as e:
            self.drop_empty()
            self.log.append(['err', f'could not start pi: {e}'])
            self.kept = question
            return None
        self.started = time.time()
        errors = threading.Thread(target=self._read_err, args=(self.proc, err), daemon=True)
        errors.start()
        threading.Thread(target=self._read, args=(self.proc, errors), daemon=True).start()
        return None

    def _read(self, proc, errors):
        # each event carries its process, so drain() can drop what a stopped run still says
        for raw in proc.stdout:
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            t = e.get('type')
            m = e.get('message') or {}
            if t == 'message_update':
                a = e.get('assistantMessageEvent') or {}
                if a.get('type') == 'text_delta':
                    self.q.put((proc, 'text', a.get('delta', '')))
            elif t == 'message_start' and m.get('role') == 'assistant' and not m.get('errorMessage'):
                self.q.put((proc, 'word', ''))
            elif t == 'message_end' and m.get('role') == 'assistant':
                # pi leaves with code 0 also when Qwen was away; only this says that there is no answer
                bad = m.get('stopReason') in ('error', 'aborted')
                self.q.put((proc, 'end', (m.get('errorMessage') or m['stopReason']) if bad else ''))
            elif t == 'auto_retry_start':
                self.q.put((proc, 'retry', e.get('delayMs') or 0))
            elif t == 'tool_execution_start':
                args = e.get('args') or {}
                what = args.get('command') or args.get('path') or args.get('file_path') or ''
                self.q.put((proc, 'tool', f'{e.get("toolName", "tool")}: {" ".join(str(what).split())[:120]}'))
            elif t == 'turn_start':
                self.q.put((proc, 'turn', ''))
        proc.wait()
        errors.join(1)  # so the error text is there before the transcript shows it
        self.q.put((proc, 'done', proc.returncode))

    def _read_err(self, proc, err):
        for raw in proc.stderr:
            line = raw.decode('utf-8', 'replace').rstrip()
            if line and 'creating a new session' not in line and mdv.HARMLESS not in line:
                err.append(line)
                del err[:-20]

    def drain(self):
        """Move streamed events into the transcript. True when something changed."""
        changed = False
        while True:
            try:
                proc, kind, val = self.q.get_nowait()
            except queue.Empty:
                return changed
            if proc is not self.proc:
                continue  # a stopped run: its late words belong to no conversation
            changed = True
            if kind == 'turn':
                self.doing, self.since = 'waiting', time.time()
            elif kind == 'word':
                self.doing = 'thinking'
            elif kind == 'text':
                self.doing = 'answering'
                if not self.log or self.log[-1][0] != 'ai':
                    self.log.append(['ai', ''])
                self.log[-1][1] += val
            elif kind == 'tool':
                self.doing = 'working'
                self.drop_empty()
                self.log.append(['tool', val])
            elif kind == 'end':
                self.trouble = val
            elif kind == 'retry':
                self.doing, self.again = 'retrying', time.time() + val / 1000
                if self.log and self.log[-1][0] == 'ai':
                    self.log[-1][1] = ''  # half an answer; pi asks for all of it again
            elif kind == 'done':
                self.done(val)

    def drop_empty(self):
        if self.log and self.log[-1] == ['ai', '']:
            self.log.pop()

    def done(self, code):
        """pi has ended. Without an answer the reason goes into the transcript and the question is kept."""
        self.proc = None
        words = bool(self.log) and self.log[-1][0] == 'ai' and bool(self.log[-1][1].strip())
        self.drop_empty()
        if self.trouble:
            why = mdv.failed_words(self.trouble)
        elif code in (-signal.SIGTERM, 128 + signal.SIGTERM, -signal.SIGKILL, 128 + signal.SIGKILL):
            why = 'Another program stopped pi before the answer was done.'  # K does not come here
        elif code:
            # pi's own "Error: ..." line says what went wrong; the lines after it are doc paths
            said = [x for x in self.err if x.lstrip().lower().startswith('error')] or self.err[-2:]
            why = f'pi stopped (code {code}). ' + ' / '.join(said[:2])
        elif not words:
            why = 'Qwen ended without an answer.'
        else:
            return
        asked = max(i for i, (kind, _) in enumerate(self.log) if kind == 'you')
        if any(kind == 'tool' for kind, _ in self.log[asked:]):  # asked twice, it could log the same minutes twice
            why += ' What it ran above is done, so ask it to go on, not the same question again.'
        else:
            self.kept = self.asked
        self.log.append(['err', why])

    def stop(self):
        if self.busy():
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except OSError:
                pass
            self.proc = None
            if self.log and self.log[-1] == ['ai', '']:  # stopped before the first word
                self.log.pop()
                self.kept = self.asked
            self.log.append(['info', 'Stopped.'])

    def note(self):
        """The line under the transcript while there is nothing to read yet: what the wait is for."""
        if not self.busy():
            return ''
        if self.doing == 'starting':
            return 'pi is still starting: this PC is very busy.' if time.time() - self.started >= SLOW else ''
        waited = int(time.time() - self.since)
        if self.doing == 'retrying' or (self.doing == 'waiting' and self.trouble and waited < 5):
            left = max(0, int(self.again - time.time() + 0.9))
            return f'{mdv.failed_words(self.trouble)} Trying again ' + (f'in {left} s.' if left else 'now.')
        if self.doing == 'waiting' and waited >= SLOW:
            return mdv.waiting_words(waited) + ' Your question keeps its place in the line. K stops it.'
        return ''


AGENT = Agent()


def offer_again(state):
    """A question that got no answer goes back into the input line, so it is never typed twice."""
    if AGENT.kept and not state['input'] and not state['typing']:
        state['input'], AGENT.kept = AGENT.kept, ''


PANEL_FOOT_TYPING = 'Enter send · Esc stop typing · Ctrl-U clear · up/down scroll the tab'
PANEL_FOOT = ('i ask · a close · K stop answer · N new chat · A full agent · [/] scroll panel'
              ' · h/l tabs · ? help · q quit')


def panel_lines(width):
    """The transcript wrapped to the panel, as (text, kind) rows."""
    out = []
    for kind, text in AGENT.log:
        label = {'you': 'You: ', 'ai': '', 'tool': '  ran ', 'err': 'Error: ', 'info': ''}[kind]
        if kind == 'ai':
            text = text.strip('\n')
            if not text:
                continue
        paras = (label + text).split('\n') if text or label else ['']
        for p in paras:
            indent = '  ' if kind == 'tool' and width > 2 else ''
            for n in range(max(1, width), 0, -1):  # narrower when emoji make a line too wide
                wrapped = textwrap.wrap(p, n, subsequent_indent=indent if n > 2 else '') or ['']
                if all(cells(x) <= width for x in wrapped):
                    break
            out += [(x, kind) for x in wrapped]
        out.append(('', 'gap'))
    return out


# ---------------------------------------------------------------- the loop

STATE = {'tab': 0, 'top': 0, 'msg': '', 'stack': [], 'lib': ([], []), 'lib_at': 0,
         'panel': False, 'typing': False, 'input': '', 'pscroll': 0}


def read_key(stdscr):
    """One key: an int for special keys and control codes, a str for typed text. None on a tick."""
    try:
        k = stdscr.get_wch()
    except curses.error:
        return None
    if isinstance(k, str) and len(k) == 1 and ord(k) < 32:
        return ord(k)
    if isinstance(k, str) and k == '\x7f':
        return 127
    return k


def loop(stdscr):
    curses.curs_set(0)
    stdscr.keypad(True)
    stdscr.timeout(TICK_MS)
    init_colours()
    stdscr.bkgd(' ', ATTR.get('', 0))
    state = STATE

    def rows():
        """The current tab. A damaged data file shows as a line here, it must not close the TUI."""
        try:
            return tab_rows()
        except Exception as e:
            if TABS[state['tab']] == 'Library':
                state['lib'] = ([], [])
            return [head(TABS[state['tab']]), '',
                    [('This tab cannot be shown: a data file is damaged.', 'late')],
                    [(one_line(f'{type(e).__name__}: {e}'), 'dim')], '',
                    [('Files: ' + mdv.desk_dir().replace(os.path.expanduser('~'), '~', 1) + ' and '
                      + mdv.plan_dir().replace(os.path.expanduser('~'), '~', 1), 'dim')]]

    def tab_rows():
        D, cards, srs = data()
        at = mdv.now()
        tab = TABS[state['tab']]
        if tab == 'Study':
            return study_rows(D, at)
        if tab == 'Plan':
            return plan_rows(D, at)
        if tab == 'Board':
            return board_rows(D, at)
        if tab == 'History':
            return history_rows(D, at)
        if tab == 'Practice':
            return practice_rows(D, cards, srs, at)
        rows_, dirs, files = library_rows(D, state['stack'], state['lib_at'])
        if state['lib_at'] >= len(dirs) + len(files) > 0:  # a note went away: keep a real selection
            state['lib_at'] = len(dirs) + len(files) - 1
            rows_, dirs, files = library_rows(D, state['stack'], state['lib_at'])
        state['lib'] = (dirs, files)
        return rows_

    def draw_panel(x, w, h):
        """The AI panel on the right: its own darker background, the transcript, the input line."""
        for y in range(1, h - 1):
            put(stdscr, y, x, [('│', 'rule')], w, fill='panel')
        x += 2
        w = max(1, w - 3)
        busy = AGENT.busy()
        dots = '.' * (int(time.time() * 2) % 4)
        status = (f'{AGENT.doing} {int(time.time() - AGENT.started)}s{dots}' if busy else 'ready')
        put(stdscr, 1, x, [(' AI ', 'ptitle'), ('  qwen4 study agent  ', 'you'),
                           (status, 'you' if busy else 'pdim')], w)
        put(stdscr, 2, x, [('sees: ' + TABS[state['tab']] + ' tab, study folder', 'pdim')], w)
        top, bottom = 4, h - 4
        lines = panel_lines(w)
        if not AGENT.log:
            lines = [(t, 'info') for t in textwrap.wrap(
                'Ask about what is on the screen: what to study next, a doubt in a chapter, or '
                'to time or log a session. The agent sees this tab and the study folder.', w)]
        note = AGENT.note()
        if not busy and state['input'] and not state['typing']:
            note = 'Your question is kept: Enter opens it, Enter again sends it.'
        lines += [(t, 'info') for t in textwrap.wrap(note, w)]
        room = max(1, bottom - top + 1)
        state['pscroll'] = max(0, min(state['pscroll'], max(0, len(lines) - room)))
        end = len(lines) - state['pscroll']
        style = {'you': 'you', 'tool': 'pdim', 'info': 'pdim', 'err': 'perr'}
        for i, (text, kind) in enumerate(lines[max(0, end - room):end]):
            put(stdscr, top + i, x, [(text, style.get(kind, 'panel'))], w)
        if state['pscroll']:
            put(stdscr, bottom + 1, x, [(f'-- {state["pscroll"]} lines below, ] scrolls down --', 'pdim')], w)
        if state['typing']:
            shown = tail_cells('> ' + state['input'], w - 1)
            put(stdscr, h - 2, x, [(shown, 'sel')], w, fill='sel')
            return (h - 2, x + cells(shown))
        hint = f'{AGENT.doing}... (K stops)' if busy else 'i or Enter to ask a question'
        if state['input']:
            hint = 'kept: ' + state['input']
        put(stdscr, h - 2, x, [(hint, 'pdim')], w)
        return None

    def tab_bar(w):
        # narrow screens drop the title, then shorten the names, so the tab you are on shows
        for brand, cut in ((True, None), (False, None), (False, 4), (False, 2)):
            pieces = [(' mdv study desk ', 'brand'), (' ', 'bar')] if brand else []
            for i, t in enumerate(TABS):
                pieces.append((f' {t[:cut]} ', 'tabon' if i == state['tab'] else 'taboff'))
                pieces.append(('' if cut == 2 else ' ', 'bar'))
            if sum(len(t) for t, _ in pieces) <= w:
                break
        try:
            run = running_block(data()[0])
        except Exception:  # rows() shows what is wrong
            run = None
        at = mdv.now()
        right, rstyle = f'{at:%H:%M:%S} ', 'foot'
        if run and run.get('kind') != 'break':
            secs = max(0, int((mdv.block_end(run, at) - datetime.datetime.fromisoformat(run['start'])).total_seconds()))
            right = (f'{mdv.desk_name(run["subject"])} {secs // 3600:d}:{secs % 3600 // 60:02d}:'
                     f'{secs % 60:02d}   ' + right)
            rstyle = 'brand'
        used = sum(len(t) for t, _ in pieces)
        if used + len(right) < w:
            pieces.append((' ' * (w - used - len(right)), 'bar'))
            pieces.append((right, rstyle))
        put(stdscr, 0, 0, pieces, w, fill='bar')

    def foot_bar(text, h, w, is_msg=False):
        if is_msg:
            put(stdscr, h - 1, 0, [(' ' + text, 'msg')], w, fill='bar')
            return
        parts = text.split(' · ')
        gap = 3
        # on a narrow screen: tighter gaps, then drop the movement hints, never ? help or q quit
        for drop in (None, 'g/G', 'j/k', 'h/l', 'A', '[/]', 'N'):
            if drop:
                parts = [p for p in parts if not p.startswith(drop + ' ')]
            for gap in (3, 2):
                if 1 + sum(len(p) + gap for p in parts) <= w:
                    break
            else:
                continue
            break
        pieces = [(' ', 'foot')]
        for part in parts:
            key, _, rest = part.partition(' ')
            pieces += [(key, 'fkey'), (' ' + rest + ' ' * gap, 'foot')]
        put(stdscr, h - 1, 0, pieces, w, fill='bar')

    def draw():
        stdscr.erase()
        h, w = stdscr.getmaxyx()
        tab_bar(w)
        body = rows()
        pw = min(max(40, int(w * 0.45)), w - 30) if state['panel'] and w >= 70 else (
            w if state['panel'] else 0)
        bw = w - pw if pw < w else 0
        body_h = max(1, h - 4)
        if TABS[state['tab']] == 'Library':  # keep the selected line on screen (2 header rows)
            sel = state['lib_at'] + 2
            if sel < state['top'] or state['lib_at'] == 0:
                state['top'] = 0 if state['lib_at'] == 0 else sel
            elif sel >= state['top'] + body_h:
                state['top'] = sel - body_h + 1
        state['top'] = max(0, min(state['top'], max(0, len(body) - body_h)))
        if bw > 1:
            for i, r in enumerate(body[state['top']:state['top'] + body_h]):
                put(stdscr, 2 + i, 1, r, bw - 2)
            if len(body) > body_h:
                more = f' {state["top"] + 1}-{min(len(body), state["top"] + body_h)} of {len(body)} lines '
                put(stdscr, h - 2, max(0, bw - len(more) - 1), [(more, 'faint')], len(more))
        cursor = draw_panel(bw, pw, h) if state['panel'] else None
        if state['msg']:
            foot_bar(state['msg'], h, w, True)
        elif state['panel']:
            foot_bar(PANEL_FOOT_TYPING if state['typing'] else PANEL_FOOT, h, w)
        else:
            foot_bar(FOOT[TABS[state['tab']]], h, w)
        if cursor:
            curses.curs_set(1)
            move_cursor(stdscr, *cursor)
        else:
            curses.curs_set(0)
        stdscr.refresh()
        return body

    def help_page():
        """All keys. Two columns on a wide screen; j/k (arrows, Space) scroll when it is taller
        than the screen; any other key closes."""
        blocks = []
        for title, items in HELP:
            block = [[(title, 'h')]]
            for it in items:
                key, sep, rest = it.partition('   ')
                block.append([('  ' + key, 'acc'), (sep + rest, '')])
            blocks.append(block + [''])
        top = 0
        stdscr.timeout(-1)
        try:
            while True:
                h, w = stdscr.getmaxyx()
                cols = 2 if w >= 90 else 1
                cw = w // cols
                left, right = [], []
                half = sum(len(b) for b in blocks) / cols
                for block in blocks:  # a section stays whole in one column
                    (left if cols == 1 or len(left) + len(block) / 2 <= half else right).extend(block)
                lines = [(i, left[i] if i < len(left) else '', right[i] if i < len(right) else '')
                         for i in range(max(len(left), len(right)))]
                room = max(1, h - 3)
                top = max(0, min(top, len(lines) - room))
                stdscr.erase()
                more = len(lines) > room
                put(stdscr, 0, 0, [(' Keys ', 'brand'), ('  j/k scroll · any other key closes' if more
                                                         else '  any key closes', 'foot')], w, fill='bar')
                for y, (_, l, r) in enumerate(lines[top:top + room]):
                    put(stdscr, 2 + y, 1, l, cw - 2)
                    if cols == 2:
                        put(stdscr, 2 + y, cw + 1, r, cw - 2)
                if more:
                    note = f' {top + 1}-{min(len(lines), top + room)} of {len(lines)} lines '
                    put(stdscr, h - 1, max(0, w - len(note) - 1), [(note, 'faint')], len(note))
                stdscr.refresh()
                k = stdscr.getch()
                if k == curses.KEY_RESIZE:
                    continue
                if more and k in (ord('j'), curses.KEY_DOWN):
                    top += 1
                elif more and k in (ord('k'), curses.KEY_UP):
                    top -= 1
                elif more and k in (ord(' '), curses.KEY_NPAGE, 4):
                    top += room - 1
                elif more and k in (curses.KEY_PPAGE, 21):
                    top -= room - 1
                else:
                    return
        finally:
            stdscr.timeout(TICK_MS)

    body = draw()
    last_sec = int(time.time())
    while True:
        k = read_key(stdscr)
        if k is None:  # a tick: redraw when the answer grew or a second passed
            sec = int(time.time())
            news = AGENT.drain()
            offer_again(state)
            if news or sec != last_sec or AGENT.busy():
                last_sec = sec
                body = draw()
            continue
        AGENT.drain()
        offer_again(state)
        n = len(body)
        if k == curses.KEY_RESIZE:
            body = draw(); continue
        state['msg'] = ''

        # typing a question into the AI panel: every key is text except these
        if state['panel'] and state['typing']:
            if k == 27:
                state['typing'] = False
            elif k in (10, 13, curses.KEY_ENTER):
                q = state['input'].strip()
                state['typing'] = False
                if q:
                    state['pscroll'] = 0
                    state['msg'] = AGENT.ask(q, TABS[state['tab']], body) or ''
                if not state['msg']:  # when it is refused, the words stay in the line
                    state['input'] = ''
            elif k in (127, 8, curses.KEY_BACKSPACE):
                state['input'] = state['input'][:-1]
            elif k == 21:  # Ctrl-U clears the line
                state['input'] = ''
            elif k == curses.KEY_UP:
                state['top'] = max(0, state['top'] - 1)
            elif k == curses.KEY_DOWN:
                state['top'] = min(n - 1, state['top'] + 1)
            elif isinstance(k, str):
                state['input'] += k
            body = draw(); continue

        if isinstance(k, str):
            k = ord(k)
        if k == ord('q'):
            return None
        if k == ord('?'):
            help_page(); body = draw(); continue
        if k == ord('a'):
            state['panel'] = not state['panel']
            state['typing'] = False  # so a second a closes it; i or Enter starts typing
            body = draw(); continue
        if k == ord('A'):
            return ('agent', TABS[state['tab']], body)
        if state['panel']:
            if k in (ord('i'), 10, 13, curses.KEY_ENTER):
                state['typing'] = True; body = draw(); continue
            if k == ord('K'):
                AGENT.stop(); offer_again(state); body = draw(); continue
            if k == ord('N'):
                AGENT.new_chat(); offer_again(state); body = draw(); continue
            if k == ord('['):
                state['pscroll'] += 5; body = draw(); continue
            if k == ord(']'):
                state['pscroll'] = max(0, state['pscroll'] - 5); body = draw(); continue
            if k == 27:
                state['panel'] = False; body = draw(); continue
        lib = TABS[state['tab']] == 'Library'
        last = max(0, len(state['lib'][0]) + len(state['lib'][1]) - 1)
        page = max(1, stdscr.getmaxyx()[0] - 5)
        if k in (curses.KEY_RIGHT, 9, ord('l')):
            state['tab'] = (state['tab'] + 1) % len(TABS); state['top'] = 0
        elif k in (curses.KEY_LEFT, curses.KEY_BTAB, ord('h'), 127, curses.KEY_BACKSPACE):
            state['tab'] = (state['tab'] - 1) % len(TABS); state['top'] = 0
        elif k in (curses.KEY_DOWN, ord('j')):
            if lib:
                state['lib_at'] = min(last, state['lib_at'] + 1)
            else:
                state['top'] = min(n - 1, state['top'] + 1)
        elif k in (curses.KEY_UP, ord('k')):
            if lib:
                state['lib_at'] = max(0, state['lib_at'] - 1)
            else:
                state['top'] = max(0, state['top'] - 1)
        elif k in (curses.KEY_NPAGE, 4, ord(' ')):  # PgDn, Ctrl-D, Space
            if lib:
                state['lib_at'] = min(last, state['lib_at'] + page)
            else:
                state['top'] = min(n - 1, state['top'] + page)
        elif k in (curses.KEY_PPAGE, 21):  # PgUp, Ctrl-U
            if lib:
                state['lib_at'] = max(0, state['lib_at'] - page)
            else:
                state['top'] = max(0, state['top'] - page)
        elif k in (ord('g'), curses.KEY_HOME):
            state['top'] = 0
            if lib:
                state['lib_at'] = 0
        elif k in (ord('G'), curses.KEY_END):
            state['top'] = n  # draw() pulls it back to the last full page
            if lib:
                state['lib_at'] = last
        else:
            action = tab_key(stdscr, state, k)
            if action:
                return action
        body = draw()


def tab_key(stdscr, state, k):
    """The keys that belong to one tab. Returns an action that needs the TUI closed, or None.
    Esc in any question cancels the action and changes nothing."""
    try:
        return _tab_key(stdscr, state, k)
    except Cancel:
        state['msg'] = 'Cancelled. Nothing changed.'
        return None


def stopped_msg(out):
    """The over-4-hours warning goes first, so a narrow footer cannot cut it off."""
    return '\n'.join(sorted(out.splitlines(), key=lambda x: not x.startswith('Warning:')))


def started_msg(out, how='x stops it.'):
    """timer_start's words, with the TUI key instead of the command line."""
    return stopped_msg(out.replace('Stop it with: mdv --stop', how))


def fixed_msg(n, m, out):
    """fix_mistake's words for the footer: the date of the second check before the long text."""
    again = re.search(r'Check again on (\S+)', out)
    how = f', check again on {again.group(1)}' if again else ' for good'
    return f'Fixed mistake {n}{how}: {mdv.desk_name(m["subject"])}, {m["text"].removeprefix(mdv.RECHECK)[:60]}'


def ticked_msg(out):
    """tick_chapter prints the file and line, then before and after; show the after."""
    lines = out.splitlines()
    after = next((x.split('after:', 1)[1] for x in lines if x.strip().startswith('after:')), None)
    if after is None:
        return out  # 'Already ticked: ...' and the like
    return 'Ticked: ' + clean(after.strip().lstrip('-').strip().replace('[x]', '', 1))


def _tab_key(stdscr, state, k):
    tab = TABS[state['tab']]
    if tab == 'Study':
        if k in range(ord('1'), ord('5') + 1):
            key = mdv.SUBJECT_ORDER[k - ord('1')]
            run = running_block(data()[0]) or {}
            note = ''
            if run.get('subject') == key and run.get('kind') != 'break':
                note = f' (restarts the running {mdv.desk_name(key)} timer)'
            elif run.get('subject') and run.get('kind') != 'break':
                note = f' (stops {mdv.desk_name(run["subject"])} first)'
            topic = ask(stdscr, f'{mdv.desk_name(key)}{note}: topic, Enter for none, Esc cancels:')
            act(state, mdv.timer_start, key, topic, pick=started_msg)
        elif k == ord('x'):
            act(state, mdv.timer_stop, pick=stopped_msg)
        elif k == ord('p'):
            run = running_block(data()[0]) or {}
            here = run.get('subject') if run.get('subject') in mdv.SUBJECT_ORDER else mdv.SUBJECT_ORDER[0]
            said = ask(stdscr, f'pomodoro subject, 1-5 or a name (Enter for {mdv.desk_name(here)}):')
            try:
                if said.isdecimal() and 1 <= int(said) <= len(mdv.SUBJECT_ORDER):
                    return ('pomo', mdv.SUBJECT_ORDER[int(said) - 1])
                return ('pomo', mdv.subject_key(said) if said else here)
            except SystemExit as e:
                state['msg'] = one_line(e.code)
        elif k == ord('L'):
            try:
                key = mdv.subject_key(ask(stdscr, 'log time for which subject (accounts, maths, english, eco, bst):'))
                mins = mdv.minutes_arg(ask(stdscr, f'minutes of {mdv.desk_name(key)}:'), 'minutes')
            except SystemExit as e:
                state['msg'] = one_line(e.code)
                return None
            act(state, mdv.timer_log, key, mins, pick=lambda o: o.splitlines()[-1] if o else '')
    elif tab == 'Plan':
        if k == ord('t'):
            try:
                key = mdv.subject_key(ask(stdscr, 'tick which subject (accounts, maths, english, eco, bst):'))
            except SystemExit as e:
                state['msg'] = one_line(e.code)
                return None
            num = ask(stdscr, f'{mdv.desk_name(key)} group number (or words from its name):')
            if not num:
                state['msg'] = 'No group given. Nothing was ticked.'
                return None
            said = ask(stdscr, 'what did you say? (your own words):')
            if not said:
                state['msg'] = 'A tick needs your own words about what you finished. Nothing was ticked.'
                return None
            act(state, mdv.tick_chapter, key, num, said, done=True, pick=ticked_msg)
    elif tab == 'Practice':
        if k == ord('f'):
            open_m = [m for m in data()[0]['mistakes'] if not m['fixed']]
            if not open_m:
                state['msg'] = 'No open mistakes to fix.'
                return None
            n_line = ask(stdscr, f'number of the mistake you redid right (1 to {len(open_m)}):')
            try:
                idx = int(n_line) - 1
            except ValueError:
                state['msg'] = 'A number, please. Nothing changed.'
                return None
            if 0 <= idx < len(open_m):
                m = open_m[idx]  # the one on screen when you answered; find it again, the file may have moved
                same = lambda x: all(x[f] == m[f] for f in ('date', 'subject', 'type', 'text', 'redo'))
                now = [n for n, x in enumerate((x for x in mdv.read_mistakes() if not x['fixed']), 1) if same(x)]
                if not now:
                    state['msg'] = 'That mistake changed or is already fixed. Nothing changed.'
                    return None
                act(state, mdv.fix_mistake, now[0], pick=lambda o: fixed_msg(idx + 1, m, o))
            else:
                state['msg'] = f'No mistake {n_line}. Nothing changed.'
        elif k == ord('m'):
            try:
                key = mdv.subject_key(ask(stdscr, 'mistake in which subject (accounts, maths, english, eco, bst):'),
                                      allow_other=False)
            except SystemExit as e:
                state['msg'] = one_line(e.code)
                return None
            mtype = ask(stdscr, f'type ({", ".join(mdv.MISTAKE_TYPES)}):').lower()
            if mtype not in mdv.MISTAKE_TYPES:  # said now, not after you typed the whole mistake
                state['msg'] = f'The type must be one of: {", ".join(mdv.MISTAKE_TYPES)}. Nothing was logged.'
                return None
            chapter = ask(stdscr, 'chapter (Enter to let mdv guess):')
            text = ask(stdscr, 'what went wrong:')
            act(state, mdv.add_mistake, key, mtype, text, chapter,
                pick=lambda o: 'Logged: ' + clean(o.splitlines()[-1].lstrip('- [ ]')) if o else '')
        elif k == ord('c'):
            return ('quiz',)
        elif k in (ord('s'), ord('o')):
            found = act(state, analysis)  # a damaged file is said in the footer, it must not close the TUI
            if found is None:
                return None
            drills = found['drills']
            if not drills:
                state['msg'] = 'no drills yet: log mistakes with m first.'
                return None
            n_line = ask(stdscr, f'drill number (1-{len(drills)}): ')
            try:
                d = drills[int(n_line) - 1]
            except (ValueError, IndexError):
                state['msg'] = 'no such drill.'
                return None
            if k == ord('o'):
                if d['files']:
                    return ('note', d['files'][0])
                state['msg'] = 'that drill has no notes file.'
            elif not d['subject']:
                state['msg'] = 'a habit drill has no subject to time.'
            else:
                act(state, mdv.timer_start, d['subject'], f'drill: {d["chapter"] or d["kind"]}',
                    pick=lambda o: started_msg(o, 'x on the Study tab stops it.'))
    elif tab == 'Library':
        if k in (10, 13, curses.KEY_ENTER):
            cur = state['stack'][-1] if state['stack'] else mdv.default_study()
            dirs, files = state['lib']
            entries = dirs + files
            if 0 <= state['lib_at'] < len(entries):
                full = os.path.join(cur, entries[state['lib_at']])
                if os.path.isdir(full):
                    state['stack'].append(full); state['top'] = 0; state['lib_at'] = 0
                else:
                    return ('note', full)
        elif k == ord('u'):
            if state['stack']:
                left = os.path.basename(state['stack'].pop())
                _, dirs, _ = library_rows(None, state['stack'], 0)
                state['lib_at'] = dirs.index(left) if left in dirs else 0  # back on the folder you left
            else:
                state['lib_at'] = 0
            state['top'] = 0
    return None


def full_agent(tab, body):
    """A: leave the TUI for the full interactive agent, with this tab as the first message."""
    msg = ('I am in mdv --tui on the ' + tab + ' tab. It shows this:\n\n'
           + screen_text(tab, body)[:6000]
           + '\n\nRead it, say in one short sentence what you see, then wait for my question.')
    subprocess.run([mdv_bin(), '--agent', msg])


def main():
    """Run the TUI. Actions that need the whole terminal (a note, the quiz, a pomodoro, the
    full agent) run between two TUI sessions, and the TUI comes back on the same tab."""
    try:
        while True:
            try:
                action = curses.wrapper(loop)
            except KeyboardInterrupt:
                break
            if not action:
                break
            sys.stdout.write('\033[H\033[2J')  # a clean screen, not the last TUI frame or run
            sys.stdout.flush()
            back = {'quiz': 'Back from the quiz.', 'pomo': 'Back from the pomodoro.',
                    'agent': 'Back from the agent.'}
            STATE['msg'] = back.get(action[0], '')
            try:
                if action[0] == 'note':
                    subprocess.run([mdv_bin(), action[1]])
                elif action[0] == 'quiz':
                    subprocess.run([mdv_bin(), '--quiz'])
                elif action[0] == 'pomo':
                    subprocess.run([mdv_bin(), '--pomo', action[1]])
                elif action[0] == 'agent':
                    full_agent(action[1], action[2])
            except KeyboardInterrupt:
                pass  # Ctrl-C ends the quiz or the agent, then the TUI comes back
    finally:
        AGENT.stop()


if __name__ == '__main__':
    main()
