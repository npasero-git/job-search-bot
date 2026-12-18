import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from jd_check import check_pair


class DescriptionCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.brief = self.folder / 'Example.md'
        self.jd = self.folder / 'Example - Full JD.md'
        self.url = 'https://example.org/jobs/123'
        self.brief.write_text('[Full JD](<Example - Full JD.md>)')
        self.jd.write_text(f'# Role\n\n[Employer]({self.url})\n\nProse without lists.\n')

    def check(self):
        return check_pair(self.brief, self.jd, self.url)

    def test_prose_and_relocation(self):
        self.assertEqual(self.check(), [])
        moved = self.folder / 'Applied'
        moved.mkdir()
        self.jd = self.jd.rename(moved / self.jd.name)
        self.assertTrue(self.check())
        self.brief.write_text('[Full JD](Applied/Example%20-%20Full%20JD.md)')
        self.assertEqual(self.check(), [])

    def test_wrong_role_and_raw_link(self):
        self.brief.write_text('[Full JD](raw.json)\n[Other](<Example - Full JD.md>)')
        self.assertIn('Full JD label points elsewhere', self.check())
        self.brief.write_text('[Full JD](other.md)')
        self.assertTrue(self.check())
        self.brief.write_text('[Full JD](<Example - Full JD.md>)')
        self.jd.write_text(self.url + '4\nDifferent opening\n')
        self.assertTrue(self.check())

    def test_invalid_capture_only_warns(self):
        for text in ('', '{"content": "example"}', '<div class="body">', '&lt;p&gt;Text'):
            self.jd.write_text(text + '\n' + self.url if text else '')
            before = self.jd.read_bytes()
            self.assertTrue(self.check())
            self.assertEqual(before, self.jd.read_bytes())
        self.jd.unlink()
        self.assertTrue(self.check())
        self.assertFalse(self.jd.exists())
