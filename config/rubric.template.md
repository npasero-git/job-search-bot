# Fit Rubric

Read settings.json and candidate-profile.md. This is a customizable starting rubric, not a universal hiring model. Settings own the user's weights and choices; this file owns interpretation. Only supported experience establishes qualifications. Fit, eligibility, freshness and attraction are separate.

Starting weights: required 40, preferred 20, domain 15, trajectory 10, scope 10, company 5. Five-point increments are a starting design, not a restriction on customized weights, ratings or exact proration. Weights total 100, with required+domain positive. Do not change policy during a scout run.

## Eligibility

Apply configured title, company, compensation, employment and work-authorization constraints. For matching only, normalize clear whole-word abbreviations in both observed titles and configured include/exclude terms (tools/ats_fetch.py normalize_title handles Sr., Jr. and Mgr.). Preserve the employer's original title. Other abbreviations need supporting role context, not a growing guessed synonym list: PM/TPM can mean product, program or project management, and abbreviations in other professions can be equally ambiguous. A plausible ambiguous title gets a bounded first-party responsibility check, not automatic acceptance or rejection. Never expand away an exclusion or infer seniority/ownership from an acronym alone. Use the role's actual mandate, not colleagues' titles. Ordinary PM/Technical PM/opaque IC labels and low minimum tenure are not inherently junior. Apply the optional semiconductor title exceptions only when titles.semiconductor_exceptions is enabled and the role has genuine product ownership. Leadership without direct reports is not people management.

Retrieve broadly within configured countries, then verify actual work options. Resolve missing, country-only, multi-location and unclear remote labels from first-party details, including residency and mandatory offices. Headquarters or the first city cannot decide. A verified acceptable option can pass; promising unresolved options remain Review/manual checks. Soft preferences are not hard gates; exceptions require the user's choice, not assumed willingness to relocate.

For disclosed base pay, reject only when its upper bound is below the configured floor in the same currency/pay period. Unknown pay/floor stays unverified; never substitute total compensation for base. Do not annualize contracts or convert currency without checking terms and stating assumptions. Pay is feasibility and decision context, not fit points or proof of scope.

Prefer the original publication date over updates. When a detail page lacks it, check readily available first-party search/structured metadata within the existing budget; email, update and retrieval dates do not replace a known original date. Unknown dates remain unknown. Exact IDs, first-seen history and applied/rejected/archived dispositions do not reset on retrieval.

Normal new-role intake includes ages 0 through freshness_days. A newly encountered role beyond that window but no older than older_review_days can enter **Review** only with a fresh discovery signal, a live exact first-party posting, a complete JD, concrete evidence of fit, all other eligibility gates satisfied, and an unchanged fit score at/above older_review_threshold. A recent alert does not make the posting recent. Show actual age and why the older role warrants review; never inflate the score or mark it Apply-ready solely by passing this exception. Beyond the older window, or without that evidence, do not surface a new scored lead. Preserve historical dispositions and existing record retention independently.

Starting defaults are 10 days normally, up to 30 days for strong matches scoring 80+, all configurable during onboarding. Set older_review_days equal to freshness_days to disable the extension. Older settings without these optional keys keep the normal window only. Missing full JD caps provisional scores at 60; do not invent a score for an access-only check.

## Evidence Ratings

These fixed reference scales separate evidence judgments from customizable weights. A/50, B/25, D/15, T/10, S/10 and K/5 are fractions multiplied by settings.weights. Raw ratings are not weighted contributions. Changing weights does not change these scales. Changing deductions or hard gates requires a coordinated rubric/helper update, separately from weight customization.

### A: Required Qualifications, Raw 0–50

Start 50; subtract 3 per distinct close miss and 20 per genuinely missing required capability; floor zero. Re-read each clause against evidence. Respect OR alternatives and tenure scope. Working knowledge/familiarity does not mean prior ownership unless explicitly required. Meeting an alternative is not overall domain fit. Charge each missing capability once, not repeatedly for paraphrases. Raw A<=15 remains Skip regardless of weights or interest.

Coursework, advisory work and personal projects support actual literacy/applied work, not invented shipped outcomes. Do not erase genuine software/AI evidence because another domain is stronger. Missing explicitly required hands-on production ownership cannot be rescued by an aspirational narrative; apply the clause, not a keyword gate.

### B: Preferred Qualifications, Raw 0–25

Include explicit preferences embedded anywhere in the JD. Do not invent preferences from its domain. Count distinct criteria; preserve alternatives and do not multiply examples. Genuine partial evidence counts half. Retain a compact met/partial/missing tally.

| Coverage | Raw B |
| --- | --- |
| 60%+ |20–25|
| 40–59% |12–19|
| 20–39% |5–11|
| Below 20% |0–4|

