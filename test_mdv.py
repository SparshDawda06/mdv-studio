"""Run with: python3 -m unittest. Uses temporary folders only, never your notes or progress."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest

MDV = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mdv')


class Mdv(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.realpath(self.tmp.name)
        self.srs = os.path.join(self.dir, 'srs.json')
        # HOME is the temp folder, so neither the real venv nor real progress is used
        self.env = dict(os.environ, HOME=self.dir, MDV_SRS=self.srs, MDV_TODAY='2026-12-20')

    def note(self, text, name='note.md'):
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        return path

    def mdv(self, *args, **kw):
        return subprocess.run([sys.executable, MDV, *args], env=self.env, capture_output=True,
                              text=True, encoding='utf-8', timeout=60, **kw)

    def render(self, src):
        view = os.path.join(self.dir, 'out.view')
        r = self.mdv('--render', src, view)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(view, encoding='utf-8') as f, open(view + '.json', encoding='utf-8') as g:
            return f.read(), json.load(g)

    def test_code_blocks_are_left_alone(self):
        src = self.note('- [x] real\n~~~\n# code\n- [ ] no\n? q :: a\n~~~\n'
                        '````\n```\n- [ ] no\n```\n````\n- [ ] real\n')
        out = self.mdv('--print', src).stdout
        self.assertIn('1/2 done', out)
        self.assertIn('# code', out)
        self.assertIn('new (never asked): 0', self.mdv('--due', src).stdout)

    def test_markers_match_the_viewer(self):
        text, _ = self.render(self.note('**b** *i* `c`\n'))
        self.assertEqual(text, '\ue000b\ue001 \ue002i\ue003 \ue004c\ue005\n')

    def test_index_links_work_with_spaces_and_brackets(self):
        path = self.note('# One [draft]\n', 'my notes/a (b).md')
        text, meta = self.render(os.path.dirname(path))
        self.assertEqual(list(meta['links'].values()), [path])
        self.assertIn('One (draft)', text)

    def test_encoded_link(self):
        target = self.note('x', 'my note.md')
        _, meta = self.render(self.note('[a](my%20note.md)\n'))
        self.assertEqual(list(meta['links'].values()), [target])

    def test_toggle_keeps_symlink_permissions_and_line_endings(self):
        real = self.note('')
        with open(real, 'wb') as f:
            f.write(b'a\r\n- [ ] b\r\n')
        os.chmod(real, 0o600)
        link = os.path.join(self.dir, 'link.md')
        os.symlink(real, link)
        self.assertEqual(self.mdv('--toggle', link, '2').returncode, 0)
        self.assertTrue(os.path.islink(link))
        self.assertEqual(stat.S_IMODE(os.stat(real).st_mode), 0o600)
        with open(real, 'rb') as f:
            self.assertEqual(f.read(), b'a\r\n- [x] b\r\n')

    def test_quiz_saves_progress(self):
        src = self.note('? q :: a\n')
        self.assertIn('1 known', self.mdv('--quiz', src, input='\ny\n').stdout)
        with open(self.srs, encoding='utf-8') as f:
            self.assertEqual([c['due'] for c in json.load(f).values()], ['2026-12-22'])

    def test_quiz_never_overwrites_damaged_progress(self):
        with open(self.srs, 'w') as f:
            f.write('{"half":')
        r = self.mdv('--quiz', self.note('? q :: a\n'), input='\ny\n')
        with open(self.srs) as f:
            self.assertEqual(f.read(), '{"half":')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('Nothing was changed', r.stderr)

    def test_bad_numbers_give_a_short_message(self):
        src = self.note('? q :: a\n')
        for args in (('--toggle', src, 'x'), ('--quiz', src, '--new', 'x')):
            r = self.mdv(*args)
            self.assertIn('must be a number', r.stderr)
            self.assertNotIn('Traceback', r.stderr)

    def test_watcher_survives_a_save_that_replaces_the_file(self):
        src, view = self.note('one\n'), os.path.join(self.dir, 'v.view')
        self.assertEqual(self.mdv('--render', src, view).returncode, 0)
        p = subprocess.Popen([sys.executable, MDV, '--watch', src, view], env=self.env)
        try:
            time.sleep(1.5)
            os.remove(src)
            time.sleep(1.5)
            self.note('two\n')
            deadline = time.time() + 20
            while time.time() < deadline:
                with open(view, encoding='utf-8') as f:
                    if f.read() == 'two\n':
                        break
                time.sleep(0.2)
            else:
                self.fail('the page was not updated')
            os.remove(view)
            p.wait(timeout=20)
        finally:
            p.kill()
            p.wait()


STATUS = """# Status

