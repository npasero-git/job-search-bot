"""Bounded public ATS fetch utilities. Source contracts live in companies.json.

No endpoint discovery, scoring, credential use or browser access. Callers persist
query/page cursors after each response, before moving to the next work unit.
"""
import json
import time
import tempfile
import subprocess
import hashlib
import re
from pathlib import Path
from urllib.parse import urlsplit


def normalize_title(title):
    """Conservative matching text; retain original titles in user-facing output."""
    aliases = {'mgr': 'manager', 'sr': 'senior', 'jr': 'junior'}
    return re.sub(r'\b(mgr|sr|jr)\b\.?',
                  lambda match: aliases[match.group(1).lower()], title, flags=re.I).lower()


def amazon_page(data, prior_ids=(), offset=0, first_total=None):
    """Validate the configured US technical-category feed, not global coverage."""
    if data.get('error'):
        raise ValueError('Amazon search error')
    jobs, total = data.get('jobs'), data.get('hits')
    if not isinstance(jobs, list) or type(total) is not int or total < 0:
        raise ValueError('Malformed Amazon result')
    request = data.get('job_posting_search_request')
    request = json.loads(request) if isinstance(request, str) else request
    request = request.get('jobPostingSearchRequest', {}) if isinstance(request, dict) else {}
    facets = {f.get('name'): {v.get('name') for v in f.get('values', [])}
              for f in request.get('filterFacets', [])}
    if (facets.get('category') != {'Project/Program/Product Management--Technical'}
            or facets.get('normalizedCountryCode') != {'USA'}
            or request.get('query') not in (None, '')
            or request.get('start') != str(offset) or request.get('size') != '100'):
        raise ValueError('Amazon filters or pagination not applied')
    if len(prior_ids) != offset or len(set(prior_ids)) != offset:
        raise ValueError('Amazon prior-page count mismatch')
    if first_total is not None and total != first_total:
        raise ValueError('Amazon count changed')
    if any(not isinstance(j, dict) or not isinstance(j.get('title'), str)
           or not isinstance(j.get('id_icims'), str) or not j['id_icims'].isdigit()
           or not str(j.get('job_path', '')).startswith('/en/jobs/' + j['id_icims'] + '/')
           or j.get('country_code') != 'USA'
           or j.get('job_category') != 'Project/Program/Product Management--Technical'
           for j in jobs):
        raise ValueError('Amazon record identity or scope mismatch')
    ids = [j['id_icims'] for j in jobs]
    if len(ids) != len(set(ids)) or set(ids) & set(prior_ids):
        raise ValueError('Amazon duplicate page')
    if len(jobs) != min(100, max(0, total - offset)) or offset > total:
        raise ValueError('Amazon premature end or count mismatch')
    return {'ids': ids, 'total': total, 'next_offset': offset + len(jobs),
            'complete': offset + len(jobs) == total}


def fetch(url, body=None):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("Public HTTPS source required")
    args = ["curl", "--silent", "--show-error", "--max-time", "30",
            "--proto", "=https", "-w", "\n%{http_code}",
            "-H", "Accept: application/json", "-H", "Cache-Control: no-cache, no-store",
            "-H", "Pragma: no-cache"]
    if body is not None:
        args += ["-X", "POST", "-H", "Content-Type: application/json", "-d", json.dumps(body)]
    try:
        with tempfile.NamedTemporaryFile() as headers:
            result = subprocess.run(args + ["-D", headers.name, url], capture_output=True, text=True, timeout=40)
            delays = re.findall(r"^retry-after:[ \t]*(.+)$", headers.read().decode("latin1"), re.I | re.M)
    except subprocess.TimeoutExpired:
        return {"ok": False, "status": "", "error": "timeout"}
    raw, _, status = result.stdout.rpartition("\n")
    if status in ("429", "503") and not result.returncode:
        return {"ok": False, "status": status, "error": "http_" + status,
                "retry_after": delays[-1].strip() if delays else None}
    if result.returncode:
        # Keep the transport cause without copying raw stderr, URLs or credentials.
        code = result.returncode
        error = {5: "curl_5_proxy_dns", 6: "curl_6_dns", 7: "curl_7_connect",
                 28: "curl_28_timeout"}.get(code, f"curl_{code}")
        return {"ok": False, "status": status, "error": error}
    if status != "200":
        return {"ok": False, "status": status, "error": "http_" + status}
    try:
        return {"ok": True, "status": status, "data": json.loads(raw)}
    except ValueError:
        return {"ok": False, "status": status, "error": "invalid_json"}


