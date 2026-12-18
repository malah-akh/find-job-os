# find-job-os

A lightweight operating system for running a focused job search with an AI agent. It separates strategy, personal evidence, outreach, applications, and weekly review so that the search can improve from real conversion data instead of application volume alone.

It ships with a local job-tracker dashboard, a bot request queue, and a verified DOCX-to-PDF CV export. It contains no personal data: you fill in your own profile, preferences, and CVs.

## Start here

1. Complete [`01_profile/intake.md`](01_profile/intake.md). Short answers are enough. Create `01_profile/current_facts.md` and `01_profile/evidence_bank.md` from your answers (verified facts and sourced achievements only).
2. Copy [`agent/preferences.example.json`](agent/preferences.example.json) over `agent/preferences.json` if you want a fresh copy, then replace every `<placeholder>` with your own target titles, locations, salary floor, and timezone.
3. Put your current resume, portfolio links, and useful past reviews in `materials/private/` (ignored by Git).
4. Build the dashboard once (see [`agent/README.md`](agent/README.md)), then start it with `python3 tools/dashboard.py start` and open http://127.0.0.1:3456. The dashboard is the agent's current source of truth.
5. Use [`03_templates/job_analysis.md`](03_templates/job_analysis.md) before each serious application.
6. Run the weekly review in [`02_strategy/weekly_review.md`](02_strategy/weekly_review.md), then change the channel or message that is underperforming.

If you imported the Job Master bot template, its first-run setup walks through these steps and creates the job-search bots, group chat, and dashboard for you.

## Default operating rhythm

These are starting targets, not universal rules. Adjust them after two weeks of actual response data.

- Monday: find and score roles; identify people connected to the strongest opportunities.
- Tuesday–Thursday: send five thoughtful outreach messages, hold conversations, and submit up to five high-fit applications.
- Friday: follow up, practice interviews, and review funnel conversion.
- Daily: check alerts once or twice. Avoid turning the search into continuous scrolling.

Prioritize in this order:

1. A strong-fit role with a credible internal contact.
2. A strong-fit role with a tailored application and targeted outreach.
3. A target company with no open role yet, approached through an informational conversation.
4. Broad job-board applications only when the fit is still strong.

## Folder map

- `01_profile/` — blank intake, plus your own search criteria and a reusable bank of verified accomplishments (you create these).
- `02_strategy/` — channel plan, scorecard, experiments, and review routine.
- `03_templates/` — job analysis, outreach, and interview templates.
- `04_research/` — source notes on job-search best practices.
- `05_tracker/` — the dashboard's local database and bot queue live in `05_tracker/agent-data/` (ignored by Git).
- `agent/` — agent workflow, automations map, preferences, and the pinned upstream dashboard revision.
- `tools/` — dashboard launcher, tracker adapter, bot request queue, PDF export, binary lookup, and the dashboard extension patch.
- `tests/` — unit tests for the tools.
- `outputs/applications/` — one folder per application pack (ignored by Git).
- `materials/private/` — resumes and sensitive source material; ignored by Git.

## Working rules

- Never invent experience, numbers, titles, dates, tools, or qualifications.
- Tailor by selecting the most relevant true evidence, not by copying a job description.
- Record every next action and date. An opportunity without a next action is effectively stalled.
- Use company career pages to confirm roles before sharing sensitive information.
- Never pay for equipment or training as a condition of receiving a job.
- Nothing is submitted to an employer without your explicit approval of that specific application and CV.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

## Credits

The dashboard builds on [Job Tracker](https://github.com/Muatasim-Aswad/job-tracker) (MIT licensed), pinned in `agent/upstream.json`.
