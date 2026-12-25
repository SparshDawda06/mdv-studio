#!/usr/bin/env python3
"""mdv-tui — the study desk in the terminal: a clone of the study-desk website screens.

    mdv --tui    opens it. Tabs: Study, Plan, Board, History, Practice, Library.

The screens read the same data as `mdv --desk`: the study-desk export in
09_Study_Desk_Data, the plan files in 00_Plan, the local timer and the flashcard
state. Actions write through the same tested mdv functions the commands use, so
the timer, mistakes and chapter ticks behave exactly like the commands.

Keys: Tab or right arrow goes to the next tab, left arrow back. Up and down
scroll. 1 to 5 start a subject timer on the Study tab. x stops, p starts a
pomodoro, l logs minutes. On Plan, t ticks a chapter (it asks for your words).
On Practice, f fixes a mistake, m logs one, c runs the flashcard quiz. On
Library, Enter opens a folder or a note in neovim, u goes up. ? shows the keys,
q leaves.
"""
import contextlib
import curses
import importlib.machinery
import importlib.util
import io
import json
import os
import queue
import signal
import subprocess
import sys
import textwrap
import threading
import time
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
FOOT = {
    'Study': '1-5 start a subject · x stop · p pomodoro · l log minutes · Tab next · a AI · ? keys · q leave',
    'Plan': 't tick a chapter (asks your words) · Tab next · a AI · ? keys · q leave',
    'Board': 'Tab next · a AI · ? keys · q leave',
    'History': 'Tab next · a AI · ? keys · q leave',
    'Practice': 'f fix a mistake · m log a mistake · c flashcard quiz · Tab next · a AI · ? keys · q leave',
    'Library': 'Enter open folder or note · u up · Tab next · a AI · ? keys · q leave',
}
HELP = [
    ('Study', ['1 to 5   start the subject timer (asks for a topic)', 'x   stop the timer and log the time',
               'p   pomodoro blocks for the chosen subject', 'l   log minutes you studied away from the PC']),
    ('Plan', ['t   tick a chapter group: it asks which subject and number, then your own words',
              '      the tick goes into 02_STATUS.md and is logged in TICK_LOG.md']),
    ('Board', ['read only: days to the target and the exams, progress per subject, paper dates']),
    ('History', ['read only: the last seven study days, minutes per subject']),
    ('Practice', ['f   fix the mistake you name (marks it done)', 'm   log a new mistake',
                  'c   the flashcard quiz (leaves the TUI for it)']),
    ('Library', ['Enter   open a folder, or a note in neovim', 'u   go up one folder']),
    ('Everywhere', ['Tab or right   next tab · left or Backspace   previous tab',
                    'Up and down   scroll · ?   this page · q   leave']),
]


# ---------------------------------------------------------------- data and rows

CACHE = {}


def data():
    """The desk data, cached until one of its inputs changes."""
    sig = mdv.desk_inputs()
    if CACHE.get('sig') != sig:
        CACHE['sig'] = sig
        CACHE['D'] = mdv.desk_data()
        CACHE['cards'] = mdv.find_cards([mdv.default_study()])
        CACHE['srs'] = mdv.load_srs()
    return CACHE['D'], CACHE['cards'], CACHE['srs']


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


def study_rows(D, at):
    t = at.date()
    tstr = t.isoformat()
    L = [f'{t:%A %d %B %Y}. The study desk in the terminal, same data as the website.', '']
    run = D['timer'].get('running')
    L.append(mdv.running_line(run, at) if run else 'No timer running.')
    per = today_minutes(D, tstr)
    tot = sum(per.values())
    L.append('Studied today: ' + (', '.join(f'{mdv.desk_name(k)} {mdv.hm(v)}' for k, v in sorted(per.items()))
                                  + f' (total {mdv.hm(tot)})' if tot else 'nothing timed yet.'))
    L += ['', 'Subjects  (1-5 start, x stop)', '']
    for i, key in enumerate(mdv.SUBJECT_ORDER, 1):
        g = D['status'].get(key, [])
        done = sum(1 for x in g if x['done'])
        L.append(f'[{i}] {mdv.desk_name(key)}: {done} of {len(g)} groups · today {mdv.hm(per.get(key, 0))}')
    sess = [s for s in D['timer']['sessions'] if s.get('day') == tstr]
    if sess:
        L += ['', 'Sessions on this PC today', '']
        for s in sess:
            topic = f' - {s["topic"]}' if s.get('topic') else ''
            L.append(f'  {mdv.desk_name(s["subject"])}{topic}: {mdv.hm(mdv.session_minutes(s))}')
    day = next((d for d in (D['export'] or {}).get('tables', {}).get('days', {}).get('rows', [])
                if d.get('date') == tstr), None)
    if day:
        L += ['', f'Study day: started {day.get("started_local", "?")}'
                  + (f', ended {day.get("ended_local", "?")}' if day.get('ended_local') else ' (still open).')]
    return L


