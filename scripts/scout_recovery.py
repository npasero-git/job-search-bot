"""Local checkpoint recovery, not a scorer or a second queue. No network calls.

Caller owns the shared lock. Eligibility, source completeness and rubric judgments
remain agent work. Retain the existing checkpoint, receipts and their notes.
"""
import copy
import json
import math
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from ats_fetch import read_response, source_key

PREFIX = 'candidate_outcome:'
TERMINAL = {'evaluated', 'duplicate', 'excluded'}


class _Progress(dict):
    # Older decisions live in their original receipts. Keep a lookup for the
    # current process without copying years of decisions into every checkpoint.
    pass


def outcome_notes(progress, *, local_only=False):
    result = {} if local_only else dict(getattr(progress, 'history', {}))
    recorded = progress.get('candidate_outcomes') or {}
    if isinstance(recorded, dict):
        for sid, row in recorded.items():
            if isinstance(row, dict) and row.get('outcome') in TERMINAL | {'pending'}:
                result[sid] = dict(row, source_id=sid)
    for note in progress.get('notes', []):
        if isinstance(note, str) and note.startswith(PREFIX):
            row = json.loads(note[len(PREFIX):])
            result[row['source_id']] = row
    return result


def signal_history(runtime, day, signals):
    """Latest exact outcome since each alert arrived. Never infer resolution from prose."""
    history = {}
    for offset in range(7, -1, -1):
        stamp = (date.fromisoformat(day) - timedelta(days=offset)).isoformat()
        path = Path(runtime) / f'run-{stamp}-web-discovery.json'
        if not path.exists():
            continue
        for row in json.loads(path.read_text()).get('signal_outcomes') or []:
            if not isinstance(row, dict):
                continue
            key = row.get('signal_id')
            if not key and row.get('linkedin_id'):
                key = 'linkedin:' + str(row['linkedin_id'])
            if isinstance(key, str) and key in signals and signals[key] <= stamp:
                history[key] = dict(row, receipt_date=stamp)
    return history


def signal_gaps(signals, rows):
    """Check the saved handoff against the actual input IDs, including deferred alerts."""
    latest = {row['signal_id']: row for row in rows
              if isinstance(row, dict) and isinstance(row.get('signal_id'), str)}
    return [key for key in signals if key not in latest
            or type(latest[key].get('resolved')) is not bool
            or not all(isinstance(latest[key].get(k), str) and latest[key][k].strip()
                       for k in ('outcome', 'evidence'))]


def check_owner(runtime, owner_id):
    owner = json.loads((Path(runtime) / '.scout.lock/owner.json').read_text())
    if not owner_id or owner.get('owner_id', owner.get('run_id')) != owner_id:
        raise ValueError('Shared lock ownership required')