def retry_delay(value):
    """A long server cooldown is a reason to defer, never to retry early."""
    if not value:
        return 15
    try:
        return max(0, int(value))
    except ValueError:
        from email.utils import parsedate_to_datetime
        try:
            return max(0, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            return 15


DENIED = {'http_401', 'http_403', 'http_404', 'http_410'}
DNS_ERRORS = {'curl_5_proxy_dns', 'curl_6_dns'}
CONNECTION_ERRORS = DNS_ERRORS | {'curl_7_connect'}
TRANSIENT = {'timeout', 'curl_28_timeout', 'http_408', 'http_500', 'http_502', 'http_503', 'http_504'}


def bounded_fetch(fetcher, url, body=None, *, retry=True):
    """One retry for a transient response. Never retry a denied endpoint."""
    result = fetcher(url, body)
    def failure(row):
        status = str(row.get('status', ''))
        return 'http_' + status if status.isdigit() and int(status) >= 400 else row.get('error')
    error = failure(result)
    if retry and (error == 'http_429' or error in TRANSIENT):
        hint = result.get('retry_after')
        delay = retry_delay(hint) if hint or error == 'http_429' else 1
        if delay <= 15:
            time.sleep(delay)
            result = dict(fetcher(url, body), retried=True)
            error = failure(result)
    if error:
        result = dict(result, ok=False, error=error)
        if error == 'http_429':
            result['deferred'] = True
    return result


def list_request(config, query=None, offset=0):
    provider = config["provider"]
    if provider == "workday":
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Workday requires an explicit configured query")
        cap = min(3, max(1, int(config.get("pagination_max_pages", 1))))
        if offset not in range(0, cap * 20, 20):
            raise ValueError("Unapproved Workday offset")
        url = f'https://{config["host"]}/wday/cxs/{config["tenant"]}/{config["site"]}/jobs'
        return url, {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": query}
    if provider == "greenhouse":
        url = f'https://boards-api.greenhouse.io/v1/boards/{config["slug"]}/jobs'
        return (url if config.get('listing_only') else url + '?content=true'), None
    if provider == "ashby":
        return f'https://api.ashbyhq.com/posting-api/job-board/{config["slug"]}', None
    if provider == "lever":
        return f'https://api.lever.co/v0/postings/{config["slug"]}?mode=json', None
    raise ValueError("Custom/iCIMS: follow the persisted company-specific contract, not a guessed endpoint")


def workday_page(data, prior_ids, first_total=None):
    jobs, total = data.get("jobPostings"), data.get("total")
    if not isinstance(jobs, list) or type(total) is not int or total < 0:
        raise ValueError("Malformed Workday result")
    expected = total if first_total is None else first_total
    if first_total is not None and total not in (0, first_total):
        raise ValueError("Workday count changed")
    if any(not isinstance(j, dict) or not isinstance(j.get('title'), str) for j in jobs):
        raise ValueError("Malformed Workday job")
    ids = [j.get("externalPath") for j in jobs]
    if any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids)) or set(ids) & set(prior_ids):
        raise ValueError("Workday duplicate/invalid page")
    count = len(prior_ids) + len(ids)
    if count > expected:
        raise ValueError("Workday count exceeded")
    complete = bool(expected) and count == expected
    return {"ids": ids, "first_total": expected, "complete": complete,
            "reason": None if complete else "empty_or_cache" if expected == 0
            else "premature_end" if len(jobs) != 20 else "remaining_or_page_cap"}


