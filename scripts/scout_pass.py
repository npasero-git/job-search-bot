"""Run the existing scout in resumable steps. The caller owns the lock and fit decisions."""
import json
import hashlib
import os
import tempfile
from urllib.parse import urlsplit
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path

import ats_fetch as ats
import scout_recovery as recovery
import unfinished_leads

NATIVE = ('workday', 'greenhouse', 'ashby', 'lever')


def phrase(title, term):
    term = ats.normalize_title(term).strip()
    return bool(term and re.search(r'(?<!\w)' + re.escape(term) + r'(?!\w)', ats.normalize_title(title)))


def title_match(title, company, settings):
    rules = settings['titles']
    include = list(rules['include'])
    if rules.get('semiconductor_exceptions') and str(company.get('category')).lower() == 'semiconductor':
        include.extend(['Product Line Manager', 'Product Marketing Engineer'])
    return (any(phrase(title, token) for token in include)
            and not any(phrase(title, token) for token in rules['exclude']))


def age_path(days, settings):
    """Selection only. No automatic eligibility, rejection on unknown age or scoring."""
    if days is None or days < 0:
        return 'verify_date'
    if days <= settings['freshness_days']:
        return 'ordinary'
    return 'check_signal' if days <= settings.get('older_review_days', settings['freshness_days']) else 'outside'


def posting_age(posted, observed):
    if isinstance(posted, (int, float)):
        posted = datetime.fromtimestamp(posted / 1000, timezone.utc).date().isoformat()
    text = str(posted or '').lower()
    if text in ('posted today', 'posted yesterday'):
        return int(text.endswith('yesterday'))
    relative = re.fullmatch(r'posted (\d+) days? ago', text)
    if text == 'posted over 30 days ago':
        return 31  # lower bound only, never substitute for the publication date
    if relative:
        return int(relative[1])
    try:
        return (date.fromisoformat(observed) - date.fromisoformat(text[:10])).days
    except ValueError:
        return None


def _browser_only(config):
    return config.get('fetch_method') == 'browser' or config.get('type') == 'rendered_search'