Only a complete JD with no explicit preferences qualifies for B=null, preferred_status=absent and exact proration below. No neutral/free points. Incomplete/unclear evidence is preferred_status=unknown, not absence. Do not remove unmet criteria or unknown candidate evidence from denominators. For a useful provisional score with unknown preferences, B=null contributes zero as an unverified lower bound and the final score is capped at 60; prefer unscored review when substantive evidence is missing.

### D: Domain Fit, Raw 0–15

Assess the actual product, customers and decisions against demonstrated experience. Strong direct evidence generally supports 12–15; concrete credible transfer with a meaningful ramp 7–11; weak/limited transfer 0–6. These are guides, not gates. Explain the bridge. Generic PM skills, interest or an employer's AI/platform label do not establish fit. Never add another generic domain penalty. Retain independently required specialist deductions, but do not use D as another fixed deduction for that same clause. Strong overall transfer can coexist with a missing specialist capability.

### T: Trajectory And Interest, Raw 0–10

Use the user's desired direction, separately from existing experience in D. Include directional interest here without an extra bonus. An attractive pivot can still fail required qualifications. Do not infer user preferences from a resume or employer prestige.

### S: Actual Role Scope, Raw 0–10

Assess authority over problems, vision, roadmap, product economics, lifecycle and cross-team tradeoffs. Broad end-to-end ownership generally supports 8–10; substantive bounded ownership 5–7; narrow execution-only work lower. Judge mandate, not title, tenure minimum or salary. Plain PM/PM II can have substantial scope; Principal can be narrow.

### K: Company Preference, Raw 0–5

Use the user’s stated preferences. Score 3 when unknown, including new employers, 4–5 for strong interest and 0–2 for weaker interest. Do not infer prestige from company size. Source priority and watch-list inclusion are not automatic fit points. Company attraction creates no professional evidence.

## Calculation And Caps

Let r,p,d,t,s,k be settings.weights. With stated preferences:

`score = r*A/50 + p*B/25 + d*D/15 + t*T/10 + s*S/10 + k*K/5`

With confirmed absent preferences in a complete JD:

`score = (r*A/50 + d*D/15) * (r+p+d)/(r+d) + t*T/10 + s*S/10 + k*K/5`

Only required and domain gain weight, preserving their ratio. With starting weights the factor is 75/55: effective required 600/11 and domain 225/11. Do not round to 55/20 or normalize every component. Use exact proration for customized weights too, including zero preferred weight. A zero required+domain denominator is invalid.

- Direct fit/credible transfer has no automatic pivot ceiling or uplift. Domain mismatch is reflected in D, not a separate penalty or a forced historical disposition.
- Raw A<=15 and other hard gates apply independently of total.
- For competitive roles whose explicit preferences define the hiring domain, coverage below half caps direct/credible-transfer fit at 70 unless unusually strong specific evidence addresses it; domain mismatch caps at 55. Cite actual criteria/coverage. Exactly half is not below half; a generic sole MBA preference cannot trigger the cap. No preferences means no preferred-domain cap.
- Apply the strictest applicable cap after weighting/proration, including incomplete-evidence cap 60. Do not add caps to force a borderline outcome.

## Finalize

Use rubric_version=fit-v2. Retain raw A/B/D/T/S/K, preferred_status (present/absent/unknown), full_jd (true/false), weights, deductions with JD/evidence support, preferred tally, proration factor, cap and unrounded total in score_breakdown. Preserve original scores and receipts when changing the rubric.

Use `tools/scout_io.py` validated_score(breakdown, settings["weights"]) for arithmetic, not judgment. write_lead reads weights/review_threshold from private settings.

**Score display.** Rank, cap and check eligibility at full precision. Keep unrounded scores in receipts, review data and the ledger. In chat, reports, tables, comparisons, role briefs and new filenames, round final scout and reviewed scores to the nearest whole number, halves up. Show Apply, Review or Skip and any relevant eligibility distinction separately. Use the recorded path and exact role identity. Never rename existing files solely for rounding or infer a cutoff from a filename. Use `scout_io.display_score` for numeric totals.

Scores below review_threshold go to No/Skip. Eligible scores at/above it may be Apply or Review; uncertainty is not Apply-ready. Strong unscored access checks use Review in Yes. Closed/duplicate/aged records go to .archive, preserving application/contact history. No Park/Maybe queue.

Leads include score or Unscored, freshness, concise evidence-based match, up to three material gaps, resume variant, location/pay uncertainty, priority, readable listing and full JD. Detailed calculations belong in receipts, not user-facing worksheets. Scores prioritize review; they are not interview probabilities.
