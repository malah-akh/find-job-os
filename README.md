# find-job-os

A lightweight operating system for running a focused job search with an AI agent. It separates strategy, personal evidence, outreach, applications, and weekly review so that the search can improve from real conversion data instead of application volume alone.

It ships with a local job-tracker dashboard, a bot request queue, and a verified DOCX-to-PDF CV export. It contains no personal data: you fill in your own profile, preferences, and CVs.

## Start here

1. Complete [`01_profile/intake.md`](01_profile/intake.md). Short answers are enough. Create `01_profile/current_facts.md` and `01_profile/evidence_bank.md` from your answers (verified facts and sourced achievements only).
2. Copy [`agent/preferences.example.json`](agent/preferences.example.json) over `agent/preferences.json` if you want a fresh copy, then replace every `<placeholder>` with your own target titles, locations, salary floor, and timezone.
3. Put your current resume, portfolio links, and useful past reviews in `materials/private/` (ignored by Git).
4. Sign in once to LinkedIn in the bot's computer browser. That one session is shared by every bot on that computer. Job Scout uses it for logged-in LinkedIn Jobs search and filters (date posted, remote, **In your network**), 1st- and 2nd-degree connection checks at each company for referrals, and reading your profile to seed `01_profile/current_facts.md` and flag CV vs LinkedIn mismatches. LinkedIn use is read-only: never post, message, connect, endorse, or apply without your explicit approval. If the session expires, the bots ask you to sign in again. Record whether a LinkedIn session is available in [`02_strategy/search_plan.md`](02_strategy/search_plan.md).
5. Install the dashboard on your own computer (see [Install the dashboard](#install-the-dashboard)), then open http://127.0.0.1:3456/?sort=fit_highest. The dashboard is the agent's current source of truth.
6. Use [`03_templates/job_analysis.md`](03_templates/job_analysis.md) before each serious application.
7. Save reusable form answers in [`01_profile/application_qa.md`](01_profile/application_qa.md) the first time a question appears, then reuse them.
8. Run the weekly review in [`02_strategy/weekly_review.md`](02_strategy/weekly_review.md), then change the channel or message that is underperforming.

If you imported the Job Master bot template, its first-run setup walks through these steps, including the LinkedIn sign-in, and creates the job-search bots, group chat, and dashboard for you. Imported bots are separate copies and do not update automatically. If you imported an older template version, follow [`docs/UPGRADING.md`](docs/UPGRADING.md).

## Install the dashboard

Run this on the owner's own registered computer, not the bot's computer. Each command needs the owner's approval before it runs. Expect 10 to 15 minutes. The same commands are in [`agent/README.md`](agent/README.md) under **Build after install**.

### Prerequisites

- Python 3.11 or newer, and git.
- Node.js and pnpm, to build the dashboard web UI.
- [uv](https://docs.astral.sh/uv/), to install the dashboard API's Python environment.
- Optional: poppler (`pdfinfo`, `pdftoppm`, `pdftotext`) for PDF preview, and LibreOffice (`soffice`) for DOCX-to-PDF export and DOCX preview. On macOS, Microsoft Word can be used as a fallback converter.

### Commands

Clone Find Job OS if it is not already on this computer, then run everything from the workspace root. Clone the pinned Job Tracker from the current upstream URL in [`agent/upstream.json`](agent/upstream.json):

```sh
git clone https://github.com/malah-akh/find-job-os.git
cd find-job-os

git clone https://github.com/Muatasim-Aswad/job-tracker.git vendor/job-tracker
git -C vendor/job-tracker checkout 0bb5e6df94eba615345039d717fc39bebc5a084e

python3 -m venv .runtime/venv
.runtime/venv/bin/python -m pip install uv
export PATH="$PWD/.runtime/venv/bin:$PATH"
UV_CACHE_DIR="$PWD/.runtime/uv-cache" UV_PYTHON_INSTALL_DIR="$PWD/.runtime/python" uv sync --directory vendor/job-tracker/apps/api --frozen

(cd vendor/job-tracker && pnpm install --frozen-lockfile --ignore-scripts && pnpm run build:web)

python3 tools/dashboard.py start
```

The first API install may compile libsql, download its Rust toolchain into the build cache, and take several minutes. No browser extension is needed.

**Always start the dashboard with `python3 tools/dashboard.py start` from the find-job-os folder.** Starting the job-tracker app directly runs the plain upstream app without the find-job-os features: the prep panel, blockers and Reply to agent, Apply with agent buttons, and status badges. In that plain app, `tracker_agent_status` then shows as a raw custom field.

Existing installs: pull the latest find-job-os, then run `python3 tools/dashboard.py start` from the find-job-os folder to re-apply the local patch and rebuild.

### After start

1. Open http://127.0.0.1:3456/?sort=fit_highest.
2. Import existing tracked jobs with `python3 tools/job_agent.py import path/to/new_jobs.json`.
3. Hand ownership of the running dashboard to Find Job OS Dev.

If a command fails, stop and report the actual error. Do not create a second tracker.

## Dashboard capabilities

The local dashboard at http://127.0.0.1:3456 is the board and the handoff surface for agent work. Details and commands are in [`agent/README.md`](agent/README.md).

- **Ready to submit (`to_apply`)**: prepared-but-unsubmitted applications sit in this column. Each card shows **Ready** or **Blocked**. The job drawer `PrepPanel` shows the CV path, apply URL, and blocker.
- **Apply with agent**: a centered confirmation dialog reports **Sent to your agents** or **Request not sent**. Live badges track **Queued for agent**, **Agent working**, **Waiting on you**, **Agent done**, and **Agent failed**. A second open request for the same job is refused with HTTP 409.
- **Sync status**: `GET /job-search/sync-status` feeds `SyncStatusChip`. The chip warns when the last sync is more than 8 hours old, so stale agent badges are not treated as current work.
- **Reply to agent**: `POST /job-search/jobs/{job_id}/respond` and `ReplyToAgentPanel` let you answer a blocker in the drawer, optionally approve submit-once-filled, confirm in a modal, and see a **Reply queued** badge.
- **Connections and referrals**: stored in `jobs.meta.connections` with no SQLite schema change. Cards show a compact `N connections` badge, or a green **Referred** badge. The drawer **Connections & referrals** section has an inline status dropdown (`Potential intro`, `Asked`, `Referred`, `Connected`) and a **+ Add connection** form. The same records are available through `POST`/`PATCH`/`DELETE /job-search/jobs/{job_id}/connections` and `python3 tools/job_agent.py connection`.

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

- `01_profile/` — blank intake, reusable application Q&A, plus your own search criteria and a bank of verified accomplishments (you create the last two).
- `02_strategy/` — channel plan, LinkedIn session status, scorecard, experiments, and review routine.
- `docs/` — upgrade notes for people who imported an older Job Master template.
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

## Upgrading an older template

Imported Job Master bots do not pick up later template changes on their own. Open [`docs/UPGRADING.md`](docs/UPGRADING.md), or send this prompt to Job Master:

```
Check https://github.com/malah-akh/find-job-os/blob/main/docs/UPGRADING.md, compare it with what you've already applied (note the last applied entry date in 02_strategy/search_plan.md), show me the new updates, and apply them after I say yes. Keep everything read-only on LinkedIn and email, and never invent CV facts.
```

You can also re-import the latest template.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

## Credits

The dashboard builds on [Job Tracker](https://github.com/Muatasim-Aswad/job-tracker) (MIT licensed), pinned in `agent/upstream.json`.