def save_connection(runtime, owner, day, name, config, evidence, *, settings, category=None, replace=None):
    """Persist one verified route. Caller establishes employer, scope, relevance and JD evidence.
    replace must be the exact obsolete connection read before verification.
    """
    recovery.check_owner(runtime, owner)
    date.fromisoformat(day)
    path = Path(runtime) / 'companies.json'
    original = path.read_bytes()
    companies = json.loads(original)
    if not isinstance(companies, list) or not companies or not name.strip() or not evidence.strip():
        raise ValueError('Expected live catalog and dated verification evidence')
    name = name.strip()
    excluded = {s.casefold() for s in settings.get('excluded_employers', [])}
    if any(str(s).strip().casefold() in excluded for s in (name, config.get('board_owner'))):
        raise ValueError('Excluded employer')
    matches = [c for c in companies if c['name'].strip().casefold() == name.casefold()]
    if len(matches) > 1 or (not matches and (replace is not None or not category)):
        raise ValueError('Ambiguous company, missing category or stale replacement')
    c = matches[0] if matches else dict(name=name, category=category, ats=[], added_on=day,
        search_mode='full', indeed_keywords=[], source_status='probation', source_status_since=day, probation_attempts=0, surface_count=0)
    if (not ats.source_enabled(c, config) or c.get('search_mode', 'full') not in ('full', 'slug_only')
            or c.get('source_status') in ('manual_watch','blocked','dormant','signal_only','paused')):
        raise ValueError('Inactive or parked source requires separate eligibility review')
    if _browser_only(config):
        raise ValueError('Discovery requires a direct source, browser routes are unsupported')
    provider = config['provider']
    if provider in NATIVE:
        url, _ = ats.list_request(config, ats.workday_queries(settings)[0] if provider == 'workday' else None)
    elif provider in ('custom', 'icims') and config.get('note') and config.get('fetch_method'):
        url = config.get('endpoint') or config['base_url']
    else:
        raise ValueError('Missing supported connection contract')
    for endpoint in [url, config.get('drill_in_base', url)]:
        parts = urlsplit(endpoint)
        if (parts.scheme != 'https' or not parts.hostname or parts.username or parts.password
                or re.search(r'(?i)[?&](?:token|api_key|password|access_token|signature|session)=', endpoint)):
            raise ValueError('Expected public HTTPS endpoint')
    routes = c['ats']
    if config in routes and replace is None:
        return 'existing_config_reverified'
    if replace is not None:
        if routes.count(replace) != 1 or not ats.source_enabled(c, replace) or replace.get('scope') != config.get('scope'):
            raise ValueError('Stale, disabled or differently scoped replacement')
        if replace == config:
            return 'existing_config_reverified'
        routes.remove(replace)
    if any(ats.source_key(a) == ats.source_key(config) for a in routes):
        raise ValueError('Existing connection identity requires explicit reconciliation')
    routes.append(config)
    if not matches:
        companies.append(c)
    history = c.setdefault('ats_repair_history', [])
    history.append(dict(date=day, issue='source repair' if replace else 'verified source addition',
                        old_config=replace, new_config=config, evidence=evidence))
    del history[:-5]
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            json.dump(companies, f, ensure_ascii=False, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
            if path.read_bytes() != original or json.loads(temp.read_text()) != companies:
                raise ValueError('Catalog changed or failed verification')
            temp.chmod(path.stat().st_mode & 0o777)
            recovery.check_owner(runtime, owner)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    if json.loads(path.read_bytes()) != companies:
        raise ValueError('Company catalog readback mismatch')
    return 'repaired' if replace else 'appended' if matches else 'added'


def connections(companies, day, settings):
    excluded = {s.casefold() for s in settings.get('excluded_employers', [])}
    for company in companies:
        mode = company.get('search_mode') or 'full'
        until = company.get('search_mode_until')
        if until and until < day and mode in ('paused', 'dormant'):
            mode = 'full'
        if (mode not in ('full', 'slug_only') or company.get('source_status') == 'manual_watch'
                or company['name'].casefold() in excluded):
            continue
        for config in company.get('ats') or []:
            if _browser_only(config):
                continue
            if not ats.source_enabled(company, config):
                continue
            history = company.get('slug_invalid_history') or []
            if any(isinstance(x, dict) and x.get('slug') and x['slug'] == config.get('slug')
                   and x.get('verified_on') and (date.fromisoformat(day) - date.fromisoformat(x['verified_on'][:10])).days < 30
                   for x in history):
                continue
            if str(config.get('board_owner') or '').casefold() in excluded:
                continue
            yield company, config


def consume_source_add(runtime, owner, day, action, settings):
    """Return a queue update only after a verified source is saved and eligible."""
    recovery.check_owner(runtime, owner)
    if (action.get('action') != 'add_ats_source' or action.get('status') != 'verified'
            or action.get('target_skill', 'ats') != 'ats'
            or not (action.get('created_on') or day) <= day <= (action.get('expires_on') or '')):
        raise ValueError('Expected a current verified ATS source action')
    companies = json.loads((Path(runtime) / 'companies.json').read_text())
    name = action['company'].strip().casefold()
    routes = connections(companies, day, settings)
    if not any(c['name'].strip().casefold() == name and cfg == action['ats_config']
               and c.get('source_status') not in ('manual_watch', 'blocked', 'dormant', 'signal_only', 'paused')
               for c, cfg in routes):
        raise ValueError('Verified connection missing or ineligible on readback')
    return dict(action, status='consumed', consumed_on=day, consumed_date=day,
                last_attempted_on=day, attempt_count=(action.get('attempt_count') or 0) + 1)


def source_id(company, config):
    return (config.get('board_owner') or company['name']) + '|' + ats.source_key(config)


def begin_pass(runtime, day, owner, companies, settings, seen, ledger):
    """Call before consuming exact referrals so they cannot count as carried work."""
    recovery.check_owner(runtime, owner)
    p = recovery.load_progress(runtime, day)
    plan = recovery.reconcile(p, seen, ledger)
    p.setdefault('provider_results', [])
    p.setdefault('starting_ids', list(p['pending_scoring_ids']))
    p.setdefault('starting_ready', [row['source_id'] for row in plan['ready']])
    p['expected_sources'] = list(dict.fromkeys(source_id(c, a)
        for c, a in connections(companies, day, settings)))
    if p['provider_results']:
        repairs = active_repairs(runtime, day)
        for row in p['provider_results']:
            check_empty(row, repairs)
    p['partial'] = True
    p['unattempted_configured_sources'] = remaining(p)
    recovery.persist_progress(runtime, p, owner)
    return p, plan


def remaining(p):
    attempted = {r['company'] + '|' + r['source_key'] for r in p['provider_results']
                 if r.get('source_key') and r.get('attempted', True)}
    return [s for s in p['expected_sources'] if s not in attempted]


def _item(company, config, job, day, settings):
    provider = config['provider']
    title = job.get('text' if provider == 'lever' else 'title')
    wd = provider == 'workday'
    req = ats.workday_id(job) if wd else job.get('id')
    if not req or not isinstance(title, str) or not title.strip():
        raise ValueError('Missing title or requisition ID')
    if not title_match(title, company, settings):
        return None
    slug = config['tenant' if wd else 'slug']
    if provider == 'greenhouse':
        posted, field = ats.greenhouse_date(job)
    else:
        field = {'workday': 'postedOn', 'ashby': 'publishedAt', 'lever': 'createdAt'}[provider]
        posted = job.get(field)
    age = None if field == 'updated_at' else posting_age(posted, day)
    path = age_path(age, settings)
    if path == 'outside':
        return None
    location = job.get('locationsText') or job.get('location') or (job.get('categories') or {}).get('location')
    url = job.get('absolute_url') or job.get('jobUrl') or job.get('hostedUrl')
    if not url and not wd:
        root = {'ashby': 'https://jobs.ashbyhq.com', 'lever': 'https://jobs.lever.co',
                'greenhouse': 'https://job-boards.greenhouse.io'}[provider]
        url = f'{root}/{slug}/' + ('jobs/' if provider == 'greenhouse' else '') + str(req)
    if wd:
        url = f"https://{config['host']}/en-US/{config['site']}{job['externalPath']}"
    return dict(source_id=f'{provider}:{slug}:{req}', title=title, company=config.get('board_owner') or company['name'],
                provider=provider, config=config, location=location, listing_url=url or '',
                apply_url=job.get('applyUrl') or job.get('applicationUrl') or '',
                posted=posted, date_source=field, age_path=path, observed_on=day,
                first_observed_on=day, externalPath=job.get('externalPath'))


def deferred_due(p, deferred_stops=None):
    """Untouched searches past cooldown, excluding documented board-specific stops."""
    stops = deferred_stops or {}
    result = {}
    for row in p['provider_results']:
        variants = list((row.get('variants') or {}).values())
        if (row.get('provider') == 'workday' and row.get('source_key')
                and not row.get('resume_error')
                and any(v.get('incomplete_reason') == 'deferred_429' for v in variants)
                and all(v.get('resume_at', 0) <= time.time() for v in variants)):
            key = row['company'] + '|' + row['source_key']
            if not isinstance(stops.get(key), str) or not stops[key].strip():
                result[key] = row
    return result


def _board(company, cfg, directory, owner, previous, settings, fetcher, resume):
    if cfg['provider'] == 'workday':
        prior = None
        if resume:
            # Rebuild only already-validated rows from the same sweep. Never refetch them.
            ids = {i for v in resume['variants'].values() for i in v['ids']}
            jobs = {}
            for path in resume['evidence']:
                try:
                    data = ats.read_response(path, cfg)
                except FileNotFoundError as exc:
                    raise ValueError('Missing saved Workday page') from exc
                for job in data.get('jobPostings') or []:
                    if isinstance(job, dict) and job.get('externalPath') in ids:
                        jobs.setdefault(job['externalPath'], job)
            if set(jobs) != ids:
                raise ValueError('Missing saved Workday evidence')
            prior = dict(source_key=resume['source_key'], variants=resume['variants'],
                         jobs=list(jobs.values()), evidence=resume['evidence'])
        return ats.workday_company(company, cfg, fetcher=fetcher, prior=prior, cache_dir=directory,
                                   run_id=owner, settings=settings, previous=previous)
    url, body = ats.list_request(cfg)
    response = ats.bounded_fetch(fetcher, url, body)
    if not response['ok']:
        return dict(jobs=[], complete=False, reason=response['error'], evidence=[],
                    retried=response.get('retried', False), retry_after=response.get('retry_after'))
    path = ats.save_response(directory, owner, cfg, {'url': url, 'method': 'GET'}, response['data'])
    data = ats.read_response(path, cfg)
    jobs = data if cfg['provider'] == 'lever' else data.get('jobs')
    if not isinstance(jobs, list):
        raise ValueError('Missing job list')
    complete = not isinstance(data, dict) or (not data.get('next') and
        not data.get('nextPage') and (data.get('meta') or {}).get('total', len(jobs)) == len(jobs))
    return dict(jobs=jobs, evidence=[path], complete=complete,
                reason=None if complete else 'unverified pagination')


def active_repairs(runtime, day):
    """Only live, board-level technical disputes can question a valid zero."""
    path = Path(runtime) / 'DISCOVERY-ACTIONS.json'
    if not path.exists():
        return []
    actions = json.loads(path.read_text())
    if isinstance(actions, dict):
        actions = actions['actions']
    return [a for a in actions if a.get('status') in ('open', 'retry')
            and a.get('action') == 'resolve_first_party_source' and a.get('source_signal') == 'ats_error'
            and (a.get('created_on') or day) <= day <= (a.get('expires_on') or day)]


def check_empty(row, repairs):
    """A successful call to a disputed old board does not prove employer coverage."""
    if (not row.get('complete') or row.get('raw_jobs', row.get('unique_raw_ids')) != 0
            or not row.get('source_key')):
        return
    for action in repairs:
        if action.get('company') != row['company']:
            continue
        key = action.get('source_key')
        if not key:
            # Legacy actions identified the original board by its public listing URL.
            url = urlsplit(action.get('source_url') or '')
            provider = {'jobs.lever.co': 'lever', 'jobs.ashbyhq.com': 'ashby',
                        'boards.greenhouse.io': 'greenhouse', 'job-boards.greenhouse.io': 'greenhouse'}.get(url.hostname)
            slug = url.path.strip('/')
            if not provider or not slug or '/' in slug:
                continue
            key = ats.source_key(dict(provider=provider, slug=slug))
        if key == row['source_key']:
            row.update(complete=False, reason='Empty board disputed by open repair', repair_id=action['id'])
            return


def repair_targets(runtime, progress):
    """Recommend diagnosis, never removal. Caps and throttles stay in ordinary coverage."""
    history = source_history(runtime, progress['run_date'])
    for row in progress.get('provider_results', []):
        name, key = row['company'], row.get('source_key')
        previous = history.get(name + '|' + str(key), {}).get('last_row', {})
        def reasons(r):
            errors = r.get('errors') or []
            values = [r.get('reason'), r.get('resume_error')] + (errors if isinstance(errors, list) else [errors])
            values += [v.get('incomplete_reason') for v in (r.get('variants') or {}).values()]
            return {str(v) for v in values if v and not str(v).startswith('not_attempted_after_')}
        failures = reasons(row)
        if row.get('repair_id') and row.get('reason') == 'Empty board disputed by open repair':
            yield name, key, row['reason'] + ': ' + row['repair_id']
            continue
        issues = failures & (ats.DENIED | {'invalid_json'})
        issues.update(v for v in failures if v.startswith('curl_') and v not in ats.TRANSIENT)
        issues.update(v for v in failures if v.startswith(('Source contract:', 'Invalid source row:',
            'Malformed Workday', 'Workday duplicate', 'Workday count', 'unverified pagination',
            'premature_end', 'parse_error', 'count_mismatch', 'missing_detail')))
        if row.get('provider') not in NATIVE:
            issues.update(v for v in failures if v.lower() not in
                          ('page_cap', 'http_429', 'deferred_429', 'empty_or_cache') and v not in ats.TRANSIENT)
        stopped = any(str(v.get('incomplete_reason')).startswith('not_attempted_after_')
                      for v in (row.get('variants') or {}).values())
        if failures & ats.TRANSIENT and (reasons(previous) & ats.TRANSIENT or
                (stopped and sum(v.get('incomplete_reason') in ats.TRANSIENT
                                 for v in row.get('variants', {}).values()) > 1)):
            issues.add('repeated transient failure')
        def empty(r):
            return (r.get('raw_jobs', r.get('unique_raw_ids')) == 0
                    and (r.get('complete') or reasons(r) == {'empty_or_cache'}))
        if empty(row) and not (empty(previous) and previous.get('empty_verified')) and (
                empty(previous) or previous.get('raw_jobs') or previous.get('unique_raw_ids')):
            issues.add('verify missing inventory against official board')
        if issues:
            yield name, key, ', '.join(sorted(issues))


def source_history(runtime, day):
    """Read the previous seven local dates. No inference about never-configured sources."""
    history = {}
    for path in sorted(Path(runtime).glob('run-????-??-??-ats.json')):
        when = path.name[4:14]
        if not 1 <= (date.fromisoformat(day) - date.fromisoformat(when)).days <= 7:
            continue
        report = json.loads(path.read_text())
        attempted = {r['company'] + '|' + r['source_key']: r
                     for r in report.get('provider_results') or []
                     if r.get('company') and r.get('source_key') and r.get('attempted', True)}
        for key in set(report.get('expected_sources') or []) | set(attempted):
            item = history.setdefault(key, dict(last_attempt='', last_complete='', missed=0, attempts=0))
            if key not in attempted:
                item['missed'] += 1
                continue
            row = attempted[key]
            item.update(last_attempt=when, missed=0, last_row=row, attempts=item['attempts'] + 1)
            if row.get('complete') is True:
                item['last_complete'] = when
    return history


def transport_failures(p):
    """Blocked native sources eligible for one explicit retry after verified recovery."""
    blocked = {}
    for row in p['provider_results']:
        if (row.get('provider') not in NATIVE or row.get('complete') or not row.get('source_key')
                or not row.get('attempted', True) or row.get('transport_retry') or row.get('resume_error')):
            continue
        reasons = {v.get('incomplete_reason') for v in (row.get('variants') or {}).values()}
        reasons.add(row.get('reason'))
        # Older checkpoints lost the exit code. Require external confirmation for those too.
        errors = reasons & (ats.CONNECTION_ERRORS | {'curl_failed'})
        if errors and not reasons & (ats.DENIED | {'http_429', 'deferred_429'}):
            blocked[row['company'] + '|' + row['source_key']] = sorted(errors)
    return blocked


def collect_boards(runtime, owner, p, companies, settings, seen, ledger, **options):
    """Drain the native pass synchronously. Each board is durable before the next."""
    for _ in collect(runtime, owner, p, companies, settings, seen, ledger, **options):
        pass
    return remaining(p)


def collect(runtime, owner, p, companies, settings, seen, ledger, *,
            priority=(), fetcher=ats.fetch, recovered=(), deferred_stops=None):
    """Yield after each board checkpoint. Custom contracts remain explicit."""
    recovery.check_owner(runtime, owner)
    day = p['run_date']
    # A bare JSON checkpoint loses the in-memory history. Recover it once,
    # leaving the caller's current rows and unsaved provider work in place.
    prior = None if hasattr(p, 'history') else recovery.load_progress(runtime, day)
    directory = Path(runtime) / ('ats-evidence-' + day)
    history = source_history(runtime, day)
    repairs = active_repairs(runtime, day)
    ids = seen.get('seen_job_ids', []) if isinstance(seen, dict) else seen
    known = {x if isinstance(x, str) else x.get('id') or x.get('source_id') for x in ids}
    known.update(s for role in ledger['roles'] for s in role.get('source_ids', []))
    due = set(remaining(p))
    all_sources = list(connections(companies, day, settings))
    sources = [(c, a) for c, a in all_sources
               if a['provider'] in NATIVE and source_id(c, a) in due]
    def order(pair):
        recent = history.get(source_id(*pair), {})
        return (pair[0]['name'] not in priority, -recent.get('missed', 0),
                NATIVE.index(pair[1]['provider']), recent.get('last_attempt', ''))
    sources.sort(key=order)

    retryable = transport_failures(p)
    confirmed = set(recovered) & retryable.keys()
    retries = {}
    for row in p['provider_results']:
        key = row['company'] + '|' + str(row.get('source_key'))
        if key in confirmed:
            retries[key] = row

    def work():
        for c, a in all_sources:
            saved = retries.pop(source_id(c, a), None)
            if saved:
                yield c, a, saved
        for c, a in sources:
            if source_id(c, a) in due:
                due.remove(source_id(c, a))
                yield c, a, None
        # One turn after the other boards. Never spin or sleep for deferred work.
        resumes = deferred_due(p, deferred_stops)
        for c, a in all_sources:
            prior = resumes.pop(source_id(c, a), None)
            if prior:
                yield c, a, prior

    # Each native list API has a single host except Workday. On DNS failure,
    # let other hosts run before trying the next board on that host.
    dns_failures = {}

    def ordered_work():
        later = []
        for c, a, saved in work():
            host = a.get('host') if a['provider'] == 'workday' else a['provider']
            if dns_failures.get(host):
                later.append((host, c, a, saved))
            else:
                yield host, c, a, saved
        yield from later

    for host, company, cfg, resume in ordered_work():
        recovery.check_owner(runtime, owner)
        if dns_failures.get(host, 0) >= 2:
            continue  # Still unavailable. Leave this board unattempted for resume.
        key = source_id(company, cfg)
        entry = dict(company=cfg.get('board_owner') or company['name'], provider=cfg['provider'], source_key=ats.source_key(cfg),
                     complete=False, attempted=True)
        if cfg.get('board_owner'):
            entry['covered_names'] = [c['name'] for c, a in all_sources if source_id(c, a) == key]
        rows = []
        prior_row = resume
        if resume and key in retryable:
            # Workday counts failed page attempts. Restore the actual offset,
            # retaining validated pages, other queries and their retry budgets.
            entry['transport_retry'] = retryable[key]
            variants = {}
            for query, saved in (resume.get('variants') or {}).items():
                stats = dict(saved)
                if stats.get('incomplete_reason') in retryable[key]:
                    stats.update(pages=max(0, stats['pages'] - 1), attempt_finished=False)
                variants[query] = stats
            prior_row = dict(resume, variants=variants)
        try:
            result = _board(company, cfg, directory, owner, history.get(key, {}).get('last_row'), settings, fetcher, prior_row)
            jobs = result.pop('jobs')
            entry.update(result, raw_jobs=len(jobs))
            for job in jobs:
                try:
                    item = _item(company, cfg, job, day, settings)
                except (KeyError, ValueError, AttributeError, TypeError, OverflowError) as exc:
                    entry.update(complete=False, reason='Invalid source row: ' + str(exc))
                    continue
                if item and item['source_id'] not in known:
                    description = job.get('descriptionPlain') or job.get('content') or job.get('description') or job.get('descriptionHtml')
                    if isinstance(description, str) and description.strip():
                        normalized = ' '.join(description.split())
                        item['description_hash'] = hashlib.sha256(normalized.encode()).hexdigest()
                    if cfg.get('board_owner'):
                        item['scope_to_verify'] = entry['covered_names']
                    if cfg['provider'] == 'workday':
                        item['source_evidence'] = entry['evidence']
                    else:
                        item['evidence'] = entry['evidence'][0]
                    rows.append(item)
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            if resume:
                resume['resume_error'] = str(exc)
                recovery.persist_progress(runtime, p, owner)
                yield resume
                continue
            entry.update(complete=False, reason='Source contract: ' + str(exc))
        reasons = {v.get('incomplete_reason') for v in entry.get('variants', {}).values()}
        reasons.add(entry.get('reason'))
        dns_failures[host] = dns_failures.get(host, 0) + 1 if reasons & ats.DNS_ERRORS else 0
        check_empty(entry, repairs)
        before = set(p['pending_scoring_ids'])
        recovery.add_candidates(p, rows, prior=prior)
        entry['new_candidates'] = len(set(p['pending_scoring_ids']) - before)
        if 'variants' in entry:
            by_path = {j['externalPath']: j['title'] for j in jobs}
            counted = set()
            for stats in entry['variants'].values():
                matches = {i for i in stats['ids'] if title_match(by_path[i], company, settings)}
                stats.update(returned=len(stats['ids']), unique_new=len(matches - counted))
                counted.update(matches)
            entry['total_unique_pm_roles'] = len(counted)
        if resume:
            entry['new_candidates'] += resume.get('new_candidates', 0)
            resume.update(entry)
        else:
            p['provider_results'].append(entry)
        p['unattempted_configured_sources'] = remaining(p)
        recovery.persist_progress(runtime, p, owner)
        yield entry


def finish_pass(runtime, owner, p, outcomes, *, blocker=None, deferred_stops=None):
    """Never turn a partial stop into a completed sweep. The last safe checkpoint survives."""
    recovery.check_owner(runtime, owner)
    # A single missing JD cannot excuse untouched searches on this or another board.
    due = deferred_due(p, deferred_stops)
    if due:
        raise ValueError(f'Continue collect_boards for due Workday searches: {list(due)}')
    result = recovery.finish_progress(p, outcomes)
    for key, reason in (deferred_stops or {}).items():
        result['notes'].append(f'Deferred Workday searches: {key}: {reason}')
    repairs = active_repairs(runtime, p['run_date'])
    for row in result['provider_results']:
        check_empty(row, repairs)
    missing = remaining(result)
    prior = set(p['starting_ids'])
    decisions = recovery.outcome_notes(result)
    ready = set(p['starting_ready'])
    stalled = ready and all(decisions.get(s, {}).get('outcome') == 'pending' for s in ready)
    # Only item-specific missing evidence can stay pending without a run-level blocker.
    interrupted = any(d['outcome'] == 'pending' and
                      not (d['reason'].startswith('Evidence: ') and d['reason'][10:].strip())
                      for d in outcomes.values())
    if (missing or stalled or interrupted) and not (blocker or '').strip():
        raise ValueError('Continue unfinished sources/local review or supply the actual interruption')
    result['unattempted_configured_sources'] = missing
    result['recovery_counts'] = dict(pending_at_start=len(prior),
        **{state: sum(decisions[s]['outcome'] == state for s in prior)
           for state in ('evaluated', 'excluded', 'duplicate', 'pending')})
    result['partial'] = bool(result['partial'] or missing or blocker or deferred_stops or any(
        r.get('complete') is not True for r in result['provider_results']))
    if blocker:
        next_id = next((s for s in p['starting_ready'] if s in result['pending_scoring_ids']), None)
        result['notes'].append(f'Interrupted: {blocker}. Next source: {missing[:1]}. Next local: {next_id}.')
    if not result['partial']:
        result['last_pass_completed'] = 'done'
    recovery.persist_progress(runtime, result, owner)
    unfinished_leads.sync_ats(runtime, owner, result, outcomes)
    return result
