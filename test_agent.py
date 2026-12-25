#!/usr/bin/env python3
"""The study agent (`mdv --agent` and the panel in `mdv --tui`) when Qwen is busy, away or silent.

The real pi runs here against a stand-in for the model, a small server in this file. Qwen, its gateway and
~/.pi/agent are never touched: home, study folder and pi's settings are pretend ones."""
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
# what pi's context add-on prints on every run, also when all is well
NOTICE = ('bili-plugin: legacy id lane bail - sid=1 - the request rides without host msgids - this request rides '
          'without host msgids')


def real_pi():
    """pi's own program file, not its launcher: started through that, pi makes a lock in ~/.pi/agent each time."""
    root = os.path.expanduser('~/.pi/agent/install')
    try:
        with open(os.path.join(root, 'current-version')) as f:
            p = os.path.join(root, 'releases', f.read().strip(), 'node_modules/.bin/pi')
        return p if os.access(p, os.X_OK) else None
    except OSError:
        return shutil.which('pi')


PI = real_pi()


class FakeModel:
    """An OpenAI-style server. `mode` says what it does with a question:
    answer; wait (says nothing until the mode changes: others are in line); 502 (the engine is paused);
    empty (an answer without a word); cut (the line breaks after two words); tool (runs `true`, then 502)."""

    def __init__(self, mode='answer'):
        self.mode, self.seen = mode, []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['content-length'])))
                fake.seen.append(body)
                while fake.mode == 'wait':
                    time.sleep(0.05)
                after_tool = body['messages'][-1]['role'] == 'tool'
                if fake.mode == '502' or (fake.mode == 'tool' and after_tool):
                    self.send_response(502)
                    self.send_header('content-length', '0')
                    return self.end_headers()
                self.send_response(200)
                self.send_header('content-type', 'text/event-stream')
                self.end_headers()
                if fake.mode == 'tool':
                    call = {'index': 0, 'id': 'c1', 'type': 'function',
                            'function': {'name': 'bash', 'arguments': '{"command": "true"}'}}
                    self.say([{'role': 'assistant', 'tool_calls': [call]}], 'tool_calls')
                elif fake.mode == 'cut':
                    self.say([{'content': 'half '}, {'content': 'words'}], None)
                else:
                    self.say([{'content': '' if fake.mode == 'empty' else 'Hello from the stand-in.'}], 'stop')

            def say(self, deltas, finish):
                parts = [{'delta': d, 'finish_reason': None} for d in deltas]
                if finish:
                    parts.append({'delta': {}, 'finish_reason': finish})
                try:
                    for part in parts:
                        d = {'id': 'f', 'object': 'chat.completion.chunk', 'created': 1, 'model': 'qwen4',
                             'choices': [{'index': 0, **part}]}
                        self.wfile.write(b'data: ' + json.dumps(d).encode() + b'\n\n')
                    if finish:
                        self.wfile.write(b'data: [DONE]\n\n')
                except OSError:
                    pass  # pi has gone

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self):
        self.mode = '502'  # lets go of a question that still waits
        self.server.shutdown()
        self.server.server_close()