def load_progress(runtime, run_date):
    """Merge explicit unfinished identities across dates; never rebuild from today's fetch."""
    date.fromisoformat(run_date)
    runtime = Path(runtime)
    current = runtime / f'run-{run_date}-ats-progress.json'
    progress = json.loads(current.read_text()) if current.exists() else {
        'run_date': run_date, 'last_pass_completed': 'started', 'candidates': [],
        'pending_scoring_ids': [], 'scored_candidates': [], 'provider_results': [], 'errors': []}
    candidates, pending, terminal, warnings = {}, {}, {}, []
    unresolved, current_ids_with_notes = {}, set()
    # Receipts cover a missing checkpoint; checkpoints supply richer candidate metadata.
    paths = sorted(set(runtime.glob('run-*-ats.json')) | set(runtime.glob('run-*-ats-progress.json')),
                   key=lambda p: (p.name[4:14], not p.name.endswith('-ats.json')))
    for path in paths:
        observed = path.name[4:14]
        if observed > run_date:
            continue
        try:
            doc = json.loads(path.read_text())
            if not isinstance(doc, dict):
                raise ValueError('Not an object')
        except (ValueError, OSError) as exc:
            warnings.append(f'Unreconciled checkpoint/receipt {path}: {type(exc).__name__}')
            continue  # preserve/report the broken input; do not hide other valid work
        for sid, row in outcome_notes(doc).items():
            if observed == run_date:
                current_ids_with_notes.add(sid)
            if row.get('outcome') in TERMINAL:
                if row['outcome'] == 'excluded':
                    row.setdefault('first_observed_on', observed)
                terminal[sid] = row
            elif row.get('outcome') == 'pending':
                unresolved[sid] = row
                if row.get('reopened') and terminal.get(sid, {}).get('outcome') == 'excluded':
                    terminal.pop(sid)
        for row in doc.get('scored_candidates', []):
            sid = row.get('source_id')
            if sid and isinstance(row.get('score'), (int, float)):
                terminal[sid] = {'source_id': sid, 'outcome': 'evaluated',
                                 'reason': 'Previously persisted evaluation', 'evidence_path': str(path),
                                 'score': row['score']}
        ids = doc.get('pending_scoring_ids')
        if ids is None:
            # Old formats require explicit reconciliation, not fabricated pending identities.
            if 'progress' in path.name and doc.get('last_pass_completed') not in ('done', 'complete', 'completed', 'all', 'ALL_COMPLETE', 'all_passes_complete'):
                warnings.append(f'Legacy checkpoint lacks pending manifest: {path}')
            continue
        if not isinstance(ids, list) or any(not isinstance(s, str) or not s for s in ids):
            raise ValueError(f'Malformed pending manifest: {path}')
        for sid in ids:
            pending.setdefault(sid, observed)
        for row in doc.get('candidates', []):
            sid = row.get('source_id') or row.get('id')
            if not isinstance(sid, str) or ':' not in sid:
                warnings.append(f'Candidate metadata lacks canonical identity: {path}')
                continue
            row = dict(row, source_id=sid)
            if sid in pending:
                pending[sid] = min(pending[sid], row.get('first_pending_on', observed))
            prior = candidates.get(sid, {})
            merged = {**prior, **copy.deepcopy(row)}
            merged['observed_on'] = row.get('observed_on', observed)
            merged['first_observed_on'] = min(prior.get('first_observed_on', observed), row.get('first_observed_on', observed))
            # Keep source dates bound to their observation; never recompute "yesterday" from today.
            evidence = row.get('prior_evidence', []) + prior.get('prior_evidence', []) + [prior.get('detail_evidence'), prior.get('evidence')]
            merged['prior_evidence'] = list(dict.fromkeys(p for p in evidence if isinstance(p, str)))
            candidates[sid] = merged
    for sid, first in pending.items():
        candidates.setdefault(sid, {'source_id': sid, 'first_observed_on': first, 'observed_on': first})
        candidates[sid]['first_pending_on'] = first
    # Preserve today's collected candidates too; collection must explicitly append its pending IDs.
    current_ids = [c.get('source_id') or c.get('id') for c in progress.get('candidates', [])]
    progress['candidates'] = [candidates[sid] for sid in dict.fromkeys(current_ids) if sid in candidates]
    by_id = {c['source_id']: c for c in progress['candidates']}
    for sid in pending:
        by_id[sid] = candidates[sid]
    progress['candidates'] = list(by_id.values())
    progress['pending_scoring_ids'] = [sid for sid in pending if sid not in terminal]
    notes = [n for n in progress.get('notes', []) if not (isinstance(n, str) and n.startswith(PREFIX))]
    progress = _Progress(progress)
    progress.history = {sid: row for sid, row in terminal.items() if sid not in current_ids_with_notes}
    progress.prior_rows = {sid: candidates[sid] for sid in terminal if sid in candidates
                           and terminal[sid]['outcome'] == 'excluded'}
    active = current_ids_with_notes | set(progress['pending_scoring_ids'])
    progress['notes'] = notes + [PREFIX + json.dumps(row, sort_keys=True)
                                 for sid, row in {**unresolved, **terminal}.items() if sid in active]
    progress['errors'] = list(progress.get('errors', [])) + [w for w in dict.fromkeys(warnings) if w not in progress.get('errors', [])]
    return progress