def plan_rows(D, at):
    t = at.date()
    tstr = t.isoformat()
    L = ['Plan: today, tomorrow and what is coming up.', '']
    win = mdv.current_window(D['plan']['windows'], t)
    if win:
        L.append(f'Main work: {win["main"]}' + (f'. Also: {win["also"]}' if win['also'] else ''))
        L.append('')
    else:
        L.append('No study window in 07_COMPLETION_PLAN.md covers today.')
        L.append('')
    tabs = (D['export'] or {}).get('tables', {})
    items = tabs.get('plan_items', {}).get('rows', [])
    for label, want in (('study-desk plan for today', tstr),
                        ('study-desk plan for tomorrow', (t + datetime.timedelta(days=1)).isoformat())):
        rows = [p for p in items if p.get('plan_date') == want]
        if rows:
            L += [label + ':', '']
            for p in sorted(rows, key=lambda x: x.get('position') or 0):
                text = ' '.join((p.get('text') or '').split())
                L.append(f'  {"(done) " if p.get("done") else ""}{mdv.desk_name(p.get("subject"))}: {text[:90]}')
            L.append('')
    L += ['Next unticked group per subject:', '']
    for key in mdv.SUBJECT_ORDER:
        nxt = next((g for g in D['status'].get(key, []) if not g['done']), None)
        if nxt:
            n = D['status'][key].index(nxt) + 1
            L.append(f'  {mdv.desk_name(key)} group {n}: {nxt["text"][:80]}')
    return L


def board_rows(D, at):
    t = at.date()
    L = ['Board: days to the target and the exams, progress per subject.', '']
    exams = ((D['export'] or {}).get('schedule') or {}).get('exams', [])
    if exams:
        L += ['Exams', '']
        for e in sorted(exams, key=lambda x: x.get('date') or ''):
            try:
                left = (datetime.date.fromisoformat(e['date']) - t).days
            except Exception:
                left = None
            L.append(f'  {mdv.desk_name(e.get("subject"))}: {e.get("date", "?")}'
                     + (f' ({left} days)' if left is not None else ''))
        L.append('')
    L += ['Progress per subject', '']
    for key in mdv.SUBJECT_ORDER:
        g = D['status'].get(key, [])
        done = sum(1 for x in g if x['done'])
        pct = round(100 * done / len(g)) if g else 0
        fin = D['plan']['finish'].get(key)
        days = (fin - t).days if fin else None
        L.append(f'  {mdv.desk_name(key)}: {done} of {len(g)} {mdv.progress_bar(pct)}'
                 + (f' · finish by {fin:%d %b}' if fin else '')
                 + (f' ({days} days)' if days is not None else ''))
    soon = [p for p in D['plan']['papers'] if p['date'] and 0 <= (p['date'] - t).days <= 21]
    if soon:
        L += ['', 'Papers due within 21 days', '']
        for p in soon:
            L.append(f'  {p["label"]}: {mdv.desk_name(p["subject"])} — {p["paper"][:70]}')
    return L


