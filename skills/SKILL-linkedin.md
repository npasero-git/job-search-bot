---
name: job-scout-linkedin
description: Triage LinkedIn alerts and a bounded general search for recent new-job emails into first-party discovery signals.
---

Follow AGENTS.md Unattended access before taking the lock. Use the mail connector only. Leave messages in place until the archive requirements below are met. Record any blocked archive.

## Success criteria

Account for every configured alert search and selected message within the approved scope. Verify saved signals, unresolved items, processed IDs and receipt before any permitted inbox cleanup. One bad message must not end the rest of the review. Record truncation or blocked access separately from a verified empty result.

# Job-Alert Emails

Workspace: {{WORKSPACE}}. Read its AGENTS.md, settings, profile and rubric; acquire the shared lock before reading mutable state. Use Runtime/main for state and receipts.

If email_enabled is false, report disabled without querying email. Otherwise verify actual search/read tools and canonical write access first. Missing capability or malformed input is an error, not an empty inbox.

## Collect

Read companies.json, linkedin-processed.json and email-alert-sources.json. The public starter uses two searches: LinkedIn job alerts, and recent new-opening emails selected by job-alert subject phrases across other senders. Use only the approved gmail_query, source max_threads and total limit; retain the time window. Do not turn the general alert search into an unrestricted inbox search. Overlapping searches deduplicate by message ID.

Review sender/subject/snippet first where the connector exposes them; skip obvious replies, application updates and unrelated mail before fetching bodies. Read bodies only for plausible new-opening alerts. Use the same general job-block extraction for non-LinkedIn messages; no employer-specific sender registry or parser is required. Subject wording can miss some alerts; adjust the small generic phrase set only from observed examples, without building a company-by-company rules catalog.

Inspect every selected message's actual sender and subject and confirm it announces new openings. Recruiter replies, application status, newsletters and account notices do not qualify merely because they share a sender. Parse full MIME text/plain, or decoded HTML if necessary; missing/truncated content remains unprocessed and unarchived.

Extract title, employer, location and job URL per job block. Do not assume fixed line offsets: badges, salary lines and connections may intervene. Canonicalize LinkedIn links to https://www.linkedin.com/jobs/view/{id}/ and remove tracking/auth parameters. For employer redirects, decode a clearly embedded job destination locally rather than following a tracking/unsubscribe link. Preserve actual source identity; never invent a LinkedIn ID. Partial parse failure leaves the message unprocessed/unarchived.

Use configured title gates and plausible profile fit. Apply the rubric's abbreviation guidance to includes and exclusions alike; keep original titles. A plausible generic or abbreviated title with sparse alert text is a lower-priority scope-resolution signal, not evidence of poor fit merely because the email omits responsibilities. Explicitly wrong functions still fail. Employer familiarity is not proof of fit, and unfamiliarity is not an exclusion. Broad location labels are unresolved, not reasons to discard a promising signal. Repeated generic titles across employers are not staffing evidence. Unknown companies remain signals, not activated sources.

## Persist Before Archive

Write qualifying signals to URGENT-LINKEDIN-LEADS.md with signal date, source ID/URL, title, employer, location, source and concise possible fit/uncertainty. No scores or lead files. Never mutate companies.json or DISCOVERY-ACTIONS.json here.

Retain unresolved stubs until an explicit per-signal downstream outcome or their original seven-day signal expiry; a newer completed discovery run alone does not prove they were handled. Merge by exact ID/URL; never suppress a new ID solely because its title matches an older one. Do not discard signals on a zero-message run or reset their dates. Count newly written and retained stubs separately. Signal expiry is separate from posting-age eligibility.

Before merging, use `scout_recovery.signal_history(runtime, day, signals)` from `tools/`. Map each unexpired stub’s `linkedin:<posting ID>` or exact source URL to its original ISO date in `signals`. Read the latest individual outcome and linked evidence. Retire only an explicitly settled signal with supporting evidence and no newer conflict. Require `resolved=true` on structured outcomes. Check legacy prose individually. If a receipt is unreadable, keep affected stubs and continue independent work. A stale, closed or duplicate listing settles the alert only if the match is confirmed. Keep unconfirmed alerts even if a note starts with “stale”. Record retired IDs and reasons in the receipt. Never retire a group from a count.

Write stubs, then follow AGENTS.md Unfinished leads. Index new or missing open signals with their original dates, clean public URLs and next verification step. Preserve later progress and avoid reopening settled alerts. Verify both writes before updating processed-message state for successfully parsed alerts and writing run-YYYY-MM-DD-linkedin.json. Preserve previous same-day receipts. Include status COMPLETE/PARTIAL/ERROR, emails_processed, jobs_extracted, passed_title_gate, urgent_stubs_written, retained_stubs, source_resolution_signals, skipped_exclusions and errors, even on zero-result or failed runs. Record skipped exact IDs/URLs and concise reasons in the existing exclusions/notes fields. Distinguish raw card appearances from unique role IDs so repeated cards are not counted as additional leads. No new tracking registry. Read back all durable outputs before marking success.

Only if both tools.archive_email and that source's archive_after_processing authorize it, remove INBOX from the exact successfully processed message IDs. Never send, delete or archive unrelated messages in the same thread. Archive failure is recorded, not fatal and not silently successful; do not repeat failing mutations. Release the owned lock on all exits.