## Pre-board marks

| Subject | Marks |
|---|---|
| Accountancy | ? |

## Applied Maths (80)

- [ ] Calculus (15)
- [ ] Financial Mathematics (15)

## Accountancy (80) · book: TS Grewal

- [x] Partnership fundamentals
- [ ] Goodwill
- [ ] Admission
- [ ] Retirement & Death
"""

PLAN = """# Completion plan

## The dates

| Subject | Groups left | Hours | Finish by | Latest safe date | Exam |
|---|---|---|---|---|---|
| 1. Accountancy | 3 | about 9 | **4 Jan** | 9 Feb | 23 Feb |
| 2. Applied Maths | 2 | about 6 | **12 Jan** | 23 Feb | 9 Mar |

## What to study, in order

| Dates | Main work | Also |
|---|---|---|
| 25 Dec to 4 Jan | All of Accountancy (Track A) | Finish Maths Ch 5 |
| 5 to 12 Jan | The rest of Applied Maths (Track B) | First Accountancy mock |
| From 6 Feb | Revision, nearest exam first | The other papers |

## When to sit each paper

| Date | Subject | Paper |
|---|---|---|
| Sat 2 Jan | Accountancy | [MOCK_01](../01_Accountancy/MOCK_01.md) |
"""


class Desk(unittest.TestCase):
    """The study desk, timer, mistakes and chapter ticks, in a pretend ~/study."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.realpath(self.tmp.name)
        self.study = os.path.join(self.home, 'study')
        os.makedirs(os.path.join(self.study, '00_Plan'))
        os.makedirs(os.path.join(self.study, '09_Study_Desk_Data'))
        self.write('00_Plan/02_STATUS.md', STATUS)
        self.write('00_Plan/07_COMPLETION_PLAN.md', PLAN)
        ms = 1797409239295  # 16 Dec 2026, 13:50 India time
        self.write('09_Study_Desk_Data/study_desk_export.json', json.dumps({
            'schedule': {'exams': [{'subject': 'accounts', 'date': '2027-02-23'}]},
            'tables': {
                'sessions': {'rows': [{'day_date': '2026-12-16', 'subject': 'maths',
                                       'start_ms': ms, 'end_ms': ms + 60 * 60000}]},
                'plan_items': {'rows': [{'plan_date': '2026-12-25', 'position': 1, 'subject': 'accounts',
                                         'text': 'Goodwill sheet', 'done': 0}]},
            }}))
        self.env = dict(os.environ, HOME=self.home, MDV_SRS=os.path.join(self.home, 'srs.json'),
                        MDV_TODAY='2026-12-25', MDV_NOW='2026-12-25T10:00:00')
        self.env.pop('MDV_STUDY', None)

    def write(self, rel, text):
        with open(os.path.join(self.study, rel), 'w', encoding='utf-8') as f:
            f.write(text)

    def read(self, rel):
        with open(os.path.join(self.study, rel), encoding='utf-8') as f:
            return f.read()

    def mdv(self, *args, now=None, today=None, **kw):
        env = dict(self.env)
        if now:
            env['MDV_NOW'] = now
        if today:
            env['MDV_TODAY'] = today
        return subprocess.run([sys.executable, MDV, *args], env=env, capture_output=True,
                              text=True, encoding='utf-8', timeout=60, **kw)

    def test_desk_shows_today_progress_and_countdown(self):
        r = self.mdv('--desk', '--print')
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn('Main work: All of Accountancy (Track A)', out)
        self.assertIn('Accountancy group 2: Goodwill', out)  # first unticked group
        self.assertIn('1 of 4', out)
        self.assertIn('1 of 6 chapter groups ticked', out)
        self.assertIn('04 Jan', out)
        self.assertIn('60 days left', out)
        self.assertIn('Goodwill sheet', out)  # today's study-desk plan
        self.assertIn('MOCK_01', out)  # paper within two weeks
        self.assertIn('The last session timed in study-desk was on 2026-12-16', out)
        self.assertNotIn('Progress  ', out.split('\n')[0])  # no stray checklist header
        self.assertTrue(os.path.exists(os.path.join(self.study, '09_Study_Desk_Data', 'DASHBOARD.md')))

    def test_desk_follows_the_plan_windows(self):
        out = self.mdv('--desk', '--print', today='2027-01-07', now='2027-01-07T09:00:00').stdout
        self.assertIn('Main work: The rest of Applied Maths (Track B)', out)
        self.assertIn('Applied Maths group 1: Calculus (15)', out)

    def test_desk_says_when_the_export_is_stale_or_missing(self):
        path = os.path.join(self.study, '09_Study_Desk_Data', 'study_desk_export.json')
        made = time.mktime((2026, 12, 22, 9, 0, 0, 0, 0, -1))  # 3 days before MDV_NOW
        os.utime(path, (made, made))
        self.assertIn('export is 3 days old', self.mdv('--desk', '--print').stdout)
        os.remove(path)
        out = self.mdv('--desk', '--print').stdout
        self.assertIn('was not found', out)
        self.assertIn('export_study_desk.py', out)
        self.assertIn('Next group', out)  # the plan files still work without the export

    def test_timer_start_stop_logs_minutes(self):
        self.assertIn('Timer started: Applied Maths - Ch 5', self.mdv('--start', 'maths', 'Ch', '5').stdout)
        self.assertIn('running since 10:00 (25 min so far)', self.mdv('--timer', now='2026-12-25T10:25:00').stdout)
        self.assertIn('Stopped Applied Maths: 45 min logged', self.mdv('--stop', now='2026-12-25T10:45:00').stdout)
        data = json.loads(self.read('09_Study_Desk_Data/mdv_timer.json'))
        self.assertIsNone(data['running'])
        self.assertEqual([(s['subject'], s['minutes']) for s in data['sessions']], [('maths', 45.0)])
        self.assertIn('Studied today: **45 min**', self.read('09_Study_Desk_Data/DASHBOARD.md'))
        self.assertIn('No timer is running', self.mdv('--stop').stdout)

    def test_starting_a_new_subject_closes_the_old_one(self):
        self.mdv('--start', 'acc')
        out = self.mdv('--start', 'eco', now='2026-12-25T11:30:00').stdout
        self.assertIn('Stopped Accountancy: 1 h 30 min logged', out)
        self.mdv('--log', 'english', '40', 'Lost Spring')
        data = json.loads(self.read('09_Study_Desk_Data/mdv_timer.json'))
        self.assertEqual(data['running']['subject'], 'eco')
        self.assertEqual([(s['subject'], s['minutes']) for s in data['sessions']],
                         [('accounts', 90.0), ('english', 40.0)])

    def test_bad_subject_and_damaged_timer_file(self):
        r = self.mdv('--start', 'chemistry')
        self.assertIn('unknown subject', r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        self.write('09_Study_Desk_Data/mdv_timer.json', '{"half":')
        r = self.mdv('--start', 'maths')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('Nothing was changed', r.stderr)
        self.assertEqual(self.read('09_Study_Desk_Data/mdv_timer.json'), '{"half":')

    def test_pomodoro_runs_blocks_and_breaks_then_clears(self):
        env = dict(self.env)
        env.pop('MDV_NOW')
        r = subprocess.run([sys.executable, MDV, '--pomo', 'bst', '--work', '0.02', '--break', '0.01',
                            '--rounds', '2'], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('Block 1 done', r.stdout)
        self.assertIn('Pomodoro finished', r.stdout)
        self.assertIsNone(json.loads(self.read('09_Study_Desk_Data/mdv_timer.json'))['running'])

    def test_mistake_log(self):
        r = self.mdv('--mistake', 'accounts', 'concept', 'used average profit | not super profit',
                     '--chapter', 'Goodwill')
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.read('00_Plan/MISTAKES.md')
        self.assertIn('- [ ] 2026-12-25 | Accountancy | Goodwill | concept | used average profit / not '
                      'super profit | redo 2026-12-28', text)
        self.assertIn('redo 2026-12-28', self.mdv('--desk', '--print').stdout)
        later = self.mdv('--desk', '--print', today='2026-12-28', now='2026-12-28T09:00:00').stdout
        self.assertIn('redo now', later)
        self.assertIn('Redo 1 logged mistake', later)
        self.assertIn('must be one of', self.mdv('--mistake', 'accounts', 'silly', 'x').stderr)

    def test_mistakes_report_says_so_when_nothing_is_logged(self):
        r = self.mdv('--mistakes')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('No mistakes logged yet', r.stdout)
        self.assertNotIn('Drills, most urgent first', r.stdout)
        self.assertNotIn('Drills from these mistakes', self.mdv('--desk', '--print').stdout)

    def test_mistakes_report_finds_weak_spots_and_points_drills_at_files(self):
        for rel in ('01_Accountancy/notes', '01_Accountancy/question_bank', '04_Applied_Maths/notes/U3_Calculus',
                    '04_Applied_Maths/question_bank'):
            os.makedirs(os.path.join(self.study, rel))
        self.write('01_Accountancy/notes/02_Goodwill.md', '# Goodwill\n## Super profit method\n')
        self.write('01_Accountancy/question_bank/02_Goodwill.md', '# Goodwill questions\n')
        self.write('01_Accountancy/question_bank/03_Admission.md', '# Admission questions\n')
        os.makedirs(os.path.join(self.study, '01_Accountancy/question_bank/drills'))
        self.write('01_Accountancy/question_bank/drills/03_Admission_Drill.md', '# Admission drill\n')
        self.write('04_Applied_Maths/notes/U3_Calculus/Ch06_Applications_of_Derivatives.md',
                   '# Applications of derivatives\n## Marginal cost\n')
        self.write('04_Applied_Maths/question_bank/01_Calculus.md', '# Calculus questions\n')
        self.mdv('--mistake', 'accounts', 'concept', 'goodwill: used average profit, not super profit', '--chapter', 'Goodwill')
        self.mdv('--mistake', 'accounts', 'concept', 'goodwill hidden goodwill formula')
        self.mdv('--mistake', 'accounts', 'careless', 'sacrifice ratio added wrongly', '--chapter', 'Admission')
        self.mdv('--mistake', 'maths', 'careless', 'sign slip in the derivative of marginal cost')
        r = self.mdv('--mistakes', today='2026-12-30', now='2026-12-30T09:00:00')
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn('4 logged, 4 still open.', out)
        self.assertIn('Accountancy - Goodwill: 2 mistakes (concept). This is a weak spot.', out)
        self.assertIn('4 redos are overdue', out)
        self.assertIn('"goodwill" (2 times)', out)
        self.assertNotIn('Most mistakes are', out)  # concept 2, careless 2: no kind leads
        first = out.split('Drills, most urgent first:')[1].split('\n  2.')[0]
        self.assertIn('Accountancy - Goodwill', first)
        self.assertIn('01_Accountancy/notes/02_Goodwill.md', first)
        self.assertIn('01_Accountancy/question_bank/02_Goodwill.md', first)
        self.assertIn('overdue since 2026-12-28', first)
        self.assertIn('Applied Maths - Calculus: First redo', out)
        self.assertIn('Redo 5 questions from 04_Applied_Maths/question_bank/01_Calculus.md', out)
        self.assertIn('2 chapters were guessed', out)
        self.assertIn('01_Accountancy/question_bank/drills/03_Admission_Drill.md (also in study-desk Practice)', out)
        self.assertNotIn('2.', self.mdv('--mistakes', 'maths').stdout.split('Drills')[1])
        self.assertIn('Drills from these mistakes', self.mdv('--desk', '--print').stdout)
        # the log itself is not changed by the report
        self.assertIn('| Accountancy |  | concept | goodwill hidden goodwill formula |', self.read('00_Plan/MISTAKES.md'))

    def test_mistakes_report_reads_study_desk_and_practice_answers(self):
        data = json.loads(self.read('09_Study_Desk_Data/study_desk_export.json'))
        data['tables']['mistakes'] = {'rows': [
            {'subject': 'accounts', 'chapter': 'Goodwill', 'text': 'capitalisation method wrong', 'type': 'concept',
             'status': 'open', 'next_due': '2026-12-24', 'created_local': '2026-12-20 10:00'}]}
        data['tables']['practice_answers'] = {'rows': [
            {'question_id': 'q7', 'file': '01_Accountancy/question_bank/02_Goodwill.md', 'subject': 'accounts',
             'correct': 0, 'at_local': '2026-12-22 18:00'},
            {'question_id': 'q8', 'file': '01_Accountancy/question_bank/02_Goodwill.md', 'subject': 'accounts',
             'correct': 1, 'at_local': '2026-12-22 18:05'}]}
        self.write('09_Study_Desk_Data/study_desk_export.json', json.dumps(data))
        out = self.mdv('--mistakes').stdout
        self.assertIn('2 logged, 2 still open.', out)
        self.assertIn('study-desk 1, practice 1', out)
        self.assertIn('Accountancy - Goodwill: 2 mistakes', out)
        self.assertIn('overdue since 2026-12-24', out)

    def test_fix_mistake_adds_one_check_a_week_later(self):
        self.mdv('--mistake', 'eco', 'concept', 'AD gap divided by multiplier', '--chapter', 'Income')
        self.assertIn('numbered 1 to 1', self.mdv('--fix-mistake', '2').stderr)
        r = self.mdv('--fix-mistake', '1', today='2026-12-28')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('Check again on 2027-01-04', r.stdout)
        text = self.read('00_Plan/MISTAKES.md')
        self.assertIn('- [x] 2026-12-25 | Economics | Income | concept | AD gap divided by multiplier |', text)
        self.assertIn('- [ ] 2026-12-28 | Economics | Income | concept | check again: AD gap divided by '
                      'multiplier | redo 2027-01-04', text)
        early = self.mdv('--mistakes', today='2027-01-01').stdout
        self.assertIn('1 logged, 0 still open.', early)  # the check is not a new mistake
        due = self.mdv('--mistakes', today='2027-01-04').stdout
        self.assertIn('Check again, without notes: AD gap divided by multiplier', due)
        r = self.mdv('--fix-mistake', '1', today='2027-01-04')
        self.assertIn('Fixed for good', r.stdout)
        self.assertEqual(self.read('00_Plan/MISTAKES.md').count('check again'), 1)

    def test_tick_chapter_needs_sparshs_words_and_one_match(self):
        before = self.read('00_Plan/02_STATUS.md')
        self.assertIn('--said is required', self.mdv('--tick-chapter', 'accounts', 'goodwill').stderr)
        self.assertIn('matches', self.mdv('--tick-chapter', 'accounts', 'e', '--said', 'done').stderr)
        self.assertIn('no Accountancy group matches', self.mdv('--tick-chapter', 'accounts', 'ratios',
                                                               '--said', 'done').stderr)
        self.assertEqual(self.read('00_Plan/02_STATUS.md'), before)
        r = self.mdv('--tick-chapter', 'accounts', 'goodwill', '--said', 'I finished Goodwill')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.read('00_Plan/02_STATUS.md'), before.replace('- [ ] Goodwill', '- [x] Goodwill'))
        self.assertIn('Sparsh said: "I finished Goodwill"', self.read('00_Plan/TICK_LOG.md'))
        self.assertIn('Already ticked', self.mdv('--tick-chapter', 'accounts', '2', '--said', 'x').stdout)
        self.mdv('--untick-chapter', 'accounts', '2', '--said', 'not really done')
        self.assertEqual(self.read('00_Plan/02_STATUS.md'), before)

    def test_agent_runs_pi_on_qwen4_with_the_brief_in_the_study_folder(self):
        r = self.mdv('--agent', '--dry-run', 'what next?')
        self.assertEqual(r.returncode, 0, r.stderr)
        run = json.loads(r.stdout)
        argv = run['argv']
        self.assertEqual(run['cwd'], self.study)
        self.assertEqual(argv[1:3], ['--model', 'qwen4'])
        brief = argv[argv.index('--append-system-prompt') + 1]
        self.assertTrue(brief.endswith('agent/STUDY_AGENT.md') and os.path.exists(brief))
        context = argv[6]
        self.assertIn('Accountancy: 1 of 4 ticked, finish by 04 Jan 2027, next group 2: Goodwill', context)
        self.assertIn('Study window today: All of Accountancy (Track A)', context)
        self.assertEqual(argv[-1], 'what next?')
        # a pretend pi records how it was started
        fake = os.path.join(self.home, 'fakepi')
        with open(fake, 'w') as f:
            f.write('#!/bin/sh\n{ pwd; printf "%s\\n" "$@"; command -v mdv; } > "$HOME/pi-args"\n')
        os.chmod(fake, 0o755)
        self.env['MDV_PI'] = fake
        r = self.mdv('--agent', '--print', 'hello')
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(self.home, 'pi-args')) as f:
            got = f.read().split('\n')
        self.assertEqual(got[0], self.study)
        self.assertIn('-p', got)
        self.assertIn('hello', got)
        self.assertTrue(got[-2].endswith('agent-bin/mdv'))  # the agent can call mdv
        backups = os.path.join(self.home, '.local/share/mdv-studio/backups')
        self.assertEqual(sorted(os.listdir(os.path.join(backups, os.listdir(backups)[0]))),
                         ['02_STATUS.md', '07_COMPLETION_PLAN.md'])

    def test_chapters_lists_without_changing_anything(self):
        before = self.read('00_Plan/02_STATUS.md')
        out = self.mdv('--chapters', 'accounts').stdout
        self.assertIn('Accountancy (accounts): 1 of 4 ticked', out)
        self.assertIn('  2. [ ] Goodwill', out)
        self.assertIn('Applied Maths (maths): 0 of 2 ticked', self.mdv('--chapters').stdout)
        self.assertEqual(self.read('00_Plan/02_STATUS.md'), before)
        self.assertFalse(os.path.exists(os.path.join(self.study, '00_Plan', 'TICK_LOG.md')))

    def test_agent_brief_keeps_the_rules(self):
        with open(os.path.join(os.path.dirname(MDV), 'agent', 'STUDY_AGENT.md'), encoding='utf-8') as f:
            self.assertIn('mdv --mistakes', f.read())
        with open(os.path.join(os.path.dirname(MDV), 'agent', 'STUDY_AGENT.md'), encoding='utf-8') as f:
            brief = f.read()
        for rule in ('--tick-chapter', '--said', 'tick_status', 'force: true', 'No emojis', '~/study-desk',
                     'mdv --chapters'):
            self.assertIn(rule, brief)
        self.assertNotIn('--said x', brief)  # listing must never go through a real tick
        self.assertFalse([c for c in brief if ord(c) >= 0x1F000], 'no emojis in the brief')


if __name__ == '__main__':
    unittest.main()