def history_rows(D, at):
    t = at.date()
    L = ['History: the last seven study days, minutes per subject.', '']
    per_day = {}
    tabs = (D['export'] or {}).get('tables', {})
    for (day, subj), v in mdv.export_minutes(tabs).items():
        per_day.setdefault(day, {})[subj] = per_day.get(day, {}).get(subj, 0) + v
    for s in D['timer']['sessions']:
        per_day.setdefault(s.get('day', ''), {})[s['subject']] = \
            per_day.get(s.get('day', ''), {}).get(s['subject'], 0) + mdv.session_minutes(s)
    days = sorted(d for d in per_day if d)[-7:]
    if not days:
        L.append('No study days recorded yet.')
        return L
    for day in days:
        mins = per_day[day]
        total = sum(mins.values())
        bar = '█' * min(40, int(total / 15))
        parts = ', '.join(f'{mdv.desk_name(k)} {mdv.hm(v)}' for k, v in sorted(mins.items()))
        L.append(f'  {day}  {bar} {mdv.hm(total)}')
        L.append(f'      {parts}')
    week = sum(sum(per_day[d].values()) for d in days)
    L += ['', f'Total over these {len(days)} days: {mdv.hm(week)} ({week / 60:.1f} hours).']
    return L


def practice_rows(D, cards, srs, at):
    t = at.date()
    tstr = t.isoformat()
    L = ['Practice: mistakes, flashcards and papers.', '']
    open_m = [m for m in D['mistakes'] if not m['fixed']]
    due_m = [m for m in open_m if m['redo'] <= tstr]
    L.append(f'Mistakes: {len(open_m)} open, {len(due_m)} due for redo today.')
    for i, m in enumerate(open_m[:12], 1):
        L.append(f'  {i}. {m["date"]} {mdv.desk_name(m["subject"])}'
                 + (f' · {m["chapter"]}' if m['chapter'] else '')
                 + f' [{m["type"]}] {m["text"][:60]} (redo {m["redo"]})')
    L += ['', 'Flashcards', '']
    due = sum(1 for c in cards if c['id'] in srs and srs[c['id']]['due'] <= tstr)
    new = sum(1 for c in cards if c['id'] not in srs)
    weak = sum(1 for c in cards if c['id'] in srs and srs[c['id']]['box'] <= 2)
    L.append(f'  {len(cards)} cards: {due} due, {new} never asked, {weak} weak. Press c for the quiz.')
    return L


def library_rows(D, stack, at_idx):
    cur = stack[-1] if stack else mdv.default_study()
    L = [f'Library: {cur.replace(str(os.path.expanduser("~")), "~", 1)}', '']
    dirs, files = [], []
    for name in sorted(os.listdir(cur)):
        full = os.path.join(cur, name)
        if name.startswith('.') or name.startswith('_'):
            continue
        if os.path.isdir(full):
            dirs.append(name)
        elif name.endswith('.md'):
            files.append(name)
    entries = dirs + files
    for i, name in enumerate(entries):
        mark = '>' if i == at_idx else ' '
        kind = '[dir] ' if i < len(dirs) else '[note]'
        L.append(f' {mark} {kind} {name}' + ('/' if i < len(dirs) else ''))
    if stack:
        L += ['', 'u goes up.']
    return L, dirs, files


# ---------------------------------------------------------------- actions

