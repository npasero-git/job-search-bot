"""One open-role index shared by the scouts and daily review."""
import json
import os
from datetime import date
from pathlib import Path
import tempfile

from scout_recovery import check_owner, outcome_notes, TERMINAL

FILE = 'unfinished-leads.json'


def _validate(rows):
    if not isinstance(rows, dict):
        raise ValueError('Expected leads keyed by exact source ID')
    for key, row in rows.items():
        if not isinstance(key, str) or not key.strip() or not isinstance(row, dict):
            raise ValueError('Missing lead identity')
        for field in ('company', 'title', 'first_seen', 'blocker', 'next_step'):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError(f'{key}: missing {field}')
        date.fromisoformat(row['first_seen'])
        refs = row.get('sources')
        if not isinstance(refs, list) or not refs or not all(isinstance(x, str) and x.strip() for x in refs):
            raise ValueError(f'{key}: missing source reference')
        if not isinstance(row.get('url', ''), str):
            raise ValueError(f'{key}: invalid URL field')


def read(runtime, owner):
    check_owner(runtime, owner)
    rows = json.loads((Path(runtime) / FILE).read_text())
    _validate(rows)
    return rows


def update(runtime, owner, rows=None, closed=None):
    """Merge a batch. closed maps only settled IDs to their saved decision references."""
    current = read(runtime, owner)
    rows = {} if rows is None else rows
    closed = {} if closed is None else closed
    _validate(rows)
    if not isinstance(closed, dict) or any(not isinstance(ref, str) or not ref.strip()
                                          for ref in closed.values()):
        raise ValueError('A saved disposition reference is required')
    if rows.keys() & closed.keys():
        raise ValueError('Conflicting outcomes for one lead')
    merged = {k: v for k, v in current.items() if k not in closed}
    for key, row in rows.items():
        old = current.get(key, {})
        merged[key] = {**old, **row,
                       'first_seen': min(old.get('first_seen', row['first_seen']), row['first_seen']),
                       'url': row.get('url') or old.get('url', ''),
                       'sources': list(dict.fromkeys(old.get('sources', []) + row['sources']))}
    if current == merged:
        return current
    path = Path(runtime) / FILE
    fd, tmp = tempfile.mkstemp(dir=runtime, prefix='.unfinished-')
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(merged, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        if read(runtime, owner) != current:
            raise ValueError('Unfinished leads changed during merge')
        os.replace(tmp, path)
        if read(runtime, owner) != merged:
            raise ValueError('Unfinished leads readback failed')
    finally:
        Path(tmp).unlink(missing_ok=True)
    return merged


def sync_ats(runtime, owner, progress, outcomes=None):
    """Only reconcile exact IDs represented in the saved checkpoint."""
    day = progress['run_date']
    ref = f'run-{day}-ats-progress.json'
    check_owner(runtime, owner)
    saved = json.loads((Path(runtime) / ref).read_text())
    if saved != progress:
        raise ValueError('Save the current ATS checkpoint before the shared handoff')
    notes = outcome_notes(progress, local_only=True)
    # A previous decision must not close a later follow-up on that same requisition.
    closed = {key: ref for key in (outcomes or {}) if notes.get(key, {}).get('outcome') in TERMINAL}
    by_id = {c['source_id']: c for c in progress['candidates']}
    rows = {}
    for key in progress['pending_scoring_ids']:
        c = by_id.get(key, {})
        reason = notes.get(key, {}).get('reason') or 'Interrupted before evaluation'
        rows[key] = dict(company=c.get('company') or 'Verify employer', title=c.get('title') or key,
                         first_seen=c.get('first_observed_on') or c.get('first_pending_on') or day,
                         url=c.get('listing_url') or c.get('apply_url') or '', sources=[ref],
                         blocker=reason, next_step='Check saved evidence, recover missing detail if needed, then evaluate this exact ID.')
    return update(runtime, owner, rows, closed)