def _comparison_value(field, value):
    """Ignore only a plain location label's wrapper. Preserve all source data."""
    if (field == 'location' and isinstance(value, dict) and set(value) == {'name'}
            and isinstance(value['name'], str) and value['name'].strip()):
        return value['name']
    return value


def add_candidates(progress, rows, *, reopen=None, prior=None):
    """Collector hook: append new work without erasing carried identities/dates/evidence."""
    indexed = {c['source_id']: c for c in progress['candidates']}
    terminal = outcome_notes(progress)
    if prior is None:
        prior = progress
    else:
        # Current decisions, including explicit reopenings, take precedence.
        terminal = {**outcome_notes(prior), **terminal}
    for row in rows:
        sid = row['source_id']
        decision = terminal.get(sid, {})
        reason = (reopen or {}).get(sid)
        old = indexed.get(sid) or getattr(prior, 'prior_rows', {}).get(sid, {})
        if decision.get('outcome') in TERMINAL:
            if not reason:
                # Review changes before lifting a prior exclusion. Fetch dates,
                # evidence paths and moving relative posting ages are not changes.
                if decision['outcome'] == 'excluded':
                    changed = [k for k in ('title', 'location', 'compensation', 'description_hash')
                               if old.get(k) and row.get(k)
                               and _comparison_value(k, old[k]) != _comparison_value(k, row[k])]
                    if changed:
                        note = 'check_changed_exclusion: ' + sid + ' ' + ', '.join(changed)
                        if note not in progress.setdefault('notes', []):
                            progress['notes'].append(note)
                continue
            if decision['outcome'] != 'excluded' or not isinstance(reason, str) or not reason.strip():
                raise ValueError('Reopening requires an exclusion and explicit evidence')
            decision = dict(source_id=sid, outcome='pending', reason=reason, reopened=True)
            progress.setdefault('notes', []).append(PREFIX + json.dumps(decision, sort_keys=True))
            terminal[sid] = decision
        merged = {**old, **copy.deepcopy(row)}
        merged['first_observed_on'] = min(old.get('first_observed_on') or getattr(prior, 'history', {}).get(sid, {}).get('first_observed_on') or progress['run_date'],
                                          row.get('first_observed_on') or progress['run_date'])
        merged['observed_on'] = progress['run_date']
        merged['prior_evidence'] = list(dict.fromkeys(p for p in row.get('prior_evidence', []) + old.get('prior_evidence', []) +
                                      [old.get('evidence'), old.get('detail_evidence')] if isinstance(p, str)))
        indexed[sid] = merged
        if sid not in progress['pending_scoring_ids'] and terminal.get(sid, {}).get('outcome') not in TERMINAL:
            progress['pending_scoring_ids'].append(sid)
    progress['candidates'] = list(indexed.values())


def urls(row):
    result = set()
    for key in ('listing_url', 'apply_url', 'listing_urls', 'apply_urls'):
        values = row.get(key) or []
        for value in ([values] if isinstance(values, str) else values):
            if value:
                p = urlsplit(value)
                # Keep query strings: some portals identify the requisition there.
                result.add(urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip('/'), p.query, '')))
    return result