def captured(fn, *a, **k):
    """Run an mdv function that prints, and return (output, result)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        result = fn(*a, **k)
    return buf.getvalue().strip(), result


def ask(stdscr, label):
    """A one-line question at the bottom. It waits for Enter (the live redraw pauses meanwhile)."""
    h, w = stdscr.getmaxyx()
    stdscr.move(h - 2, 0)
    stdscr.clrtoeol()
    stdscr.addnstr(h - 2, 0, (label + ' ')[:w - 1], w - 1, curses.A_REVERSE)
    stdscr.refresh()
    stdscr.timeout(-1)
    curses.echo()
    curses.curs_set(1)
    try:
        s = stdscr.getstr(h - 2, min(len(label) + 1, w - 2), 200).decode('utf-8', 'replace').strip()
    except Exception:
        s = ''
    finally:
        curses.noecho()
        curses.curs_set(0)
        stdscr.timeout(TICK_MS)
    return s


def mdv_bin():
    return os.path.realpath(os.path.join(HERE, 'mdv'))


# ---------------------------------------------------------------- the AI panel

TICK_MS = 200  # the loop wakes this often, so the stopwatch and the AI panel stay live


def screen_text(tab, body):
    """The current tab as plain text, for the agent."""
    return '\n'.join([f'Tab: {tab}', ''] + list(body))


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

    def busy(self):
        return self.proc is not None and self.proc.poll() is None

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
                '-p', '--mode', 'json', '--session-dir', self.SESSION_DIR,
                '--session-id', self.session, '--', question]

    def ask(self, question, tab, body):
        if self.busy():
            return 'Still answering. Wait, or press K to stop it.'
        try:
            argv = self.argv(question, tab, body)
        except (RuntimeError, OSError, SystemExit) as e:
            self.log.append(['err', str(e)])
            return None
        env = dict(os.environ, MDV_BIN=mdv_bin())
        try:
            env['PATH'] = mdv.agent_shim() + os.pathsep + env.get('PATH', '')
        except OSError:
            pass
        cwd = mdv.default_study()
        os.makedirs(cwd, exist_ok=True)
        os.makedirs(self.SESSION_DIR, exist_ok=True)
        self.log.append(['you', question])
        self.log.append(['ai', ''])
        self.err = []
        try:
            self.proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         start_new_session=True)
        except OSError as e:
            self.log.append(['err', f'could not start pi: {e}'])
            return None
        self.started = time.time()
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        threading.Thread(target=self._read_err, args=(self.proc,), daemon=True).start()
        return None

    def _read(self, proc):
        for raw in proc.stdout:
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            t = e.get('type')
            if t == 'message_update':
                a = e.get('assistantMessageEvent') or {}
                if a.get('type') == 'text_delta':
                    self.q.put(('text', a.get('delta', '')))
            elif t == 'tool_execution_start':
                args = e.get('args') or {}
                what = args.get('command') or args.get('path') or args.get('file_path') or ''
                self.q.put(('tool', f'{e.get("toolName", "tool")}: {" ".join(str(what).split())[:120]}'))
            elif t == 'turn_start':
                self.q.put(('turn', ''))
        proc.wait()
        self.q.put(('done', proc.returncode))

    def _read_err(self, proc):
        for raw in proc.stderr:
            line = raw.decode('utf-8', 'replace').rstrip()
            if line and 'creating a new session' not in line:
                self.err.append(line)
                del self.err[:-5]

    def drain(self):
        """Move streamed events into the transcript. True when something changed."""
        changed = False
        while True:
            try:
                kind, val = self.q.get_nowait()
            except queue.Empty:
                return changed
            changed = True
            if kind == 'text':
                if not self.log or self.log[-1][0] != 'ai':
                    self.log.append(['ai', ''])
                self.log[-1][1] += val
            elif kind == 'tool':
                if self.log and self.log[-1] == ['ai', '']:
                    self.log.pop()
                self.log.append(['tool', val])
            elif kind == 'done':
                if self.log and self.log[-1] == ['ai', '']:
                    self.log.pop()
                if val not in (0, None) and val != -signal.SIGTERM:
                    self.log.append(['err', f'pi stopped (code {val}). '
                                     + (' / '.join(self.err[-2:]) if self.err else '')])
                self.proc = None

    def stop(self):
        if self.busy():
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except OSError:
                pass
            self.log.append(['info', 'Stopped.'])


AGENT = Agent()

PANEL_FOOT_TYPING = 'type your question · Enter sends · Esc stops typing · arrows scroll the tab'
PANEL_FOOT = 'AI panel: i ask · a close · K stop answer · N new chat · A full agent · [ ] scroll panel'


def panel_lines(width):
    """The transcript wrapped to the panel, as (text, kind) rows."""
    out = []
    for kind, text in AGENT.log:
        label = {'you': 'You: ', 'ai': '', 'tool': '  ran ', 'err': 'Error: ', 'info': ''}[kind]
        if kind == 'ai':
            text = text.strip('\n')
        paras = (label + text).split('\n') if text or label else ['']
        for p in paras:
            wrapped = textwrap.wrap(p, width, subsequent_indent='  ' if kind == 'tool' else '') or ['']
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
    state = STATE

    def rows():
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
        state['lib'] = (dirs, files)
        return rows_

    def draw_panel(x, w, h):
        """The AI panel on the right: a border, the transcript, the input line."""
        for y in range(1, h - 1):
            stdscr.addch(y, x, curses.ACS_VLINE)
        x += 2
        w -= 3
        busy = AGENT.busy()
        status = (f'thinking {int(time.time() - AGENT.started)}s' if busy else 'ready')
        stdscr.addnstr(1, x, f'AI  qwen4 study agent  ({status})'[:w], w, curses.A_BOLD)
        top, bottom = 3, h - 4
        lines = panel_lines(w)
        if not AGENT.log:
            lines = [(t, 'info') for t in textwrap.wrap(
                'Ask about what is on the screen: what to study next, a doubt in a chapter, or '
                'to time or log a session. The agent sees this tab and the study folder.', w)]
        room = max(1, bottom - top + 1)
        state['pscroll'] = max(0, min(state['pscroll'], max(0, len(lines) - room)))
        end = len(lines) - state['pscroll']
        for i, (text, kind) in enumerate(lines[max(0, end - room):end]):
            attr = {'you': curses.A_BOLD, 'tool': curses.A_DIM, 'info': curses.A_DIM,
                    'err': curses.A_BOLD}.get(kind, curses.A_NORMAL)
            stdscr.addnstr(top + i, x, text[:w], w, attr)
        prompt = '> ' + state['input']
        if state['typing']:
            shown = prompt[-(w - 1):]
            stdscr.addnstr(h - 2, x, shown.ljust(w)[:w], w, curses.A_REVERSE)
            return (h - 2, x + len(shown))
        hint = 'i to ask a question' if not busy else 'answering... (K stops)'
        stdscr.addnstr(h - 2, x, hint[:w], w, curses.A_DIM)
        return None

    def draw():
        stdscr.erase()
        h, w = stdscr.getmaxyx()
        title = 'mdv study desk   ' + '  '.join(
            ('*' + t + '*' if i == state['tab'] else t) for i, t in enumerate(TABS))
        stdscr.addnstr(0, 0, title[:w - 1], w - 1, curses.A_REVERSE)
        body = rows()
        pw = min(max(40, int(w * 0.45)), w - 30) if state['panel'] and w >= 70 else (
            w if state['panel'] else 0)
        bw = w - pw if pw < w else 0
        body_h = max(1, h - 3)
        state['top'] = max(0, min(state['top'], max(0, len(body) - body_h)))
        if bw > 1:
            for i, r in enumerate(body[state['top']:state['top'] + body_h]):
                stdscr.addnstr(1 + i, 0, r[:bw - 1], bw - 1)
        cursor = draw_panel(bw, pw, h) if state['panel'] else None
        if state['panel']:
            foot = state['msg'] or (PANEL_FOOT_TYPING if state['typing'] else PANEL_FOOT)
        else:
            foot = state['msg'] or FOOT[TABS[state['tab']]]
        stdscr.addnstr(h - 1, 0, foot[:w - 1], w - 1, curses.A_DIM)
        if cursor:
            curses.curs_set(1)
            stdscr.move(*cursor)
        else:
            curses.curs_set(0)
        stdscr.refresh()
        return body

    def help_page():
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        y = 0
        stdscr.addnstr(y, 0, 'Keys'.ljust(w - 1), w - 1, curses.A_REVERSE); y += 1
        for head, items in HELP:
            if y >= h - 2:
                break
            stdscr.addnstr(y, 0, head.ljust(w - 1), w - 1, curses.A_BOLD); y += 1
            for it in items:
                if y >= h - 2:
                    break
                stdscr.addnstr(y, 0, ('  ' + it)[:w - 1], w - 1); y += 1
        stdscr.addnstr(h - 1, 0, 'any key closes'.ljust(w - 1), w - 1, curses.A_DIM)
        stdscr.refresh()
        stdscr.timeout(-1)
        stdscr.getch()
        stdscr.timeout(TICK_MS)

    body = draw()
    last_sec = int(time.time())
    while True:
        k = read_key(stdscr)
        if k is None:  # a tick: redraw when the answer grew or a second passed
            sec = int(time.time())
            if AGENT.drain() or sec != last_sec or AGENT.busy():
                last_sec = sec
                body = draw()
            continue
        AGENT.drain()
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
                state['input'] = ''
                state['typing'] = False
                if q:
                    state['pscroll'] = 0
                    state['msg'] = AGENT.ask(q, TABS[state['tab']], body) or ''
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
            state['typing'] = state['panel'] and not AGENT.busy()
            body = draw(); continue
        if k == ord('A'):
            return ('agent', TABS[state['tab']], body)
        if state['panel']:
            if k == ord('i'):
                state['typing'] = True; body = draw(); continue
            if k == ord('K'):
                AGENT.stop(); body = draw(); continue
            if k == ord('N'):
                AGENT.new_chat(); body = draw(); continue
            if k == ord('['):
                state['pscroll'] += 5; body = draw(); continue
            if k == ord(']'):
                state['pscroll'] = max(0, state['pscroll'] - 5); body = draw(); continue
            if k == 27:
                state['panel'] = False; body = draw(); continue
        if k in (curses.KEY_RIGHT, 9):
            state['tab'] = (state['tab'] + 1) % len(TABS); state['top'] = 0
        elif k in (curses.KEY_LEFT, 127, curses.KEY_BACKSPACE):
            state['tab'] = (state['tab'] - 1) % len(TABS); state['top'] = 0
        elif k in (curses.KEY_DOWN, ord('j')):
            if TABS[state['tab']] == 'Library':
                state['lib_at'] = min(len(state['lib'][0]) + len(state['lib'][1]) - 1, state['lib_at'] + 1)
            state['top'] = min(n - 1, state['top'] + 1)
        elif k in (curses.KEY_UP, ord('k')):
            if TABS[state['tab']] == 'Library':
                state['lib_at'] = max(0, state['lib_at'] - 1)
            state['top'] = max(0, state['top'] - 1)
        else:
            action = tab_key(stdscr, state, k)
            if action:
                return action
        body = draw()


def tab_key(stdscr, state, k):
    """The keys that belong to one tab. Returns an action that needs the TUI closed, or None."""
    tab = TABS[state['tab']]
    if tab == 'Study':
        if k in range(ord('1'), ord('5') + 1):
            key = mdv.SUBJECT_ORDER[k - ord('1')]
            topic = ask(stdscr, f'topic for {mdv.desk_name(key)} (Enter for none): ')
            out, _ = captured(mdv.timer_start, key, topic)
            state['msg'] = out.splitlines()[-1] if out else 'started.'
        elif k == ord('x'):
            out, _ = captured(mdv.timer_stop)
            state['msg'] = out.splitlines()[-1] if out else 'stopped.'
        elif k == ord('p'):
            return ('pomo', mdv.SUBJECT_ORDER[0])
        elif k == ord('l'):
            try:
                key = mdv.subject_key(ask(stdscr, 'subject (accounts, maths, english, eco, bst): '))
                mins = mdv.minutes_arg(ask(stdscr, 'minutes: '), 'minutes')
                out, _ = captured(mdv.timer_log, key, mins)
                state['msg'] = out.splitlines()[-1] if out else 'logged.'
            except SystemExit as e:
                state['msg'] = str(e.code)
    elif tab == 'Plan':
        if k == ord('t'):
            try:
                key = mdv.subject_key(ask(stdscr, 'subject (accounts, maths, english, eco, bst): '))
                num = ask(stdscr, 'group number: ')
                said = ask(stdscr, 'what did you say? (your own words): ')
                out, _ = captured(mdv.tick_chapter, key, num, said, done=True)
                state['msg'] = out.splitlines()[0] if out else 'ticked.'
            except SystemExit as e:
                state['msg'] = str(e.code)
    elif tab == 'Practice':
        if k == ord('f'):
            n_line = ask(stdscr, 'mistake number to fix: ')
            try:
                idx = int(n_line) - 1
                open_m = [m for m in data()[0]['mistakes'] if not m['fixed']]
                if 0 <= idx < len(open_m):
                    mdv.toggle_checkbox(mdv.mistakes_path(), open_m[idx]['line'])
                    state['msg'] = f'fixed mistake {idx + 1}.'
                else:
                    state['msg'] = 'no such mistake.'
            except ValueError:
                state['msg'] = 'a number, please.'
        elif k == ord('m'):
            try:
                key = mdv.subject_key(ask(stdscr, 'subject: '))
                mtype = ask(stdscr, 'type (concept, careless, time, reading): ')
                text = ask(stdscr, 'what went wrong: ')
                out, _ = captured(mdv.add_mistake, key, mtype.lower(), text)
                state['msg'] = out.splitlines()[-1] if out else 'logged.'
            except SystemExit as e:
                state['msg'] = str(e.code)
        elif k == ord('c'):
            return ('quiz',)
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
                state['stack'].pop()
            state['top'] = 0; state['lib_at'] = 0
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