def workday_queries(settings):
    """Use reviewed search terms, or target titles; never infer a profession."""
    if not isinstance(settings, dict):
        raise ValueError("Pass current settings to Workday retrieval")
    queries = settings.get('workday_queries', [])
    if not isinstance(queries, list):
        raise ValueError("workday_queries must be a list of nonempty strings")
    if not queries:
        queries = settings.get('titles', {}).get('include', [])
    if not isinstance(queries, list) or not queries or any(
            not isinstance(q, str) or not q.strip() for q in queries):
        raise ValueError("Configure Workday queries or at least one target title")
    unique = {}
    for query in queries:
        query = ' '.join(query.split())
        unique.setdefault(query.casefold(), query)
    return list(unique.values())


def greenhouse_date(job):
    """Publication wins over updates; return the provenance with the value."""
    for field in ('first_published_at', 'first_published', 'updated_at'):
        if job.get(field):
            return job[field], field
    return None, 'unknown'


def listing_total(html, class_name='jobs-count', attribute='data-total'):
    """Read a declared HTML total by class token, independent of layout or attribute order."""
    from html.parser import HTMLParser

    class Count(HTMLParser):
        def handle_starttag(self, tag, attrs):
            fields = dict(attrs)
            if class_name in (fields.get('class') or '').split():
                value = (fields.get(attribute) or '').strip()
                if value.isdecimal():
                    totals.add(int(value))

    totals = set()
    parser = Count()
    parser.feed(html)
    parser.close()
    if len(totals) != 1:
        raise ValueError('parse_error: missing or conflicting listing total')
    return totals.pop()


def check_listing(ids, total):
    """Check the final enumeration, never count duplicate links as extra jobs."""
    ids = list(ids)
    if any(not str(i or '').strip() for i in ids) or len(set(ids)) != len(ids):
        raise ValueError('parse_error: missing or repeated job identity')
    if type(total) is not int or len(ids) != total:
        raise ValueError('count_mismatch: parsed IDs differ from advertised total')
    return len(ids)


def source_enabled(company, config):
    return company.get('active') is not False and config.get('active') is not False


def workday_id(job):
    """Preserve the existing local req convention; also retain the full source URL."""
    path = job.get('externalPath', '')
    for value in job.get('bulletFields') or []:
        if isinstance(value, str) and re.fullmatch(r'[A-Za-z]+-\d+', value) and re.search(
                '_' + re.escape(value) + r'(?:-\d+)?$', path):
            return value
    match = re.search(r'_([A-Za-z0-9]+)(?:-\d+)?$', path)
    return match.group(1) if match else path


def source_key(config):
    provider = config['provider']
    fields = ('host', 'tenant', 'site') if provider == 'workday' else ('slug',) if provider in ('greenhouse', 'ashby', 'lever') else ('endpoint', 'type', 'fetch_method')
    fields += tuple(k for k in ('division_query', 'listing_only') if config.get(k))
    return provider + ':' + json.dumps({k: config.get(k) for k in fields}, sort_keys=True, separators=(',', ':'))


