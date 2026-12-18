# Job Scout

Job Scout turns job alerts and employer listings into a shortlist based on your experience and the work you want next. Each match explains why it fits, where you have gaps and what to check before applying. Once you have the full job description saved, you can reopen it even if the posting disappears.

You decide where to apply. The scouts never submit applications or contact employers.

## Start Here

Paste this into **Codex or Claude Cowork** with access to a folder on your computer.

> Set up Job Scout from https://github.com/npasero-git/job-search-bot using its welcome wizard. Ask about my experience and goals, help me choose a private workspace and show me a sample match before scheduling anything.

If your agent can’t download the repository, choose **Code → Download ZIP** on GitHub, extract it and give the agent access to the extracted folder.

## User Manual

### Set up your search

The [welcome wizard](docs/WELCOME.md) is a guided conversation about target roles, constraints, employers and a schedule. The starter list leans toward technology companies. Review it with your agent and add employers that matter to you.

1. **Email alerts** are optional. If you enable them, use the suggested searches to set up daily LinkedIn alerts. Archiving requires separate permission.
2. **Web discovery** looks for openings and checks leads against employer sources.
3. **Company job boards** are checked directly for openings that fit your search.

Review a sample and approve a small trial. Check the first scheduled results before relying on unattended searches.

### Daily run

Keep one ongoing chat connected to your private workspace. After the scouts run, paste this prompt.

> Do my daily run. Review new and unfinished leads, update my job-search records and tell me what to do first, next and later. Link the best matches and flag anything that needs my attention.

The scouts share one list of unfinished leads. Ask your review chat which openings still need verification and what’s blocking them.

Tell the chat when you apply, decline a role or receive a response. You can also choose whether to connect email and calendar for these reviews.

### Find your results

Start in `Leads/Yes`. Each brief links to a separate Markdown job description when the full posting is available. A **Manual Check** flags a promising opening that still needs verification.

Find other results in `Leads/No`, applications you’ve started in `Leads/WIP` and older records in the hidden `Leads/.archive` folder. Keep your resume, preferences and results in your private workspace.

### Adjust or troubleshoot

- **Off-target matches** — Show your agent examples and ask what it would change.
- **Missing results** — Ask which searches ran, what was blocked and what still needs review.
- **Schedule changes or updates** — Ask your agent to preserve your preferences and history.

[Scoring guide](config/rubric.template.md) · [Company sources](docs/COMPANIES_SCHEMA.md) · [Technical setup](docs/WORKFLOW.md)
