import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import unfinished_leads as leads
import scout_pass


class SharedLeadTests(unittest.TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.rt = Path(t.name)
        lock = self.rt / '.scout.lock'
        lock.mkdir()
        (lock / 'owner.json').write_text('{"run_id":"unit"}')
        self.file = self.rt / leads.FILE
        self.file.write_text('{}')
        self.row = dict(company='Example', title='Technical Product Manager', first_seen='2026-01-01',
                        url='https://example.org/jobs/1', blocker='Details missing',
                        next_step='Verify employer text', sources=['email.json'])

    def test_repeated_id_merges_without_collapsing_distinct_openings(self):
        leads.update(self.rt, 'unit', {'local:1': self.row})
        rows = {'local:1': dict(self.row, sources=['web.json'], first_seen='2026-01-03', url=''),
                'local:2': dict(self.row, url='https://example.org/jobs/2')}
        saved = leads.update(self.rt, 'unit', rows)
        self.assertEqual(len(saved), 2)
        self.assertEqual(saved['local:1']['first_seen'], '2026-01-01')
        self.assertEqual(saved['local:1']['sources'], ['email.json', 'web.json'])
        self.assertEqual(saved['local:1']['url'], self.row['url'])
        self.assertEqual(leads.update(self.rt, 'unit', rows), saved)
        self.assertEqual(leads.update(self.rt, 'unit', closed={'local:1': 'review.json'}),
                         {'local:2': saved['local:2']})

    def test_invalid_handoff_or_wrong_lock_keeps_prior_rows(self):
        leads.update(self.rt, 'unit', {'signal:7': self.row})
        before = self.file.read_bytes()
        for owner, rows, closed in [('other', {}, {'signal:7': 'receipt'}),
                                    ('unit', {'bad': {}}, {}),
                                    ('unit', {}, {'signal:7': ''}),
                                    ('unit', {'signal:7': self.row}, {'signal:7': 'receipt'})]:
            with self.assertRaises(ValueError):
                leads.update(self.rt, owner, rows, closed)
            self.assertEqual(self.file.read_bytes(), before)
        self.file.write_text('{')
        with self.assertRaises(ValueError):
            leads.update(self.rt, 'unit', {'new': self.row})
        self.assertEqual(self.file.read_text(), '{')
        self.file.unlink()
        with self.assertRaises(FileNotFoundError):
            leads.update(self.rt, 'unit', {})
        self.assertFalse(self.file.exists())

    def test_ats_finalizer_keeps_peer_work_then_retires_only_its_settled_id(self):
        leads.update(self.rt, 'unit', {'linkedin:7': self.row})
        runtime = self.rt
        companies = [dict(name='Example', ats=[dict(provider='ashby', slug='example')])]
        settings = dict(titles=dict(include=['Product Manager'], exclude=[]), freshness_days=10)
        args = companies, settings, [], {'roles': []}
        p, _ = scout_pass.begin_pass(runtime, '2026-01-02', 'unit', *args)
        def fetch(url, body):
            return dict(ok=True, data=dict(jobs=[dict(id='1', title='Product Manager')]))
        scout_pass.collect_boards(runtime, 'unit', p, *args, fetcher=fetch)
        key = 'ashby:example:1'
        p = scout_pass.finish_pass(runtime, 'unit', p, {key: dict(outcome='pending', reason='Evidence: missing JD')})
        self.assertEqual(set(leads.read(runtime, 'unit')), {'linkedin:7', key})
        self.assertIn('missing JD', leads.read(runtime, 'unit')[key]['blocker'])
        with self.assertRaises(ValueError):
            leads.sync_ats(runtime, 'unit', dict(p, pending_scoring_ids=[]))
        p, _ = scout_pass.begin_pass(runtime, '2026-01-03', 'unit', *args)
        scout_pass.collect_boards(runtime, 'unit', p, *args, fetcher=fetch)
        scout_pass.finish_pass(runtime, 'unit', p, {key: dict(outcome='excluded', reason='Closed', policy_reference='Status')})
        self.assertEqual(set(leads.read(runtime, 'unit')), {'linkedin:7'})
