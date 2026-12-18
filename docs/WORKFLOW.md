# Workflow Contracts

## Installation And Task Setup

These are instructions for the setup agent; keep the user conversation in WELCOME concise. Do not recite this checklist during onboarding.

1. **Bootstrap from the whole package.** For a GitHub-link request, obtain the complete repository using the host's supported download or Git tools and permitted network access. Read AGENTS.md and this section before running setup, then guide the user through docs/WELCOME.md. A web-page excerpt is not a downloaded package. Verify scripts/config/skills/docs are present; extract a ZIP before using it. If downloading is unavailable, explain the specific limitation and ask the user to download/extract the repository and connect that folder. Do not bypass a network denial. Downloads may hold the source package, but is not the ongoing private workspace. Check for an available Python 3.10+ interpreter; prefer a compatible existing or host-provided runtime. If unavailable, resolve the prerequisite with the user before installation. Keep version/command details out of onboarding unless they require user action.
2. **Establish one durable destination.** Offer a user-owned folder such as Documents/Employment/Job Scout and reuse the user's selection. Resolve the actual absolute path on the user's computer, not a cloud shell's home directory. Do not silently choose Downloads, an app's internal folder, a temporary directory, isolated worktree or session storage. An execution sandbox is fine if its file access demonstrably maps to the chosen durable folder. A familiar-looking pathname alone is not proof. Initialize only the scout subtree, not an unsolicited replica of someone's entire Employment structure; never overwrite an existing workspace.
3. **Verify access before installation.** Use the host's supported local-file/execution connection to create, read back and remove a uniquely named harmless probe in the selected parent/destination without modifying existing files. Explain and obtain the specific folder/tool approval if required. The setup script must execute against that verified host folder or verified durable mount; don't run it in a cloud shell and present that shell's output as a local installation. If access is denied/unavailable, stop dependent work and resume at the same path after resolution. No fallback workspace, copied runtime, broad permission disabling or destructive folder reconnection. The path validator prevents relative/checkout destinations; it cannot establish host-to-cloud storage mappings.
   **Preview before configuration.** After these checks, show the selected durable destination, the actual project/folder connection, Bots 1–3 and their outputs, existing settings/files to preserve, and any required user action. Fold this into the existing review of preferences rather than creating another approval round. Recommend a folder-backed local project/connection. A projectless bootstrap chat can prepare files at the same explicitly selected, verified destination; it is not proof of a registered project or unattended readiness. Do not silently create a replacement runtime in app-managed storage.
4. **Install and validate once.** Run init with the verified absolute destination, fill reviewed settings, validate, and read back the installed instructions/profile/state. Review both title inclusions and exclusions for the user’s target roles. Offer titles.semiconductor_exceptions only for relevant product searches. An empty or omitted workday_queries list uses titles.include. Agree on any additional terms with the user. Review source-specific role/geography restrictions rather than assuming every starter connection covers every profession or country. All runtime paths and task prompts must point to that same workspace. Installed stage instructions/helpers run independently of the downloaded package; retain the package for maintenance or download it again later. Local setup and synthetic checks do not prove unattended access. Creating directories or cloning the package does not register an app project. In Codex, inspect currently supported project tools: reuse the correct registered local folder project; if registration is unavailable, give the user one concrete Add/Edit project folder step after the destination exists, then verify it. Git is not required for the private workspace. Creating a projectless chat is not a substitute for connecting that folder. In Cowork, use its supported folder connection and verify the actual host/mount mapping; do not impose Codex terminology or assume the same internal storage. Never edit app databases or delete old projects/connections as an installer workaround.
5. **Register tasks after the supervised trial and authorization.** scripts/setup.py creates files, not chats, agents or schedules. Use the host's supported scheduling action, when available, for one task per enabled stage; inspect existing tasks before adding duplicates. Point each task at the same verified private workspace. In its prompt explicitly read that workspace’s AGENTS.md and call the installed stage file directly, even on hosts that do not auto-load project instructions. Use local/project mode rather than separate Git worktrees when available. If the scheduler cannot be configured from chat, provide the exact prompts, folder, order and schedule for the user to enter. Do not claim tasks exist without readback. Do not launch all scouts simultaneously during installation.
6. **Check the scheduled execution context.** Test each configured stage's access to the same durable files/shared lock and required tools, sequentially, before relying on overnight operation. A grant in the setup chat does not establish permission in a new run. Verify the saved task/project folder and the actual default working folder in a new or resumed task without forcing a command-level working-directory override. A renamed/moved project or chat may retain an old execution folder; recheck after changes. For mounted folders, confirm a subsequent task can reopen saved evidence using the recorded paths and acquire the same lock. If the mount name changes, verify the mapping before use. The bootstrap chat may still be in Downloads; verification concerns the configured task context. If tools are unavailable, report the actual missing capability; do not invent an access denial. Do not enable recurring work until the shared-folder contract is verified. Resolve interactive permissions during supervised setup, before scheduling. Confirm a blocked lookup can be recorded and the next stage can acquire the released lock without user intervention. Verify least-privilege file/network/connector permissions, including separate email archiving consent, and report approvals that require user interaction. Inspect the first scheduled cycle for completed handoffs. If the current host cannot provide the shared filesystem/atomic locking contract, report that limitation rather than creating independent state or silently converting to a cloud architecture.

