#!/usr/bin/env python3
"""Tests for tui.py, the terminal study desk. Everything runs in a pretend home folder."""
import datetime
import fcntl
import importlib.machinery
import importlib.util
import json
import os
import pty
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
STATUS = '# Status\n\n## Accountancy\n\n- [ ] Goodwill\n- [ ] Admission\n\n## Economics\n\n- [ ] Money\n'
FAKE_PI = r'''#!%s
import json, signal, sys, time
def say(t):
    print(json.dumps({'type': 'message_update', 'assistantMessageEvent': {'type': 'text_delta', 'delta': t}}), flush=True)
def term(*a):
    say(' LATE'); sys.exit(143)
signal.signal(signal.SIGTERM, term)
q = sys.argv[-1]
if q == 'fail':
    sys.stderr.write('Error: no model\n'); sys.exit(1)
say('answer to ' + q)
if q == 'slow':
    time.sleep(20)
''' % sys.executable


class Tui(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.realpath(tmp.name)
        self.study = os.path.join(self.home, 'study')
        for d in ('00_Plan', '09_Study_Desk_Data'):
            os.makedirs(os.path.join(self.study, d))
        self.write('00_Plan/02_STATUS.md', STATUS)
        pi = os.path.join(self.home, 'pi')
        with open(pi, 'w') as f:
            f.write(FAKE_PI)
        os.chmod(pi, 0o755)
        env = {'HOME': self.home, 'MDV_STUDY': self.study, 'MDV_SRS': os.path.join(self.home, 'srs.json'),
               'MDV_PI': pi, 'MDV_NOW': '2026-12-25T14:00:00', 'MDV_TODAY': '2026-12-25', 'TERM': 'xterm-256color'}
        p = mock.patch.dict(os.environ, env)  # HOME first: tui.py restarts itself when it finds the venv there
        p.start()
        self.addCleanup(p.stop)
        loader = importlib.machinery.SourceFileLoader('tui_under_test', os.path.join(HERE, 'tui.py'))
        self.tui = importlib.util.module_from_spec(importlib.util.spec_from_loader('tui_under_test', loader))
        loader.exec_module(self.tui)

    def write(self, rel, text):
        with open(os.path.join(self.study, rel), 'w', encoding='utf-8') as f:
            f.write(text)

    def timer(self, running, sessions=()):
        self.write('09_Study_Desk_Data/mdv_timer.json', json.dumps({'running': running, 'sessions': list(sessions)}))

    def text(self, rows):
        return '\n'.join(self.tui.plain(r) for r in rows)

    # ---- time

    def test_study_and_history_count_only_todays_part_of_a_timer(self):
        self.timer({'subject': 'eco', 'topic': '', 'kind': 'timer', 'start': '2026-12-24T22:00:00'})
        at = datetime.datetime(2026, 12, 25, 0, 30)
        D = self.tui.data()[0]
        self.assertIn('total 30 min', self.text(self.tui.study_rows(D, at)))
        self.assertIn('Economics 30 min', self.text(self.tui.history_rows(D, at)))

    def test_a_dead_pomodoro_stops_at_its_planned_end(self):
        self.timer({'subject': 'eco', 'topic': '', 'kind': 'pomo', 'start': '2026-12-25T10:00:00',
                    'until': '2026-12-25T10:50:00'})
        at = datetime.datetime(2026, 12, 25, 14, 0)
        D = self.tui.data()[0]
        out = self.text(self.tui.study_rows(D, at))
        self.assertIn('10:00 to 10:50, not logged yet', out)
        self.assertIn('total 50 min', out)
        self.assertIn('Economics 50 min', self.text(self.tui.history_rows(D, at)))

    # ---- data

    def test_a_new_flashcard_is_noticed(self):
        self.assertEqual(len(self.tui.data()[1]), 0)
        self.write('n.md', '? Q :: A\n')
        self.tui.CACHE['notes_at'] = 0  # two seconds later
        self.assertEqual(len(self.tui.data()[1]), 1)

    def test_a_new_mock_shows_on_board_and_history(self):
        t, at = self.tui, self.tui.mdv.now()
        self.assertIn('No test or mock marks recorded yet', self.text(t.board_rows(t.data()[0], at)))
        self.write('00_Plan/MOCK_LOG.md', ''.join(f'- 2026-12-{d} | Economics | Test {d} | {d}/40\n' for d in range(11, 18)))
        D = t.data()[0]  # the new file is noticed without a restart
        board, history = self.text(t.board_rows(D, at)), self.text(t.history_rows(D, at))
        self.assertLess(board.index('17/40'), board.index('13/40'))
        self.assertNotIn('12/40', board)
        self.assertIn('2 older on the History tab', board)
        self.assertLess(history.index('17/40 (42%)  Test 17'), history.index('11/40'))
        self.write('00_Plan/07_COMPLETION_PLAN.md', '| Subject | Finish by | Exam |\n|---|---|---|\n| Accountancy | 4 Jan | 23 Feb |\n')
        self.timer(None, [{'day': '2026-12-24', 'subject': 'eco', 'minutes': 30}])
        D = t.data()[0]
        self.assertIn('Weeks to the last exam', self.text(t.board_rows(D, at)))
        self.assertIn('17/40', self.text(t.board_rows(D, at)))
        self.assertIn('Total over these 1 days', self.text(t.history_rows(D, at)))
        self.assertIn('11/40', self.text(t.history_rows(D, at)))

    def test_a_damaged_running_timer_is_no_timer(self):
        for run in ({'subject': 'eco'}, {'subject': 'eco', 'start': 'x'}, {'start': '2026-12-25T10:00:00'}, 'x', None):
            self.assertIsNone(self.tui.running_block({'timer': {'running': run}}), run)

    def test_act_reports_a_damaged_file_instead_of_raising(self):
        self.timer({'subject': 'eco', 'start': 'garbage'})
        state = {}
        self.tui.act(state, self.tui.mdv.timer_stop)
        self.assertIn('damaged', state['msg'])

    # ---- keys

    def keys(self, tab, key, *answers):
        state = dict(self.tui.STATE, tab=self.tui.TABS.index(tab), msg='')
        with mock.patch.object(self.tui, 'ask', side_effect=list(answers)):
            self.tui.tab_key(None, state, ord(key))
        return state['msg']

    def test_a_tick_needs_a_real_group(self):
        self.assertIn('No group given', self.keys('Plan', 't', 'acc', ''))
        self.assertIn('no Accountancy group', self.keys('Plan', 't', 'acc', '²', 'done'))
        with open(os.path.join(self.study, '00_Plan/02_STATUS.md'), encoding='utf-8') as f:
            self.assertEqual(f.read(), STATUS)
        self.assertEqual(self.keys('Plan', 't', 'acc', '1', 'done'), 'Ticked: Goodwill')

    def test_pomodoro_odd_digit_is_refused(self):
        self.assertIn('unknown subject', self.keys('Study', 'p', '²'))

    def test_a_wrong_mistake_type_is_refused_before_the_text(self):
        self.assertIn('Nothing was logged', self.keys('Practice', 'm', 'maths', 'silly'))  # no third question
        self.assertTrue(self.keys('Practice', 'm', 'maths', 'Concept', 'Calculus', 'sign').startswith('Logged:'))

    def test_fixing_a_mistake_adds_one_check_a_week_later(self):
        self.keys('Practice', 'm', 'acc', 'concept', 'Goodwill', 'used average profit')
        self.assertEqual(self.keys('Practice', 'f', '1'),
                         'Fixed mistake 1, check again on 2027-01-01: Accountancy, used average profit')
        self.assertEqual(self.keys('Practice', 'f', '1'), 'Fixed mistake 1 for good: Accountancy, used average profit')
        self.assertIn('No open mistakes', self.keys('Practice', 'f'))

    def test_a_drill_timer_shows_the_long_timer_warning_first(self):
        self.keys('Practice', 'm', 'acc', 'concept', 'Goodwill', 'used average profit')
        self.timer({'subject': 'eco', 'topic': '', 'kind': 'timer', 'start': '2026-12-25T08:00:00'})
        msg = self.keys('Practice', 's', '1')
        self.assertTrue(msg.startswith('Warning: that timer ran 6 h 00 min'), msg)
        self.assertIn('Timer started: Accountancy - drill: Goodwill', msg)
        self.assertIn('x on the Study tab stops it.', msg)

    def test_drill_keys_and_the_ai_panel_survive_a_damaged_mistakes_table(self):
        self.write('09_Study_Desk_Data/study_desk_export.json', '{"tables": {"mistakes": {"rows": [null]}}}')
        for key in 'so':
            self.assertIn('damaged', self.keys('Practice', key))
        a = self.tui.Agent()
        a.ask('two', 'Practice', [])
        self.assertIn('damaged', a.log[-1][1])

    # ---- drawing

    def test_wide_letters_never_pass_the_edge(self):
        class Win:
            def addstr(self, y, x, text, attr=0):
                self.row = getattr(self, 'row', '') + text
        for row in ('日本語日本語日本語', 'ab😀😀😀😀😀', 'हिन्दी नोट हिन्दी नोट', 'plain text here', 'a\tb\x00c' * 4,
                    'bad\udcffname.md long'):
            for w in range(1, 24):
                win = Win()
                self.tui.put(win, 0, 0, row, w, fill='bar')
                self.assertEqual(self.tui.cells(win.row), w, (row, w, win.row))
        win = Win()
        self.tui.put(win, 0, 0, [('abc', ''), ('defgh', '')], 5)
        self.assertEqual(win.row, 'abcd…')

    def test_panel_lines_fit_any_width(self):
        self.tui.AGENT.log = [['ai', 'नमस्ते 😀😀😀 日本語日本語 word'], ['tool', 'bash: mdv --desk']]
        for w in (1, 2, 3, 10, 40):
            self.assertTrue(all(self.tui.cells(t) <= max(w, 2) for t, _ in self.tui.panel_lines(w)), w)

    # ---- the AI panel

    def wait(self, agent, cond):
        end = time.time() + 15
        while not cond():
            agent.drain()
            self.assertLess(time.time(), end, agent.log)
            time.sleep(0.02)

    def test_a_stopped_answer_never_reaches_the_next_chat(self):
        a = self.tui.Agent()
        self.addCleanup(a.stop)
        a.ask('slow', 'Study', [])
        old = a.proc
        self.wait(a, lambda: 'answer to slow' in str(a.log))
        a.new_chat()
        a.ask('two', 'Study', [])
        self.wait(a, lambda: not a.busy())
        old.wait(10)
        time.sleep(0.3)
        a.drain()
        self.assertEqual(a.log, [['info', 'New conversation.'], ['you', 'two'], ['ai', 'answer to two']])

    def test_a_failed_answer_shows_why(self):
        a = self.tui.Agent()
        a.ask('fail', 'Study', [])
        self.wait(a, lambda: not a.busy())
        self.assertEqual(a.log[-1], ['err', 'pi stopped (code 1). Error: no model'])

    # ---- the real program in a real terminal

    def run_keys(self, *steps, size=(24, 80)):
        """Start mdv --tui on a pty; each step is keys (bytes) or a new (rows, columns). Returns (exit code, output)."""
        main, sub = pty.openpty()
        fcntl.ioctl(sub, termios.TIOCSWINSZ, struct.pack('HHHH', *size, 0, 0))
        p = subprocess.Popen([sys.executable, os.path.join(HERE, 'tui.py')], stdin=sub, stdout=sub, stderr=sub,
                             start_new_session=True)
        os.close(sub)
        out = b''

        def read(quiet, limit=20):
            nonlocal out
            end = time.time() + limit
            while time.time() < end and select.select([main], [], [], quiet)[0]:
                try:
                    out += os.read(main, 65536)
                except OSError:
                    return
        try:
            end = time.time() + 30
            while b'quit' not in out and time.time() < end and p.poll() is None:
                read(0.3, 1)
            for s in steps:
                if isinstance(s, tuple):
                    fcntl.ioctl(main, termios.TIOCSWINSZ, struct.pack('HHHH', *s, 0, 0))
                    os.kill(p.pid, 28)  # SIGWINCH
                else:
                    os.write(main, s)
                read(0.15, 2)
            end = time.time() + 20
            while p.poll() is None and time.time() < end:
                read(0.1, 0.5)
            return p.poll(), out.decode('utf-8', 'replace')
        finally:
            if p.poll() is None:
                p.kill()
            p.wait()
            os.close(main)

    def test_every_tab_opens_and_q_leaves(self):
        code, out = self.run_keys(*[b'l'] * 6, b'?', b'x', b'q')
        self.assertEqual(code, 0, out[-2000:])
        for word in ('Subjects', 'Main work|No study window', 'Board', 'History', 'Mistakes', 'Library'):
            self.assertTrue(any(w in out for w in word.split('|')), word)

    def test_tiny_windows_do_not_close_it(self):
        code, out = self.run_keys((3, 12), b'a', b'i', b'x', (1, 1), b'\x1b', b'\x1b', b'1', b'\x1b', (2, 3),
                                  b'l', (24, 80), b'q')
        self.assertEqual(code, 0, out[-2000:])

    def test_damaged_files_do_not_close_it(self):
        self.write('09_Study_Desk_Data/mdv_timer.json', '{"running": {"subject": "eco"}, "sessions": [{"day": "2026-12-25"}]}')
        self.write('09_Study_Desk_Data/study_desk_export.json', '[]')
        code, out = self.run_keys(*[b'l'] * 6, b'x', b'1', b'\r', b'q')
        self.assertEqual(code, 0, out[-2000:])
        self.assertIn('damaged', out)


if __name__ == '__main__':
    unittest.main()