@unittest.skipUnless(PI, 'pi is not installed')
class Pretend(unittest.TestCase):
    """A pretend home with pi's settings for the stand-in, a study folder, and mdv loaded there."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.home = os.path.realpath(tmp.name)
        self.study = os.path.join(self.home, 'study')
        self.rundir = os.path.join(self.home, 'run')
        self.agent = os.path.join(self.home, '.pi/agent')
        for d in (os.path.join(self.study, '00_Plan'), os.path.join(self.study, '09_Study_Desk_Data'),
                  os.path.join(self.rundir, 'orch-live'), os.path.join(self.agent, 'extensions')):
            os.makedirs(d)
        self.write(os.path.join(self.study, '00_Plan/02_STATUS.md'), '# Status\n\n## Accountancy\n\n- [ ] Goodwill\n')
        self.model = FakeModel()
        self.addCleanup(self.model.close)
        self.settings(self.agent, self.model.port)
        self.write(os.path.join(self.agent, 'extensions/add-ons.ts'), f"""export default function (pi: any) {{
            console.error({json.dumps(NOTICE)});
            pi.registerTool({{ name: "ask_user", label: "Ask", description: "a form", parameters: {{ type: "object", properties: {{}} }},
                execute: async () => {{ throw new Error("Ask requires interactive mode"); }} }});
        }}""")
        keep = {k: v for k, v in os.environ.items() if not k.startswith(('PI_', 'MDV_', 'BILI_', 'ORCH_', 'XDG_'))}
        self.env = {**keep, 'HOME': self.home, 'MDV_STUDY': self.study, 'MDV_PI': PI, 'XDG_RUNTIME_DIR': self.rundir,
                    'MDV_SRS': os.path.join(self.home, 'srs.json'), 'ORCH_TURN': os.path.join(self.rundir, 'turn.lock'),
                    'TERM': 'xterm-256color', 'TMUX_TMPDIR': self.home, 'PI_OFFLINE': '1'}
        p = mock.patch.dict(os.environ, self.env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        loader = importlib.machinery.SourceFileLoader('tui_for_agent', os.path.join(HERE, 'tui.py'))
        self.tui = importlib.util.module_from_spec(importlib.util.spec_from_loader('tui_for_agent', loader))
        loader.exec_module(self.tui)
        self.panel = self.tui.AGENT
        self.addCleanup(self.panel.stop)

    def write(self, path, text):
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)

    def settings(self, folder, port):
        """A pi folder that knows only the stand-in. Its retries are quick."""
        os.makedirs(folder, exist_ok=True)
        model = {'id': 'qwen4', 'name': 'stand-in', 'contextWindow': 100000, 'maxTokens': 1000}
        self.write(os.path.join(folder, 'models.json'), json.dumps({'providers': {'forge': {
            'baseUrl': f'http://127.0.0.1:{port}/v1', 'api': 'openai-completions', 'apiKey': 'x', 'models': [model]}}}))
        self.write(os.path.join(folder, 'settings.json'), json.dumps({
            'defaultProvider': 'forge', 'defaultModel': 'qwen4', 'retry': {'baseDelayMs': 150}}))

    def until(self, cond, what, limit=30):
        end = time.time() + limit
        while not cond():
            self.panel.drain()
            self.assertLess(time.time(), end, f'{what}; panel: {self.panel.log}; doing: {self.panel.doing}')
            time.sleep(0.02)

    def ask(self, question='what now?'):
        self.assertIsNone(self.panel.ask(question, 'Study', []))


class Panel(Pretend):
    def test_others_in_line_it_waits_for_minutes_and_says_why(self):
        self.model.mode = 'wait'
        self.write(os.path.join(self.rundir, 'orch-live', f'{os.getpid()}.json'),
                   json.dumps({'who': 'My Qwen in ~/study', 'kind': 'tool', 'at': 0}))
        self.write(os.path.join(self.rundir, 'turn.lock'), json.dumps({'pid': 2 ** 22 + 1}))  # a program that is gone
        self.write(os.path.join(self.rundir, 'turn.lock.2'), json.dumps({'pid': os.getpid()}))
        self.ask()
        self.panel.started -= 30  # as if pi had needed half a minute to start
        self.assertIn('still starting', self.panel.note())
        self.until(lambda: self.model.seen and self.panel.doing == 'waiting', 'the question reached the model')
        self.assertEqual(self.panel.note(), '')  # a short wait is not worth a word
        self.panel.since -= 95  # as if a minute and a half had passed
        self.assertIn('No words yet after 95 s. All chats share one Qwen, and My Qwen in ~/study is asking too.',
                      self.panel.note())
        self.panel.drain()
        self.assertTrue(self.panel.busy())
        self.assertIn('waits in the input line', self.panel.ask('another one', 'Study', []))
        self.model.mode = 'answer'
        self.until(lambda: not self.panel.busy(), 'the answer')
        self.assertEqual(self.panel.log, [['you', 'what now?'], ['ai', 'Hello from the stand-in.']])
        self.assertEqual((self.panel.kept, len(self.model.seen)), ('', 1))

    def test_a_paused_engine_is_named_and_the_question_is_kept(self):
        self.model.mode = '502'
        self.ask()
        self.until(lambda: self.panel.doing == 'retrying', 'pi tries again')
        self.assertIn('Qwen is away: its engine is paused or starting again. (pi says: 502', self.panel.note())
        self.until(lambda: not self.panel.busy(), 'pi gives up')
        self.assertEqual(self.panel.log[0], ['you', 'what now?'])
        self.assertEqual(self.panel.log[1][0], 'err')
        self.assertIn('Qwen is away: its engine is paused', self.panel.log[1][1])
        self.assertNotIn('bili', str(self.panel.log))
        for typed, now in ((True, ''), (False, 'what now?')):  # never under your fingers
            state = {'input': '', 'typing': typed}
            self.tui.offer_again(state)
            self.assertEqual(state['input'], now)

    def test_no_gateway_is_named(self):
        self.model.server.server_close()
        self.ask()
        self.until(lambda: not self.panel.busy(), 'pi gives up')
        self.assertIn('the gateway) is not running', self.panel.log[-1][1])
        self.assertEqual(self.panel.kept, 'what now?')

    def test_a_silent_answer_and_half_an_answer(self):
        self.model.mode = 'empty'
        self.ask()
        self.until(lambda: not self.panel.busy(), 'the empty answer')
        self.assertEqual(self.panel.log[-1], ['err', 'Qwen ended without an answer.'])
        self.model.mode = 'cut'
        self.ask('again')
        self.until(lambda: not self.panel.busy(), 'pi gives up')
        self.assertEqual(self.panel.log[-2], ['ai', 'half words'])  # once, not once for every try
        self.assertIn('The answer broke off', self.panel.log[-1][1])

    def test_after_a_command_it_is_asked_to_go_on(self):
        self.model.mode = 'tool'
        self.ask('log 50 minutes of Economics')
        self.until(lambda: not self.panel.busy(), 'pi gives up')
        self.assertEqual(self.panel.log[1], ['tool', 'bash: true'])
        self.assertIn('ask it to go on, not the same question again', self.panel.log[2][1])
        self.assertEqual(self.panel.kept, '')  # the same words could log the minutes twice

    def test_stopped_before_the_first_word_keeps_the_question(self):
        self.model.mode = 'wait'
        self.ask()
        self.until(lambda: self.model.seen, 'the question reached the model')
        self.panel.stop()
        self.assertEqual((self.panel.kept, self.panel.log), ('what now?', [['you', 'what now?'], ['info', 'Stopped.']]))

    def test_started_from_inside_another_pi_chat(self):
        other = FakeModel()
        self.addCleanup(other.close)
        self.settings(os.path.join(self.home, 'other'), other.port)
        with mock.patch.dict(os.environ, {'PI_CODING_AGENT': 'true', 'PI_CODING_AGENT_DIR': os.path.join(self.home, 'other'),
                                          'PI_CODING_AGENT_SESSION_DIR': '/nowhere'}):
            self.ask()
        self.until(lambda: not self.panel.busy(), 'the answer')
        self.assertEqual((self.panel.log[-1][1], len(other.seen)), ('Hello from the stand-in.', 0))
        tools = [t['function']['name'] for t in self.model.seen[0]['tools']]
        self.assertIn('bash', tools)
        self.assertNotIn('ask_user', tools)  # nobody can fill in its form here

    def test_the_add_ons_wait_as_long_as_pi(self):
        env = self.tui.mdv.agent_env(one_question=True)
        self.assertEqual((env['BILI_UPSTREAM_TIMEOUT_MS'], env['PI_MEMORY_EXIT_SUMMARY']), ('3600000', '0'))
        self.assertNotIn('PI_MEMORY_EXIT_SUMMARY', self.tui.mdv.agent_env())

    @unittest.skipUnless(shutil.which('tmux'), 'tmux is not installed')
    def test_questions_are_kept_on_the_screen(self):
        tmux = ['tmux', '-L', f'mdv-test-{os.getpid()}', '-f', '/dev/null']
        self.addCleanup(subprocess.run, tmux + ['kill-server'], capture_output=True)
        subprocess.run(tmux + ['new-session', '-d', '-x', '110', '-y', '30', sys.executable, os.path.join(HERE, 'mdv'),
                               '--tui'], check=True)

        def screen():
            out = subprocess.run(tmux + ['capture-pane', '-p'], capture_output=True, text=True).stdout
            return ' '.join(part for row in out.splitlines() for part in row.split('│')[-1].split())

        def shows(words):
            self.until(lambda: words in screen(), f'{words!r} on the screen: {screen()}')

        def keys(*k):
            subprocess.run(tmux + ['send-keys', *k], check=True)
        self.model.mode = '502'
        shows('q quit')
        keys('a')
        shows('i or Enter to ask a question')
        keys('i', 'w', 'h', 'y', '?', 'Enter')
        shows('Qwen is away')
        shows('Your question is kept: Enter opens it, Enter again sends it.')
        shows('kept: why?')
        self.model.mode = 'wait'
        keys('Enter', 'Enter')
        shows('waiting... (K stops)')
        keys('i', 'n', 'e', 'x', 't', 'Enter')  # too early: it is refused, and kept
        shows('kept: next')
        self.model.mode = 'answer'
        shows('Hello from the stand-in.')
        shows('kept: next')


class Print(Pretend):
    """mdv --agent --print"""

    def print_mode(self, limit=None):
        p = subprocess.Popen([sys.executable, os.path.join(HERE, 'mdv'), '--agent', '--print', 'hi'],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if limit:
            self.until(lambda: self.model.seen, 'the question reached the model')
            p.send_signal(signal.SIGTERM)  # what `timeout 120 mdv ...` does
        out, err = p.communicate(timeout=30)
        return p.returncode, out, err

    def test_print_gives_the_answer_and_nothing_else(self):
        self.assertEqual(self.print_mode(), (0, 'Hello from the stand-in.\n', ''))

    def test_print_ended_by_a_time_limit_says_that_it_stood_in_line(self):
        self.model.mode = 'wait'
        code, out, err = self.print_mode(limit=True)
        self.assertEqual((code, out), (143, ''))
        self.assertIn('without an answer. All chats share one Qwen', err)
        self.assertNotIn('bili', err)

    def test_print_says_why_there_is_no_answer(self):
        self.model.mode = '502'
        code, out, err = self.print_mode()
        self.assertEqual((code, out), (1, ''))
        self.assertIn('mdv: Qwen is away: its engine is paused or starting again.', err)
        self.assertNotIn('bili', err)

    def pretend_pi(self, code, speed=1):
        """print_agent with a small program in place of pi, on a clock that runs faster."""
        real, out, err = time.time, io.TextIOWrapper(io.BytesIO()), io.StringIO()
        for n in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            self.addCleanup(signal.signal, n, signal.getsignal(n))
        with mock.patch.object(self.tui.mdv.time, 'time', lambda: real() * speed), \
                mock.patch.object(sys, 'stdout', out), mock.patch.object(sys, 'stderr', err):
            code = self.tui.mdv.print_agent([sys.executable, '-c', code], dict(os.environ))
        return code, out.buffer.getvalue().decode(), err.getvalue()

    def test_print_tells_every_minute_that_it_still_waits(self):
        code, out, err = self.pretend_pi('import time; time.sleep(2.5); print("hi")', speed=60)
        self.assertEqual((code, out), (0, 'hi\n'))
        self.assertIn('mdv: No words yet after 60 s. All chats share one Qwen, and it may be busy with another one. '
                      'Still waiting.\n', err)

    def test_print_does_not_hide_a_silent_end(self):
        self.assertEqual(self.pretend_pi('pass'), (0, '', 'mdv: Qwen ended without an answer. Ask again.\n'))


if __name__ == '__main__':
    unittest.main()
