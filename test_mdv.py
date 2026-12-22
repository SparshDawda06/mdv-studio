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


if __name__ == '__main__':
    unittest.main()
