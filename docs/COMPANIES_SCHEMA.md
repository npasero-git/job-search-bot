# Company Sources

Use `config/companies.example.json` as a starting list. Choose employers for your search and verify that each source covers the right kinds of work and locations. A listing feed can cover one division or country.

Each entry has `name`, `category`, `ats`, `indeed_keywords` and `search_mode`. The keywords are optional search hints. This package has no Indeed integration.

- `full` permits verified direct connections. With an empty `ats` list there is no board to fetch. Discovery can propose the first connection when relevant evidence appears.
- `signal_only` is a deliberate restriction. Keep it until the user authorizes activation.
- `manual_watch` permits exact-role or manual checks only.

An empty `ats` list means coverage is unverified. Keep `active=false` on retired connections. For semiconductor product searches, users can enable `titles.semiconductor_exceptions` to consider Product Line Manager and Product Marketing Engineer at companies categorized as Semiconductor. Verify actual product ownership in each posting.

## Connections

Configure only sources the scouts can read directly. For a job sitemap, keep the exact public posting links and verify details on each relevant listing. An index can miss openings or additional work locations. Leave unresolved roles for the manual daily review.

- Greenhouse: provider, slug; preserve case. Optional listing_only retrieves the index without full descriptions. Fetch eligible details by ID. Identical parent sources with the same board_owner share one retrieval. Verify the actual hiring team for each surviving posting.
- Ashby / Lever: provider, slug.
- Workday: provider, host, tenant, site; optional verified pagination_max_pages, default 1/max 3. A verified division_query enumerates a subsidiary across titles, then applies the configured title filters locally.
- Custom / iCIMS: public endpoint or base_url, type, fetch_method, optional drill_in_base/job_path_prefix, and note describing extraction, identity, scope, pagination and full-JD verification.

Custom notes are necessary operational contracts, not arbitrary executable code. Read the relevant connection only; don't load every raw board into model context. Verify IDs/counts and record partial coverage rather than guessing completeness. Inactive or user-excluded sources must not be fetched for diagnostics.

For a confirmed migration, replace only the verified obsolete connection under the shared lock. Preserve other sources and the existing company record. See the ATS skill for failure handling, route verification and readback.

Never place credentials, personal alert IDs or authenticated URLs in public configs. Live source additions belong in the private workspace, after first-party verification. Keep historical source changes in compact private ats_repair_history, not in the public starter.
