import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import scout_recovery as recovery
import scout_pass
from ats_fetch import save_response
from scout_io import atomic_json

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / '.scout.lock').mkdir()
        (self.root / 'unfinished-leads.json').write_text('{}')
        (self.root / '.scout.lock/owner.json').write_text('{"owner_id":"test-owner"}')
        self.config = {'provider': 'greenhouse', 'slug': 'example'}

    def test_discovery_skips_browser_routes_and_keeps_direct_sources(self):
        browser = dict(provider='custom', fetch_method='browser', type='rendered_search',
                       endpoint='https://example.org/jobs', note='Legacy route')
        feed = dict(provider='custom', fetch_method='GET', type='sitemap_jobposting')
        companies = [dict(name='Mixed', ats=[browser, feed, self.config]),
                     dict(name='Browser only', ats=[browser]), dict(name='Direct', ats=[self.config])]
        ordered = [(c['name'], route) for c, route in scout_pass.connections(companies, '2026-01-01', {})]
        self.assertEqual(ordered, [('Mixed', feed), ('Mixed', self.config), ('Direct', self.config)])
        self.assertEqual(companies[0]['ats'], [browser, feed, self.config])

    def test_repairs_cannot_add_browser_routes(self):
        catalog = self.root / 'companies.json'
        original = json.dumps([dict(name='Example', ats=[self.config])])
        catalog.write_text(original)
        browser = dict(provider='custom', fetch_method='browser',
                       endpoint='https://example.org/jobs', note='Requires rendering')
        with self.assertRaisesRegex(ValueError, 'browser'):
            scout_pass.save_connection(self.root, 'test-owner', '2026-01-01',
                                       'Example', browser, 'test evidence', settings={})
        self.assertEqual(catalog.read_text(), original)

    def test_source_handoff_survives_failed_save_and_checks_exact_readback(self):
        day = '2026-01-01'
        catalog = self.root / 'companies.json'
        catalog.write_text(json.dumps([dict(name='Example', ats=[], search_mode='full')]))
        action = dict(id='test-add', action='add_ats_source', company='Example', status='verified',
                      target_skill='ats', ats_config=self.config, created_on=day, expires_on='2026-01-08')
        def save():
            return scout_pass.save_connection(self.root, 'test-owner', day, 'Example',
                                              self.config, 'verified fixture', settings={})
        def confirm(item, when=day):
            return scout_pass.consume_source_add(self.root, 'test-owner', when, item, {})
        with patch('scout_pass.os.replace', side_effect=OSError('write interrupted')):
            with self.assertRaises(OSError):
                save()
        with self.assertRaises(ValueError):
            confirm(action)
        self.assertEqual(action['status'], 'verified')
        self.assertEqual(save(), 'appended')
        self.assertEqual(save(), 'existing_config_reverified')
        for bad in (dict(action, company='Other'), dict(action, status='ignored'),
                    dict(action, ats_config=dict(self.config, slug='different'))):
            with self.assertRaises(ValueError):
                confirm(bad)
        with self.assertRaises(ValueError):
            confirm(action, '2026-01-09')
        result = confirm(action, '2026-01-02')
        self.assertEqual((result['status'], result['consumed_on']), ('consumed', '2026-01-02'))
        self.assertEqual(result['expires_on'], action['expires_on'])
        self.assertEqual(len(json.loads(catalog.read_text())[0]['ats']), 1)

    def test_verified_add_preserves_deliberate_search_restrictions(self):
        catalog = self.root / 'companies.json'
        for mode in ('signal_only', 'manual_watch', 'dormant', 'blocked', 'paused'):
            original = json.dumps([dict(name='Example', search_mode=mode, ats=[])])
            catalog.write_text(original)
            with self.assertRaises(ValueError):
                scout_pass.save_connection(self.root, 'test-owner', '2026-01-01',
                                           'Example', self.config, 'verified fixture', settings={})
            self.assertEqual(catalog.read_text(), original)

    def test_empty_starter_sources_can_accept_verified_connections(self):
        path = Path(__file__).resolve().parents[1] / 'config/companies.example.json'
        companies = json.loads(path.read_text())
        empty = [c for c in companies if not c['ats']]
        self.assertTrue(empty)
        self.assertTrue(all(c['search_mode'] == 'full' for c in empty))
        self.assertFalse(list(scout_pass.connections(empty, '2026-01-01', {})))
        (self.root / 'companies.json').write_text(json.dumps(empty))
        result = scout_pass.save_connection(self.root, 'test-owner', '2026-01-01',
                                             empty[0]['name'], self.config, 'verified fixture', settings={})
        self.assertEqual(result, 'appended')

    def candidate(self, req, day='2026-01-01', partial=False):
        source = save_response(self.root / 'evidence', day, self.config, {'url': 'https://example.org/board?content=true'},
            {'jobs': [{'id': req, 'content': '<h2>Responsibilities</h2><p>Own the example product.</p><h2>Qualifications</h2><p>Product experience.</p>'}]})
        row = {'source_id': 'greenhouse:example:'+str(req), 'title': 'Example Product Manager',
               'config': self.config, 'evidence': source, 'date': 'Posted Yesterday',
               'listing_url': 'https://example.org/jobs/'+str(req)}
        if partial: row['full_jd'] = False
        return row

    def checkpoint(self, day, rows):
        p = {'run_date': day, 'candidates': rows, 'pending_scoring_ids': [x['source_id'] for x in rows],
             'scored_candidates': [], 'errors': [], 'last_pass_completed': 'lever'}
        (self.root/f'run-{day}-ats-progress.json').write_text(json.dumps(p)); return p

    def test_workday_rotates_after_a_fully_attempted_throttled_board(self):
        from unittest.mock import patch
        import ats_fetch as api
        company = {'name': 'Sample', 'category': 'software'}
        board = dict(provider='workday', tenant='sample', site='jobs', host='sample.example.org')
        settings = dict(workday_queries=['Analyst', 'Researcher', 'Planner'])
        previous, starts = None, []
        def fetch(url, body):
            query = body['searchText']
            if not calls:
                starts.append(query)
            calls.append(query)
            if query == starts[-1]:
                return dict(ok=True, data=dict(total=1, jobPostings=[
                    dict(title='Sample', externalPath='/job/Role_ID1')]))
            return dict(ok=False, error='http_429', status='429', retry_after='60')
        with patch('time.time', return_value=100) as now:
            for _ in range(6):
                current, calls = None, []
                for _ in range(6):
                    current = api.workday_company(company, board, fetcher=fetch,
                        settings=settings, prior=current, previous=previous)
                    now.return_value += 61
                    if all(v['attempt_finished'] for v in current['variants'].values()):
                        break
                self.assertCountEqual(calls, current['variants'].keys())
                self.assertFalse(current['complete'])
                previous = current
        self.assertEqual(set(starts), set(previous['variants']))

    def test_workday_untouched_searches_still_go_first_after_a_cooldown(self):
        import ats_fetch as api
        company = {'name': 'Sample', 'category': 'software'}
        board = dict(provider='workday', tenant='sample', site='jobs', host='sample.example.org')
        settings = dict(workday_queries=['Analyst', 'Researcher', 'Planner'])
        previous = api.workday_company(company, board, settings=settings, fetcher=lambda *_:
            dict(ok=False, status=429, retry_after='90'))
        queries = list(previous['variants'])
        calls = []
        def healthy(url, body):
            calls.append(body['searchText'])
            return dict(ok=True, data=dict(total=1, jobPostings=[
                dict(title='Sample', externalPath='/job/Role_ID1')]))
        result = api.workday_company(company, board, settings=settings, previous=previous, fetcher=healthy)
        self.assertTrue(result['complete'])
        self.assertEqual(calls, queries[1:] + queries[:1])
        calls.clear()
        api.workday_company(company, board, settings=settings, previous=result, fetcher=healthy)
        self.assertEqual(calls, queries)

    def test_ready_carry_and_healthy_board_survive_failure_and_custom_work(self):
        # One real pass through the supported entry points. No network or model.
        from ats_fetch import source_key
        old = self.candidate(17)
        self.checkpoint('2026-01-01', [old])
        custom = dict(provider='custom', endpoint='https://example.org/jobs')
        companies = [dict(name='First', ats=[self.config]),
                     dict(name='Next', ats=[dict(provider='ashby', slug='next')]),
                     dict(name='Last', ats=[custom])]
        settings = dict(titles=dict(include=['Product Manager'], exclude=[]), freshness_days=10)
        args = companies, settings, [], {'roles': []}
        p, plan = scout_pass.begin_pass(self.root, '2026-01-02', 'test-owner', *args)
        self.assertEqual(plan['carried_ready_ids'], [old['source_id']])
        calls = []

        def fetch(url, body):
            calls.append(url)
            if 'greenhouse' in url:
                return dict(ok=False, status='403', error='http_403')
            return dict(ok=True, data=dict(jobs=[dict(id='fresh', title='Product Manager',
                        descriptionPlain='Own the product. Product experience required.')]))

        remaining = scout_pass.collect_boards(self.root, 'test-owner', p, *args, fetcher=fetch)
        self.assertEqual(remaining, ['Last|' + source_key(custom)])
        self.assertEqual(len(calls), 2)
        p, plan = scout_pass.begin_pass(self.root, '2026-01-02', 'test-owner', *args)
        ids = [item['source_id'] for item in plan['ready']]
        self.assertEqual(ids, [old['source_id'], 'ashby:next:fresh'])
        scores = self.root/'fixture-scores.json'
        scores.write_text(json.dumps([dict(source_id=s, score=75) for s in ids]))
        outcomes = {s: dict(outcome='evaluated', reason='Fixture', score=75,
                            evidence_path=str(scores)) for s in ids}
        with self.assertRaisesRegex(ValueError, 'unfinished'):
            scout_pass.finish_pass(self.root, 'test-owner', p, outcomes)
        p['provider_results'].append(dict(company='Last', provider='custom',
            source_key=source_key(custom), attempted=True, complete=True, raw_jobs=0))
        result = scout_pass.finish_pass(self.root, 'test-owner', p, outcomes)
        self.assertEqual(result['pending_scoring_ids'], [])
        self.assertEqual(result['recovery_counts']['evaluated'], 1)
        self.assertEqual(scout_pass.remaining(result), [])
        self.assertTrue(result['partial'])  # First board is still unavailable.
        self.assertFalse(recovery.load_progress(self.root, '2026-01-03')['pending_scoring_ids'])

    def test_transport_errors_are_specific_and_do_not_copy_stderr(self):
        import ats_fetch as ats
        with patch.object(ats.subprocess, 'run') as run:
            run.return_value.stdout = '\n000'
            run.return_value.stderr = 'private details'
            for code, error in [(6, 'curl_6_dns'), (7, 'curl_7_connect'), (28, 'curl_28_timeout'), (60, 'curl_60')]:
                run.return_value.returncode = code
                result = ats.fetch('https://example.org/jobs')
                self.assertEqual(result['error'], error)
                self.assertNotIn('private details', str(result))

    def test_full_pass_continues_and_recovers_only_confirmed_transport(self):
        wd = dict(provider='workday', host='example.org', tenant='one', site='careers')
        companies = [dict(name='One', ats=[wd]), dict(name='Two', ats=[self.config]),
                     dict(name='Three', ats=[dict(provider='ashby', slug='three')])]
        settings = dict(titles=dict(include=['Product Manager'], exclude=[]), freshness_days=10,
                        workday_queries=['Product Manager', 'Product Management'])
        args = companies, settings, [], {'roles': []}
        day = '2026-01-03'
        p, _ = scout_pass.begin_pass(self.root, day, 'test-owner', *args)
        calls = []
        def first(url, body):
            calls.append(url)
            if body:
                return dict(ok=False, error='curl_6_dns')
            if 'greenhouse' in url:
                return dict(ok=False, status='403', error='http_403')
            return dict(ok=True, data=dict(jobs=[dict(id='new', title='Product Manager')]))
        self.assertEqual(scout_pass.collect_boards(self.root, 'test-owner', p, *args, fetcher=first), [])
        self.assertEqual(len(calls), 3)
        self.assertEqual(p['pending_scoring_ids'], ['ashby:three:new'])
        self.assertFalse(p['provider_results'][0]['complete'])
        self.assertEqual(len(scout_pass.transport_failures(p)), 1)
        p, _ = scout_pass.begin_pass(self.root, day, 'test-owner', *args)
        def restored(url, body):
            self.assertTrue(body)
            return dict(ok=True, data=dict(total=1, jobPostings=[
                dict(title='Product Manager', externalPath='/jobs/PM_JR1')]))
        scout_pass.collect_boards(self.root, 'test-owner', p, *args,
                                  recovered=p['expected_sources'], fetcher=restored)
        self.assertTrue(p['provider_results'][0]['complete'])
        self.assertEqual(p['provider_results'][1]['reason'], 'http_403')
        self.assertEqual(len(p['provider_results']), 3)
        self.assertEqual(len(p['pending_scoring_ids']), 2)
        self.assertFalse(scout_pass.transport_failures(p))

    def test_repeated_dns_does_not_invent_attempts_or_stop_other_hosts(self):
        cs = [dict(name=str(i), ats=[dict(self.config, slug=str(i))]) for i in range(3)]
        cs.append(dict(name='Other', ats=[dict(provider='lever', slug='other')]))
        settings = dict(titles=dict(include=['Product Manager'], exclude=[]), freshness_days=10)
        args = cs, settings, [], {'roles': []}
        p, _ = scout_pass.begin_pass(self.root, '2026-01-03', 'test-owner', *args)
        def fail(url, body):
            return dict(ok=True, data=[]) if 'lever' in url else dict(ok=False, error='curl_6_dns')
        missed = scout_pass.collect_boards(self.root, 'test-owner', p, *args, fetcher=fail)
        self.assertEqual(missed, [p['expected_sources'][2]])
        self.assertEqual([r['company'] for r in p['provider_results']], ['0', 'Other', '1'])
        self.assertTrue(p['provider_results'][1]['complete'])
        with self.assertRaises(ValueError):
            scout_pass.finish_pass(self.root, 'test-owner', p, {})
        blocked = scout_pass.transport_failures(p)
        scout_pass.collect_boards(self.root, 'test-owner', p, *args, recovered=blocked, fetcher=fail)
        self.assertEqual(len(p['provider_results']), 3)
        self.assertFalse(scout_pass.transport_failures(p))
        scout_pass.collect_boards(self.root, 'test-owner', p, *args, recovered=blocked,
                                  fetcher=lambda *_: dict(ok=True, data=dict(jobs=[])))
        self.assertEqual(len(p['provider_results']), 4)
        self.assertTrue(scout_pass.finish_pass(self.root, 'test-owner', p, {})['partial'])

    def test_temporary_dns_does_not_hide_healthy_boards_on_same_host(self):
        companies = [dict(name=str(i), ats=[dict(self.config, slug=str(i))]) for i in range(3)]
        args = companies, dict(titles=dict(include=['Product Manager'], exclude=[]), freshness_days=10), [], {'roles': []}
        p, _ = scout_pass.begin_pass(self.root, '2026-01-03', 'test-owner', *args)
        def fetch(url, body):
            if '/0/jobs' in url:
                return dict(ok=False, error='curl_6_dns')
            return dict(ok=True, data=dict(jobs=[dict(id=1, title='Product Manager')]))
        self.assertEqual(scout_pass.collect_boards(self.root, 'test-owner', p, *args, fetcher=fetch), [])
        self.assertEqual(p['pending_scoring_ids'], ['greenhouse:1:1', 'greenhouse:2:1'])

    def test_detail_error_cannot_waive_due_workday_searches(self):
        wd = dict(provider='workday', host='example.org', tenant='one', site='jobs')
        settings = dict(titles=dict(include=['Product Manager', 'Product Management'], exclude=[]))
        args = [dict(name='One', ats=[wd])], settings, [], {'roles': []}
        p, _ = scout_pass.begin_pass(self.root, '2026-01-03', 'test-owner', *args)
        calls = []
        def fetch(url, body):
            calls.append(body['searchText'])
            if len(calls) == 1:
                return dict(ok=False, status=429, retry_after='90')
            return dict(ok=True, data=dict(total=1, jobPostings=[dict(title='Other', externalPath='/jobs/Other_1')]))
        with patch('scout_pass.time.time', return_value=100):
            scout_pass.collect_boards(self.root, 'test-owner', p, *args, fetcher=fetch)
            self.assertEqual(len(calls), 1)
            self.assertFalse(scout_pass.deferred_due(p))
            self.assertTrue(scout_pass.finish_pass(self.root, 'test-owner', p, {})['partial'])
        with patch('scout_pass.time.time', return_value=191):
            key, = scout_pass.deferred_due(p)
            with self.assertRaisesRegex(ValueError, 'collect_boards'):
                scout_pass.finish_pass(self.root, 'test-owner', p, {}, blocker='One detail 429',
                                       deferred_stops={'other': 'stop'})
            stops = {key: 'Service suspended all searches'}
            scout_pass.collect_boards(self.root, 'test-owner', p, *args, fetcher=fetch, deferred_stops=stops)
            self.assertEqual(len(calls), 1)
            result = scout_pass.finish_pass(self.root, 'test-owner', p, {}, deferred_stops=stops)
            self.assertTrue(result['partial'])
            self.assertIn(key, str(result['notes']))
            scout_pass.collect_boards(self.root, 'test-owner', p, *args, fetcher=fetch)
            self.assertEqual(set(calls), set(p['provider_results'][0]['variants']))
            self.assertEqual(len(calls), len(set(calls)))
            self.assertFalse(scout_pass.deferred_due(p))
            self.assertTrue(scout_pass.finish_pass(self.root, 'test-owner', p, {})['partial'])

    def test_empty_board_dispute_is_route_specific(self):
        action = dict(company='One', id='fix', status='retry', action='resolve_first_party_source',
                      source_signal='ats_error', source_url='https://jobs.lever.co/old/')
        queue = self.root / 'DISCOVERY-ACTIONS.json'
        actions = [action, dict(action, source_key='other', company='Two'),
                   dict(action, status='resolved', company='Two'), dict(action, company='Two', expires_on='2026-01-01')]
        queue.write_text(json.dumps(dict(version=1, actions=actions)))
        cfg = dict(provider='lever', slug='old')
        args = [dict(name='One', ats=[cfg, dict(cfg, slug='new')]), dict(name='Two', ats=[cfg])], {}, [], {'roles': []}
        p, _ = scout_pass.begin_pass(self.root, '2026-01-03', 'test-owner', *args)
        scout_pass.collect_boards(self.root, 'test-owner', p, *args, fetcher=lambda *_: dict(ok=True, data=[]))
        disputed, replacement, other = p['provider_results']
        self.assertEqual(disputed['repair_id'], 'fix')
        self.assertFalse(disputed['complete'])
        self.assertTrue(replacement['complete'] and other['complete'])
        self.assertEqual(len(list(scout_pass.repair_targets(self.root, p))), 1)
        known = [dict(action, source_key=replacement['source_key'])]
        nonempty = dict(replacement, raw_jobs=1)
        scout_pass.check_empty(nonempty, known)
        self.assertTrue(nonempty['complete'])
        replacement['empty_verified'] = True  # An earlier verification cannot settle a new dispute.
        scout_pass.check_empty(replacement, known)
        self.assertFalse(replacement['complete'])
        disputed.update(complete=True, reason=None)
        self.assertFalse(scout_pass.finish_pass(self.root, 'test-owner', p, {})['provider_results'][0]['complete'])

    def test_individual_alerts_survive_aggregate_and_reopening(self):
        signals = {'linkedin:1': '2026-01-01', 'linkedin:2': '2026-01-01', 'linkedin:3': '2026-01-02'}
        def save(day, rows):
            (self.root/f'run-2026-01-{day}-web-discovery.json').write_text(json.dumps(dict(signal_outcomes=rows)))
        saved = dict(signal_id='linkedin:1', outcome='duplicate', evidence='Exact requisition', resolved=True)
        save('01', [saved, dict(linkedin_id='2', outcome='stale other role, unconfirmed'),
                    dict(saved, signal_id='linkedin:3')])
        save('02', [dict(linkedin_ids='3 alerts', outcome='all done')])
        past = recovery.signal_history(self.root, '2026-01-02', signals)
        self.assertEqual(set(past), {'linkedin:1', 'linkedin:2'})
        self.assertNotIn('resolved', past['linkedin:2'])
        self.assertEqual(recovery.signal_gaps(signals, list(past.values())), ['linkedin:2', 'linkedin:3'])
        rows = [dict(saved, signal_id=k, resolved=False, outcome='unresolved', evidence='Conflicting IDs')
                for k in signals]
        save('03', rows)
        self.assertFalse(recovery.signal_history(self.root, '2026-01-03', signals)['linkedin:1']['resolved'])
        self.assertFalse(recovery.signal_gaps(signals, rows))
        self.assertEqual(recovery.signal_gaps(signals, rows+[dict(saved, evidence='')]), ['linkedin:1'])

    def test_workday_recovery_reuses_pages_and_resumes_failed_offset(self):
        wd = dict(provider='workday', host='example.org', tenant='one', site='careers',
                  pagination_max_pages=2, division_query='division')
        settings = dict(titles=dict(include=['Product Manager'], exclude=[]), freshness_days=10)
        args = [dict(name='One', ats=[wd])], settings, [], {'roles': []}
        p, _ = scout_pass.begin_pass(self.root, '2026-01-03', 'test-owner', *args)
        jobs = [dict(title='Product Manager', externalPath=f'/jobs/PM_JR{i}') for i in range(21)]
        calls = []
        def fetch(url, body):
            calls.append(body['offset'])
            if len(calls) == 2:
                return dict(ok=False, error='curl_7_connect')
            batch = jobs[body['offset']:body['offset']+20]
            return dict(ok=True, data=dict(total=21, jobPostings=batch))
        scout_pass.collect_boards(self.root, 'test-owner', p, *args, fetcher=fetch)
        self.assertEqual(len(p['pending_scoring_ids']), 20)
        p, _ = scout_pass.begin_pass(self.root, '2026-01-03', 'test-owner', *args)
        scout_pass.collect_boards(self.root, 'test-owner', p, *args, fetcher=fetch,
                                  recovered=scout_pass.transport_failures(p))
        self.assertEqual(calls, [0, 20, 20])
        self.assertEqual(len(set(p['pending_scoring_ids'])), 21)
        self.assertEqual(len(p['provider_results']), 1)
        row = p['provider_results'][0]
        self.assertTrue(row['complete'])
        self.assertEqual((row['new_candidates'], len(row['evidence'])), (21, 2))

    def test_restart_preserves_exclusions_and_distinct_same_title_ids(self):
        old = dict(self.candidate(1), location='Example City')
        sid = old['source_id']
        self.checkpoint('2026-01-01', [old])
        p = recovery.load_progress(self.root, '2026-01-01')
        done = recovery.finish_progress(p, {sid: dict(outcome='excluded', reason='Prior decision',
                                                        policy_reference='scope')})
        recovery.persist_progress(self.root, done, 'test-owner')
        companies = [dict(name='Example', ats=[self.config])]
        settings = dict(titles=dict(include=['Product Manager'], exclude=[]), freshness_days=10)
        args = companies, settings, [], {'roles': []}
        day = '2026-01-02'
        p, _ = scout_pass.begin_pass(self.root, day, 'test-owner', *args)
        recovery.add_candidates(p, [self.candidate(2, day)])
        recovery.persist_progress(self.root, p, 'test-owner')
        jobs = [dict(id=i, title=old['title'], location={'name': old['location']}) for i in (1, 3)]
        checkpoint = self.root / f'run-{day}-ats-progress.json'
        saved = checkpoint.read_text()
        raw = json.loads(saved)
        self.assertNotIn('history', raw)
        resumed, _ = scout_pass.begin_pass(self.root, day, 'test-owner', *args)
        for state in (resumed, raw):
            checkpoint.write_text(saved)
            results = list(scout_pass.collect(self.root, 'test-owner', state, *args,
                                fetcher=lambda *_: {'ok': True, 'data': {'jobs': jobs}}))
            self.assertEqual([r['new_candidates'] for r in results], [1])
            self.assertEqual(state['pending_scoring_ids'], ['greenhouse:example:2', 'greenhouse:example:3'])
            self.assertFalse(any(n.startswith('check_changed_exclusion:') for n in state['notes']))
        restored, _ = scout_pass.begin_pass(self.root, day, 'test-owner', *args)
        self.assertEqual(scout_pass.remaining(restored), [])
        self.assertEqual(restored['pending_scoring_ids'], raw['pending_scoring_ids'])
        self.assertEqual(recovery.outcome_notes(restored)[sid]['outcome'], 'excluded')
        recovery.add_candidates(restored, [old], reopen={sid: 'Verified scope change'})
        self.assertIn(sid, restored['pending_scoring_ids'])

    def test_location_wrapper_changes_only_the_comparison(self):
        label = 'Example City'
        wrapped = {'name': label}
        for previous, current, fields in [
                (label, wrapped, ''), (wrapped, label, ''), (wrapped, wrapped, ''),
                (wrapped, None, ''), (label, {'name': label, 'remote': False}, 'location'),
                (wrapped, {'name': 'Other City'}, 'location'), (label, [label, 'Elsewhere'], 'location'),
                (wrapped, label, 'title')]:
            with self.subTest(previous=previous, current=current, change=fields):
                old = dict(source_id='example:1', title='Same title', location=previous)
                new = dict(old, location=current, title='New title' if fields == 'title' else old['title'])
                p = self.checkpoint('2026-01-01', [old])
                p = recovery.finish_progress(p, {'example:1': dict(outcome='excluded', reason='No fit',
                                                                   policy_reference='scope')})
                recovery.add_candidates(p, [new])
                flags = [n for n in p['notes'] if n.startswith('check_changed_exclusion:')]
                self.assertEqual(flags, ['check_changed_exclusion: example:1 ' + fields] if fields else [])
                self.assertEqual(p['candidates'][0]['location'], previous)
                self.assertEqual(new['location'], current)
                self.assertEqual(p['pending_scoring_ids'], [])

    def test_day_boundary_reuses_full_cache_and_executes_old_then_new_review(self):
        old = self.candidate(1); new = self.candidate(2, '2026-01-02')
        self.checkpoint('2026-01-01', [old]); p = recovery.load_progress(self.root, '2026-01-02')
        recovery.add_candidates(p, [new])
        with patch('ats_fetch.fetch', side_effect=AssertionError('No employer fetch permitted')), patch('socket.create_connection', side_effect=AssertionError('No network permitted')):
            plan = recovery.reconcile(p, [], {'roles': []})
            self.assertEqual([x['source_id'] for x in plan['ready']], [old['source_id'], new['source_id']])
            outcomes = {}
            for item in plan['ready']:
                self.assertIn('content', item['cached']['fields'])
                record = self.root/(item['source_id'].replace(':', '-')+'.json')
                record.write_text(json.dumps({'source_id': item['source_id'], 'score': 82}))
                outcomes[item['source_id']] = {'outcome': 'evaluated', 'reason': 'Synthetic local evaluation', 'score': 82, 'evidence_path': str(record)}
            final = recovery.finish_progress(p, outcomes); recovery.persist_progress(self.root, final, 'test-owner')
        self.assertEqual(recovery.load_progress(self.root, '2026-01-03')['pending_scoring_ids'], [])
        self.assertEqual(final['candidates'][0]['observed_on'], '2026-01-01')
        self.assertEqual(final['candidates'][0]['date'], 'Posted Yesterday')

    def test_missing_from_new_collection_is_retained_and_write_cannot_drop_it(self):
        old = self.candidate(1); self.checkpoint('2026-01-01', [old]); p = self.checkpoint('2026-01-02', [self.candidate(2)])
        with self.assertRaises(ValueError): recovery.persist_progress(self.root, p, 'test-owner')
        self.assertIn(old['source_id'], recovery.load_progress(self.root, '2026-01-02')['pending_scoring_ids'])

    def test_provider_alias_duplicate_uses_exact_url_not_title_or_numeric_suffix(self):
        row = self.candidate(1); row['source_id'] = 'custom:example:1'; p = self.checkpoint('2026-01-01', [row])
        ledger = {'roles': [{'source_ids': ['oracle:example:1'], 'apply_url': row['listing_url'], 'status': 'archived'}]}
        self.assertEqual(recovery.reconcile(p, [], ledger)['outcomes'][row['source_id']]['outcome'], 'duplicate')
        ledger['roles'][0]['apply_url'] = 'https://other.example/jobs/1'
        self.assertNotIn(row['source_id'], recovery.reconcile(p, [], ledger)['outcomes'])

    def test_partial_missing_or_wrong_source_cache_cannot_enter_ready_work(self):
        for kind in ('partial', 'missing', 'wrong-source', 'snippet-only'):
            row = self.candidate(1, partial=kind == 'partial')
            if kind == 'missing': row['evidence'] = str(self.root/'missing.json')
            if kind == 'wrong-source': row['config'] = dict(self.config, slug='another')
            if kind == 'snippet-only': row['evidence'] = save_response(self.root/'evidence', 'snippet', self.config, {}, {'jobs': [{'id': 1, 'description_short': 'A snippet'}]})
            with self.subTest(kind=kind): self.assertNotIn('fields', recovery.cached_posting(row))

    def test_finalizer_requires_identity_outcomes_and_evaluation_evidence(self):
        p = self.checkpoint('2026-01-01', [self.candidate(1)]); sid = p['pending_scoring_ids'][0]
        for outcomes in ({}, {sid: {'outcome': 'evaluated', 'reason': 'Not actually saved', 'score': 82}}, {sid: {'outcome': 'excluded', 'reason': 'Old'}}):
            with self.assertRaises(ValueError): recovery.finish_progress(p, outcomes)
        final = recovery.finish_progress(p, {sid: {'outcome': 'pending', 'reason': 'Model execution interrupted before local review; employer access not needed'}})
        self.assertTrue(final['partial']); self.assertEqual(final['pending_scoring_ids'], [sid])

    def test_daily_review_json_resolves_pending_without_rewriting_scout_history(self):
        row = self.candidate(1)
        p = self.checkpoint('2026-01-01', [row]); sid = row['source_id']
        original = self.root/'run-2026-01-01-ats.json'
        atomic_json(original, {'pending_scoring_ids': [sid], 'scored_candidates': []})
        before = original.read_bytes()
        report = self.root/'daily-review-2026-01-01.md'
        report.write_text(f'Reviewed {sid}: 82\n')
        outcomes = {sid: {'outcome': 'evaluated', 'score': 82,
            'reason': 'Synthetic independent review', 'evidence_path': str(report)}}
        with self.assertRaises(ValueError): recovery.finish_progress(p, outcomes)
        decisions = self.root/'daily-review-2026-01-01.json'
        atomic_json(decisions, {'decisions': [{'source_id': sid, 'reviewed_score': 82,
            'score_breakdown': {'synthetic_fixture': True}, 'evidence_path': row['evidence']}]})
        outcomes[sid]['evidence_path'] = str(decisions)
        outcomes[sid]['score'] = 81
        with self.assertRaises(ValueError): recovery.finish_progress(p, outcomes)
        outcomes[sid]['score'] = 82
        with patch('socket.create_connection', side_effect=AssertionError('No network permitted')):
            final = recovery.finish_progress(p, outcomes)
            recovery.persist_progress(self.root, final, 'test-owner')
            next_day = recovery.load_progress(self.root, '2026-01-02')
        self.assertEqual(next_day['pending_scoring_ids'], [])
        self.assertEqual(original.read_bytes(), before)
        self.assertEqual(json.loads(decisions.read_text())['decisions'][0]['reviewed_score'], 82)

    def test_new_metadata_keeps_earliest_observation_and_usable_older_evidence(self):
        row = self.candidate(1); self.checkpoint('2026-01-01', [row])
        self.checkpoint('2026-01-02', [dict(row, evidence=str(self.root/'missing.json'), date='Posted Today')])
        c = recovery.load_progress(self.root, '2026-01-03')['candidates'][0]
        self.assertEqual(c['first_observed_on'], '2026-01-01'); self.assertEqual(c['observed_on'], '2026-01-02')
        self.assertEqual(recovery.cached_posting(c)['evidence_path'], row['evidence'])

    def test_receipt_without_checkpoint_retains_identity_as_metadata_blocker(self):
        (self.root/'run-2026-01-01-ats.json').write_text(json.dumps({'pending_scoring_ids': ['example:missing:1']}))
        plan = recovery.reconcile(recovery.load_progress(self.root, '2026-01-02'), [], {'roles': []})
        self.assertEqual(len(plan['needs_evidence']), 1)
        self.assertEqual(plan['needs_evidence'][0]['source_id'], 'example:missing:1')

    def test_invalid_old_file_does_not_hide_valid_work_or_claim_completion(self):
        (self.root/'run-2025-12-31-ats-progress.json').write_text('not json')
        row = self.candidate(1); self.checkpoint('2026-01-01', [row]); p = recovery.load_progress(self.root, '2026-01-02')
        self.assertTrue(p['errors']); self.assertIn(row['source_id'], p['pending_scoring_ids'])
        with self.assertRaises(ValueError): recovery.persist_progress(self.root, p, 'wrong-owner')

    def test_legacy_id_metadata_and_duplicate_candidates_are_reconciled(self):
        row = self.candidate(1); row['id'] = row.pop('source_id')
        p = {'run_date': '2026-01-01', 'pending_scoring_ids': [row['id']], 'candidates': [row, row]}
        (self.root/'run-2026-01-01-ats-progress.json').write_text(json.dumps(p))
        same_day = recovery.load_progress(self.root, '2026-01-01')
        self.assertEqual(len(same_day['candidates']), 1)
        loaded = recovery.load_progress(self.root, '2026-01-02')
        self.assertEqual(len(loaded['candidates']), 1)
        self.assertEqual(len(recovery.reconcile(loaded, [], {'roles': []})['ready']), 1)

    def test_unrelated_saved_score_is_not_proof_and_source_failure_stays_partial(self):
        p = self.checkpoint('2026-01-01', [self.candidate(1)]); sid = p['pending_scoring_ids'][0]
        record = self.root/'evaluation.json'; record.write_text(json.dumps({'source_id': 'other:id', 'score': 82}))
        outcomes = {sid: {'outcome': 'evaluated', 'score': 82, 'reason': 'Review', 'evidence_path': str(record)}}
        with self.assertRaises(ValueError): recovery.finish_progress(p, outcomes)
        record.write_text(json.dumps({'source_id': sid, 'score': 82}))
        p['provider_results'] = [{'complete': False}]
        self.assertTrue(recovery.finish_progress(p, outcomes)['partial'])

    def test_retired_predecessor_does_not_reset_pending_age_or_lose_cached_source(self):
        row = self.candidate(1); original = row['evidence']
        row.update(first_pending_on='2026-01-01', first_observed_on='2026-01-01',
                   prior_evidence=[original], evidence=str(self.root/'missing.json'))
        self.checkpoint('2026-01-02', [row])
        p = recovery.load_progress(self.root, '2026-01-03'); c = p['candidates'][0]
        self.assertEqual(c['first_pending_on'], '2026-01-01')
        self.assertEqual(recovery.cached_posting(c)['evidence_path'], original)

    def test_existing_run_id_lock_contract_is_supported(self):
        (self.root/'.scout.lock/owner.json').write_text('{"stage":"ats","run_id":"standard-run"}')
        p = recovery.load_progress(self.root, '2026-01-02')
        recovery.persist_progress(self.root, p, 'standard-run')
        with self.assertRaises(ValueError): recovery.persist_progress(self.root, p, 'different-run')

if __name__ == '__main__': unittest.main()