def save_response(directory, run_id, config, request, data):
    """Immutable, source-bound raw response; never key evidence by company display name."""
    record = {'source_key': source_key(config), 'request': request, 'data': data}
    raw = json.dumps(record, ensure_ascii=False, sort_keys=True).encode()
    identity = hashlib.sha256((run_id + source_key(config) + json.dumps(request, sort_keys=True)).encode()).hexdigest()
    path = Path(directory) / (identity + '-' + hashlib.sha256(raw).hexdigest()[:16] + '.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError('Conflicting source cache')
    else:
        with path.open('xb') as stream:
            stream.write(raw)
    return str(path)


def read_response(path, config):
    record = json.loads(Path(path).read_text())
    if record['source_key'] != source_key(config):
        raise ValueError('Source identity mismatch')
    return record['data']


def workday_company(company, config, fetcher=fetch, cache_dir=None, run_id='run', prior=None,
                    *, settings=None, previous=None):
    """One company, all required variants, unchanged per-query caps; reusable locally/cloud."""
    from copy import deepcopy
    if not source_enabled(company, config):
        return {'source_key': source_key(config), 'variants': {}, 'jobs': [],
                'evidence': [], 'complete': False, 'skipped': 'inactive'}
    queries = workday_queries(settings)
    result = deepcopy(prior) if prior else {'source_key': source_key(config), 'variants': {}, 'jobs': [], 'evidence': []}
    if result['source_key'] != source_key(config):
        raise ValueError('Wrong company checkpoint')
    cap = min(3, max(1, int(config.get('pagination_max_pages') or 1)))
    seen = {j['externalPath'] for j in result['jobs']}
    # A verified division keyword enumerates that division across all job titles.
    if config.get('division_query'):
        queries = [config['division_query']]
    # Rotate after a blocked query. Prior-day results never supply today's coverage.
    previous = previous or {}
    if previous.get('source_key') == source_key(config):
        blocked = [q for q, v in previous.get('variants', {}).items()
                   if q in queries and v.get('incomplete_reason') == 'http_429']
        if blocked:
            # Once every query has had a turn, vary which one gets the first chance.
            # A final 429 would otherwise wrap to the same start on every run.
            variants = previous['variants']
            if set(variants) == set(queries) and all(v.get('attempt_finished') for v in variants.values()):
                start = queries.index(next(iter(variants))) + 1
            else:
                start = queries.index(blocked[-1]) + 1
            queries = queries[start:] + queries[:start]
    throttled = False
    blocked_reason = None
    transient = False
    for query in queries:
        if result['variants'].get(query, {}).get('attempt_finished'):
            continue
        if blocked_reason:
            result['variants'][query] = dict(pages=0, ids=[], complete=False, total_reported=None,
                attempt_finished=False, incomplete_reason='not_attempted_after_' + blocked_reason)
            continue
        if throttled:
            result['variants'][query] = dict(pages=0, ids=[], complete=False, total_reported=None,
                                             attempt_finished=False, incomplete_reason='deferred_429')
            continue
        stats = result['variants'].setdefault(query, {'pages': 0, 'ids': [], 'total_reported': None, 'complete': False})
        for page in range(stats['pages'], cap):
            url, body = list_request(config, query, page * 20)
            response = bounded_fetch(fetcher, url, body, retry=not stats.get('retried'))
            if response.get('retried'):
                stats['retried'] = True
            stats['pages'] += 1
            if not response['ok']:
                stats['incomplete_reason'] = response['error']
                error = response['error']
                # A denied or retired list URL is shared across the tenant's variants.
                # Query-specific empty results and page caps never stop the next query.
                cooldown = response.get('retry_after') and error in TRANSIENT
                if (error in DENIED or error in CONNECTION_ERRORS or cooldown or
                        (transient and (error in TRANSIENT or error == 'invalid_json'))):
                    blocked_reason = error
                transient = error in TRANSIENT or error == 'invalid_json'
                if cooldown:
                    stats['retry_after'] = response['retry_after']
                throttled = response.get('deferred', False)
                if throttled:
                    stats['retry_after'] = response.get('retry_after')
                    stats['resume_at'] = time.time() + retry_delay(stats['retry_after'])
                break
            transient = False
            data = response['data']
            if cache_dir:
                result['evidence'].append(save_response(cache_dir, run_id, config, body, data))
            try:
                parsed = workday_page(data, stats['ids'], stats['total_reported'])
            except (ValueError, AttributeError) as exc:
                stats['incomplete_reason'] = str(exc)
                break
            stats['ids'] += parsed['ids']
            stats['total_reported'] = parsed['first_total']
            stats['complete'] = parsed['complete']
            stats['incomplete_reason'] = parsed['reason']
            for job in data['jobPostings']:
                if job['externalPath'] not in seen:
                    seen.add(job['externalPath'])
                    result['jobs'].append(job)
            if parsed['complete'] or parsed['reason'] != 'remaining_or_page_cap':
                break
        stats['attempt_finished'] = True
        stats['unique_records'] = len(stats['ids'])
        if stats.get('incomplete_reason') == 'remaining_or_page_cap':
            stats['incomplete_reason'] = 'page_cap'
    result['complete'] = all(result['variants'][q]['complete'] for q in queries)
    return result