def cached_posting(candidate, cache=None):
    """Find source-bound exact-row full-description fields; agent verifies completeness.

    Returns evidence for local review, NOT an assertion that an interview-ready JD
    or current live application check is complete. No text-length heuristic.
    """
    config = candidate.get('config')
    if not config:
        return {'reason': 'Missing source configuration; recover metadata before retrieval'}
    if candidate.get('full_jd') is False:
        return {'reason': 'Explicitly partial JD; missing sections require resolution'}
    req = candidate['source_id'].rsplit(':', 1)[-1]
    paths = [candidate.get('detail_evidence'), candidate.get('evidence')] + candidate.get('prior_evidence', [])
    failures = []
    for path in dict.fromkeys(p for p in paths if p):
        try:
            key = (str(path), source_key(config))
            if cache is None:
                data = read_response(path, config)
            else:
                if key not in cache:
                    cache[key] = read_response(path, config)
                data = cache[key]
            rows = data.get('jobs', [data.get('jobPostingInfo', data)]) if isinstance(data, dict) else data
            if not isinstance(rows, list):
                raise ValueError('Unrecognized saved response')
            for row in rows:
                if not isinstance(row, dict):
                    continue
                identifiers = [row.get(k) for k in ('id', 'Id', 'id_icims', 'jobReqId')]
                if req not in [str(value) for value in identifiers if value is not None]:
                    continue
                provider = config['provider']
                keys = {'greenhouse': ('content',), 'ashby': ('descriptionHtml', 'descriptionPlain'),
                        'workday': ('jobDescription',),
                        'lever': ('description', 'descriptionPlain', 'lists', 'additional', 'additionalPlain', 'opening', 'openingPlain')}.get(provider, ())
                if provider == 'custom' and row.get('Id') is not None:
                    keys = ('ExternalDescriptionStr', 'ExternalResponsibilitiesStr', 'ExternalQualificationsStr')
                if provider == 'custom' and row.get('id_icims') is not None:
                    keys = ('description', 'basic_qualifications', 'preferred_qualifications')
                fields = {k: row[k] for k in keys if isinstance(row.get(k), (str, list)) and row[k]}
                if provider == 'lever' and not (row.get('description') or row.get('descriptionPlain')):
                    fields = {}
                if fields and not row.get('truncated') and row.get('full_jd') is not False:
                    return {'evidence_path': path, 'fields': fields, 'row': row,
                            'reason': 'Cached exact first-party description available for local review'}
        except (ValueError, OSError, KeyError, TypeError) as exc:
            failures.append(f'{path}: {type(exc).__name__}')
    return {'reason': 'No supported complete-description fields verified locally; inspect saved detail before any fetch',
            'cache_errors': failures}


def reconcile(progress, seen, ledger):
    """Plan local review versus missing evidence; no score, eligibility, or age guesses."""
    items = seen.get('seen_job_ids', []) if isinstance(seen, dict) else seen
    known = {s if isinstance(s, str) else (s.get('id') or s.get('source_id')) for s in items}
    roles = ledger['roles']
    url_index = {}
    for role in roles:
        known.update(role.get('source_ids', []))
        for url in urls(role):
            url_index[url] = role
    outcomes, ready, needs, cache = {}, [], [], {}
    candidates = {c['source_id']: c for c in progress['candidates']}
    for sid in dict.fromkeys(progress['pending_scoring_ids']):
        c = candidates.get(sid, {'source_id': sid})
        equivalent = next((url_index[u] for u in urls(c) if u in url_index), None)
        if sid in known or equivalent is not None:
            outcomes[sid] = {'outcome': 'duplicate', 'reason': 'Existing exact ID' if sid in known else 'Existing exact listing/apply URL',
                             'equivalent_source_ids': equivalent.get('source_ids', []) if equivalent else [sid]}
            continue
        cached = cached_posting(c, cache)
        item = {'source_id': sid, 'candidate': c, 'cached': cached}
        (ready if 'fields' in cached else needs).append(item)
    carried = sorted([x for x in ready if x['candidate'].get('first_pending_on', progress['run_date']) < progress['run_date']],
                     key=lambda x: x['candidate']['first_pending_on'])
    fresh = [x for x in ready if x not in carried]
    ordered = []
    # Alternate, beginning with old ready work; do not let fetch retries block either group.
    for i in range(max(len(carried), len(fresh))):
        if i < len(carried): ordered.append(carried[i])
        if i < len(fresh): ordered.append(fresh[i])
    return {'outcomes': outcomes, 'ready': ordered, 'needs_evidence': needs,
            'carried_ready_ids': [x['source_id'] for x in carried]}