Host interfaces change. Use supported tools and current official guidance instead of fixed menu instructions or assumptions about permission inheritance. [ChatGPT/Codex scheduled-task guidance](https://learn.chatgpt.com/docs/automations?surface=app) distinguishes local project/worktree execution and unattended permissions. [Cowork scheduling](https://support.claude.com/en/articles/13854387-schedule-recurring-tasks-in-claude-cowork) and [local-file access](https://support.claude.com/en/articles/15520349-use-claude-cowork-on-web-desktop-and-mobile) distinguish cloud execution from access to connected computer folders. Cloud execution does not guarantee local access with the desktop app closed. Verify the user's actual plan/settings and access route; no universal promise of cloud-only or computer-off operation.

### Setup Commands And Review Handoff

From the complete package, use the verified interpreter and replace the example destination with the user's confirmed absolute path:

```sh
python3 scripts/setup.py init --workspace /absolute/private/job-scout
# Fill Instructions/settings.json in that workspace from the reviewed wizard answers.
python3 scripts/setup.py validate --workspace /absolute/private/job-scout
```

Do not run init over an existing workspace; follow Updating An Existing Workspace below. These commands are for the setup agent or an optional manual installation, not prerequisites the user must perform before the wizard.

Use a synthetic example first. Ask before a small supervised live search. During the guided trial, show the actual Leads/Yes path and walk through one lead's fit, gaps and unknowns. Explain where run reports show completed, partial, blocked or skipped coverage; a missing report is not zero results. Confirm the timezone, desired delivery time, enabled stages and each stage's actual schedule. Prefer finish-based sequencing if supported; otherwise stagger starts using observed durations plus a buffer. Gates do not queue skipped runs, and a due ATS sweep may proceed independently after upstream failure. Include any remaining user setup steps and how to request preference/rubric revisions. Review the first scheduled cycle before claiming dependable daily operation.

## Shared Behavior

Run the approved stages in order. With email enabled, run email alerts first, then web discovery and company job boards. With tools.email_enabled=false, omit the email task and start with web discovery at its approved cadence. Missing access to an enabled inbox does not disable the email gate. All stages share one lock and durable paths. A blocked stage does not claim it ran; a due ATS sweep can work independently of a stalled signal stage. Catch-up runs should be sequential.

When enabled, use the approved alert searches for LinkedIn and other new openings. Leave email access and archiving off unless separately authorized. For archiving, check both tools.archive_email and the individual source’s archive_after_processing flag. If stages use different hosts, verify they share the same durable workspace and lock; do not maintain divergent state.

The public prompts preserve first-party verification, source-bound evidence, bounded Workday variants, custom-source contracts, exact-ID deduplication, publication precedence, unknown-date manual checks, broad retrieval before location decisions, compact score calculations, existing caps, technical repair and partial coverage reporting.

## Created Workspace And Bot Outputs

Initialization creates this structure inside the selected private folder automatically:

```text
Job Scout/
  AGENTS.md
  Instructions/          Stage instructions, settings, profile and rubric
  Runtime/main/          Shared source configuration, queues and tracking
    unfinished-leads.json  Open signals and roles across all three stages
  Leads/
    Yes/                 Qualifying leads and promising unresolved manual checks
    No/                  Scored nonmatches or hard-skill failures
    WIP/                 Reserved for applications the user actually starts
    .archive/            Hidden historical, closed, stale and duplicate records
  .archive/run-receipts/  Hidden copies of superseded same-day run reports
  tools/                 Installed retrieval and persistence helpers
```

The folders exist before the first scout run. Setup seeds source configuration and empty processing/role-tracking state; it does not generate pretend leads. Signals, run reports, checkpoints and retrieved evidence are created as the corresponding work happens. All stages use this same workspace and shared lock.

| Stage | What it saves |
| --- | --- |
| 1. Email alerts | Signals, processed-message IDs and a run report in Runtime/main; no scored leads |
| 2. Web discovery | Verified source/job actions in the shared queue and a run report; promising unresolved exact roles may get a Manual Check file in Leads/Yes |
| 3. ATS | Role briefs linked to separate full Markdown JDs in Yes/No, source evidence, role/duplicate tracking, coverage and run reports |

Yes uses the user's configured review threshold, subject to eligibility and evidence checks. Unscored manual checks are labeled explicitly. There is no Maybe queue. Scouts do not move a lead to WIP merely because it looks attractive, or infer that an application was submitted. Each role brief links to a separate employer-text-only Full JD.md; status and fit stay in the brief, calculations/diagnostics in run records. Companions are not additional leads. The existing write_lead helper requires an exact source_id and employer Markdown in description, checks nonempty text for full_jd, and writes/readbacks the pair before success. Supply full_jd=True explicitly for an unscored complete capture; otherwise available text is labeled Partial JD. Structural validation cannot prove semantic completeness: the retrieving agent must compare with the actual posting. Reuse a matching orphan JD after interruption; conflicting text needs source/version review, never silent overwrite. Startup does not create resumes, applications or unrelated employment records.

## Runtime Files

- companies.json: public source configuration plus private user selection and local source history.
- URGENT-LINKEDIN-LEADS.md / linkedin-processed.json: signals and parsed message IDs; never scored-job identities.
- DISCOVERY-ACTIONS.json: version 1/actions with stable ID, action/status/target_skill, source evidence, dates, attempts and notes.
- seen-jobs.json: seen_job_ids for scored exact identities.
- role-ledger.json: version 1/roles, source_ids/listing_urls, product/req identity, first_seen/last_seen, score/priority, disposition and lead_file_path.
- run-YYYY-MM-DD-STAGE.json: status, gate evidence, actual work, errors, outputs and relevant score/coverage details.
- run-YYYY-MM-DD-ats-state.json: complete/broken/incomplete/truncated company sets and partial status for fallback.
- run-YYYY-MM-DD-ats-progress.json: run identity, pass, partial candidates and evidence for resumption.

Action states are open/retry/verified/manual_check/consumed/ignored/failed/expired. ATS consumes only unexpired verified add_ats_source or verify_exact_job actions targeted to ATS. Each consumed source must exist in ats after readback. Historical replacements/retirements explain old actions without restoring dead connections.

## Persistence And Failure

Hold the lock across read/decision/write. Save source evidence and lead before marking its identity processed. Read back persisted files before email archiving. Preserve same-day receipts. A partial write is recoverable work, not a successful run; on resumption reconcile the saved lead/identity before repeating writes. Never recreate applied or archived roles based solely on a missing old path.

Source failures go to existing repair actions. A repair may change only a deterministic first-party fetch configuration after verification, preserving old config and history. It cannot change scoring, company priority, exclusions or budgets. Do not count failed retrieval as a zero-yield probation attempt.

## Verification Limits

Developer checks: run `python3 -m unittest discover -s tests -v` from the repository. Tests are offline development checks, not steps for scheduled scouts.

Offline tests cover setup, lock ownership, arithmetic, source identity, bounded pagination, publication handling and synthetic persistence. They do not test live email mutation, every current career endpoint, unattended scheduling or model interpretation accuracy. Source notes are contracts to verify, not guarantees of current availability.

## Updating An Existing Workspace

Between runs, hold the shared lock while merging changes. Preserve user settings, source choices, exclusions, history and unfinished work. Never rerun initialization over an existing workspace. Update the installed AGENTS.md, skills and matching helpers together, retaining the verified workspace paths. Merge new direct connections only for employers the user wants to track. Fresh installs allow verified additions for empty starter entries. On upgrade, preserve existing signal_only restrictions. If the user wants previously unconnected starter employers to be eligible, change only the approved empty entries to full. Never reset all modes. Report unsupported routes and keep their history. Check the installed files and helper imports, then release the lock before validation.

Setup copies skills and the rubric to Instructions, source examples to Runtime/main and helpers to tools. Keep that workspace outside the checkout. Initialization installs no connectors or schedules. Verify a supervised run before enabling recurring work.