def _evaluation_saved(path, sid, score):
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError, TypeError):
        return False
    def contains(value):
        if isinstance(value, dict):
            if value.get('source_id', value.get('id')) == sid and value.get('score', value.get('reviewed_score')) == score:
                return True
            return any(contains(v) for v in value.values())
        return isinstance(value, list) and any(contains(v) for v in value)
    return contains(data)


def finish_progress(progress, outcomes):
    """Finalizer hook: require an honest explicit outcome for EVERY unfinished ID."""
    result = copy.deepcopy(progress)
    required = set(progress['pending_scoring_ids'])
    if set(outcomes) != required:
        raise ValueError('Every pending identity requires exactly one outcome; counts are insufficient')
    prior = outcome_notes(progress, local_only=True)
    for sid, supplied in outcomes.items():
        row = dict(supplied, source_id=sid)
        if row.get('outcome') not in TERMINAL | {'pending'} or not str(row.get('reason', '')).strip():
            raise ValueError('Outcome and specific reason required')
        if row['outcome'] == 'evaluated':
            score = row.get('score')
            if type(score) not in (float, int) or not math.isfinite(score) or not 0 <= score <= 100 or not _evaluation_saved(row.get('evidence_path'), sid, score):
                raise ValueError('Evaluation requires a matching exact-ID score in persisted JSON review/receipt evidence')
        if row['outcome'] == 'excluded' and not row.get('policy_reference'):
            raise ValueError('Exclusion requires current policy reference and reason')
        if row['outcome'] == 'pending' and prior.get(sid, {}).get('reopened'):
            row['reopened'] = True
        prior[sid] = row
    result['pending_scoring_ids'] = [s for s in progress['pending_scoring_ids'] if outcomes[s]['outcome'] == 'pending']
    result['notes'] = [n for n in result.get('notes', []) if not (isinstance(n, str) and n.startswith(PREFIX))]
    result['notes'] += [PREFIX + json.dumps(row, sort_keys=True) for row in prior.values()]
    # Preserve historical format warnings for review, without failing each new run forever.
    legacy = 'Legacy checkpoint lacks pending manifest: '
    current_errors = [e for e in result.get('errors', []) if not (
        isinstance(e, str) and e.startswith(legacy) and
        Path(e[len(legacy):]).name[4:14] < result['run_date'])]
    result['partial'] = bool(result['pending_scoring_ids'] or current_errors or
                             any(r.get('complete') is False for r in result.get('provider_results', [])))
    counts = {state: sum(x['outcome'] == state for x in outcomes.values()) for state in ('evaluated', 'duplicate', 'excluded', 'pending')}
    result['notes'].append('Recovery outcomes this pass: ' + json.dumps(counts, sort_keys=True))
    return result


def persist_progress(runtime, progress, owner_id):
    """Atomic collector/finalizer write with an identity-loss guard and owned lock."""
    runtime = Path(runtime)
    check_owner(runtime, owner_id)
    disk = load_progress(runtime, progress['run_date'])
    terminal = {s for s, v in outcome_notes(progress).items() if v.get('outcome') in TERMINAL}
    represented = set(progress['pending_scoring_ids']) | terminal
    if set(disk['pending_scoring_ids']) - represented:
        raise ValueError('Write would silently drop unfinished identities')
    if set(progress['pending_scoring_ids']) - {c['source_id'] for c in progress['candidates']}:
        raise ValueError('Pending candidate metadata/stub missing')
    path = runtime / f"run-{progress['run_date']}-ats-progress.json"
    fd, temp = tempfile.mkstemp(prefix='.recovery-', dir=runtime)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(progress, f, indent=2); f.write('\n'); f.flush(); os.fsync(f.fileno())
        check_owner(runtime, owner_id)
        os.replace(temp, path)
        if json.loads(path.read_text()) != progress:
            raise ValueError('Checkpoint readback mismatch')
    finally:
        if Path(temp).exists(): Path(temp).unlink()
