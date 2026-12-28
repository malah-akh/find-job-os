# Local job-search agent

The dashboard reuses the Find Job OS fork of Job Tracker at [https://github.com/malah-akh/job-tracker](https://github.com/malah-akh/job-tracker), MIT licensed, version 1.1.0. Its pinned revision is in `upstream.json`. The agent uses `WORKFLOW.md` and `preferences.json`; the dashboard is the persistent store and user interface. No additional AI API key is needed for this arrangement.

Onboarding includes one LinkedIn sign-in in this computer's browser. All bots on the computer share that session. Job Scout uses it read-only for logged-in Jobs search, connection checks, and reading the owner's profile. Record whether the session is available in `02_strategy/search_plan.md`. If it expires, ask the owner to sign in again. Never post, message, connect, endorse, or apply without explicit approval. Older imported templates catch up through [`docs/UPGRADING.md`](../docs/UPGRADING.md): Job Master compares that changelog with the last applied entry date in `02_strategy/search_plan.md` and applies newer entries only after the owner says yes.

## Open and run

From this workspace:

```sh
python3 tools/dashboard.py start
python3 tools/dashboard.py status
python3 tools/dashboard.py stop
python3 tools/dashboard.py restart
```

Open **http://127.0.0.1:3456**. The dashboard is available on this computer while its local process is running. It is not a public hosted website and does not launch automatically when the computer boots. A scheduled agent run can start it.

Use **Find jobs** in the dashboard header to request an immediate run of the job-search workflow. **Tailor CV + cover letter** and **Apply with agent** in a job drawer request work for that one job. Where the buttons go depends on the handoff mode (see below). After a click, a centered dialog reports **Sent to your agents** or **Request not sent**. Live badges on the card and drawer show **Queued for agent**, **Agent working**, **Waiting on you**, **Agent done**, or **Agent failed**. A second open `find_jobs`, `prepare_cv`, or `apply` request is refused with HTTP 409.

The local dashboard extension is stored in `tools/dashboard-actions.patch` and reapplied when the upstream checkout is rebuilt. If you keep earlier versions in `tools/dashboard-actions-history/`, `dashboard.py start` replaces an older applied version with the current one and rebuilds the web UI (it needs `vendor/job-tracker/node_modules`, pnpm and Node, and changes nothing if they are missing).

### Ready to submit

The `to_apply` column is labeled **Ready to submit**. It holds prepared-but-unsubmitted applications. A card shows **Ready** when there is no blocker, or **Blocked** with the blocker text. The drawer `PrepPanel` shows the CV path, apply URL, prepared date, and blocker. Record that state with:

```sh
python3 tools/job_agent.py prepared JOB_ID --cv outputs/applications/JOB_ID/CV.pdf --apply-url 'https://example.test/apply'
python3 tools/job_agent.py prepared JOB_ID --cv outputs/applications/JOB_ID/CV.pdf --apply-url 'https://example.test/apply' --blocker 'Need salary expectation'
```

This sets `to_apply` and stores `prep_cv_path`, `apply_url`, `prep_blocker`, and `prep_date` in `jobs.meta`. Nothing is submitted.

### Reply to agent

When a job has a blocker or an open agent request, the drawer shows `ReplyToAgentPanel`. The user types an answer, optionally checks **Also approve submitting once answers are filled**, and sends it. The dashboard posts `POST /job-search/jobs/{job_id}/respond`, writes a note, stores the reply in `jobs.meta`, and queues an `answer_blocker` request. A confirmation dialog reports success or failure. The card shows a **Reply queued** badge while that request is pending. A duplicate identical pending reply is refused with HTTP 409. Approving submit in the reply still does not submit by itself: the agent must follow `WORKFLOW.md`.

### Sync status

`GET /job-search/sync-status` reads `05_tracker/agent-data/state/last-sync.json` when a sync routine has written it. `SyncStatusChip` in the header shows when the board last synced and warns when that time is missing or more than 8 hours old. Treat agent badges as current only when the chip is not stale; a stale chip means the queue view may lag behind the bots.

### Connections and referrals

Company connections live in `jobs.meta.connections`. There is no SQLite schema change. Cards show `N connections`, or a green **Referred** badge when any connection has status `referred`. The drawer **Connections & referrals** section lists each person, with an inline status dropdown (`Potential intro`, `Asked`, `Referred`, `Connected`) and a **+ Add connection** form. The API is `POST`/`PATCH`/`DELETE /job-search/jobs/{job_id}/connections`. The same records are managed from the CLI:

```sh
python3 tools/job_agent.py connection JOB_ID --list
python3 tools/job_agent.py connection JOB_ID --name 'Alex Example' --role 'Engineer' --relationship 'Former colleague' --source LinkedIn --status potential_intro
python3 tools/job_agent.py connection JOB_ID --id CONNECTION_ID --status referred
python3 tools/job_agent.py connection JOB_ID --id CONNECTION_ID --delete
```

Use a real contact only after the user recorded that person. Do not invent names.

### Bot request queue (default)

Where the buttons go is set by `FIND_JOB_OS_HANDOFF`, else `dashboard_handoff` in `preferences.json` (`bots`, `codex` or `auto`; auto uses Codex only when its CLI is found). The default is `bots`: **Find jobs**, **Tailor CV + cover letter**, **Apply with agent**, and **Reply to agent** append one JSON line to `05_tracker/agent-data/bot-requests.jsonl`. Each line has `id`, `created_at` (UTC), `action` (`find_jobs`, `prepare_cv`, `apply`, `message`, or `answer_blocker`), the job id/title/company/URL at request time, `requested_by` (`dashboard` or `telegram`), `status` and `instructions`; apply lines add the selected CV's `cv_document_id`, `cv_path` and `cv_sha256`. Only one open request of the same action can be pending or claimed for a job (`find_jobs` is global). Nothing here submits anything: an apply line is a request that a bot must still verify and carry out per `WORKFLOW.md`.

Bots work the queue with `python3 tools/bot_requests.py list --pending` and `python3 tools/bot_requests.py mark ID claimed|done|failed --note '...'` (claim before starting; `done`/`failed` are final). Writers share `bot-requests.lock`, and `mark` rewrites the file atomically, so do not edit it by hand while the dashboard runs.

The board tracks New, Seen, Ready to submit, Applied, In process, and Offered, with terminal outcomes and a timeline for each job. Each card shows the agent's fit rating out of 10, or a dash until the job is assessed. A CV document record stores its local path and SHA-256 hash. Job Tracker does not upload binary CV attachments to employers.

## Adapter commands

```sh
python3 tools/job_agent.py list
python3 tools/job_agent.py import path/to/new_jobs.json
python3 tools/job_agent.py show JOB_ID
python3 tools/job_agent.py note JOB_ID 'Fit 8/10: component scores, evidence, gaps, and next action'
python3 tools/job_agent.py backfill-scores --dry-run
python3 tools/cv_pdf.py outputs/applications/JOB_ID/CV.docx    # writes the verified CV.pdf beside it
python3 tools/job_agent.py attach-cv JOB_ID outputs/applications/JOB_ID/CV.pdf
python3 tools/job_agent.py attach-cover-letter JOB_ID outputs/applications/JOB_ID/Cover_Letter.pdf
python3 tools/job_agent.py prepared JOB_ID --cv outputs/applications/JOB_ID/CV.pdf --apply-url 'https://example.test/apply'
python3 tools/job_agent.py connection JOB_ID --list
python3 tools/job_agent.py status JOB_ID applied --evidence 'Observed submission confirmation on employer site, date and URL'
python3 tools/job_agent.py status JOB_ID applied --date YYYY-MM-DD --cv outputs/applications/JOB_ID/CV.pdf --evidence 'Confirmation seen, date and URL'
python3 tools/job_agent.py status JOB_ID rejected --date YYYY-MM-DD --evidence 'Rejection email from employer, sender and subject'
python3 tools/dashboard.py backup
```

Import is repeatable by source and job ID. Existing edited listing fields and application states are preserved. Cross-site listings for the same role need a separate employer/title/location review before preparation. The adapter validates URLs, requires a reason/evidence for status changes, and records immutable CV fingerprints. `status --date` backdates the event (date only = 12:00 UTC; refused if earlier than the job's latest status event). `status applied --cv FILE` or `--document-id ID` records which attached CV was submitted (`cv_document_id`, `cv_path`, `cv_sha256` in the event) after re-checking its SHA-256. It cannot independently prove a typed confirmation is true: the agent must inspect the actual result before recording it.

Personal runtime data, logs, and backups live in `05_tracker/agent-data/` and are ignored by Git. The upstream checkout and installed runtimes are also ignored. `tools/dashboard.py backup` uses SQLite's consistent online-backup API and checks the result. Copy backups elsewhere for protection from disk loss; nothing is automatically sent to a cloud service.

## Requirements

- Python 3.11 or newer, git.
- Node.js and pnpm (to build the dashboard web UI).
- [uv](https://docs.astral.sh/uv/) (to install the dashboard API's Python environment).
- Optional: poppler (`pdfinfo`, `pdftoppm`, `pdftotext`) for PDF preview, and LibreOffice (`soffice`) for DOCX-to-PDF export and DOCX preview. On macOS, Microsoft Word can be used as a fallback converter.

`tools/dashboard.py` finds external programs by environment variable first (`CODEX_BIN`, `PNPM_BIN`, `NODE_BIN`, `PDFINFO_BIN`, `PDFTOPPM_BIN`), then known macOS app locations, then `PATH`. pnpm, node and poppler also fall back to `/opt/homebrew/bin` and `/usr/local/bin`. Without the Codex CLI the buttons use the bot request queue; missing poppler only disables PDF preview, with a warning at start. The dashboard server also reads `PDFINFO_BIN`/`PDFTOPPM_BIN` itself, and `TEXTUTIL_BIN`/`SOFFICE_BIN` for DOCX preview (without a converter the DOCX preview answers 503 and the original can still be downloaded). `tools/cv_pdf.py` resolves `soffice` (`SOFFICE_BIN`), `pdftotext` (`PDFTOTEXT_BIN`) and `osascript` (`OSASCRIPT_BIN`) the same way.

## Build after install

The upstream revision is pinned; `tools/dashboard-actions.patch` holds the local dashboard changes. Run everything from the workspace root.

```sh
git clone https://github.com/malah-akh/job-tracker.git vendor/job-tracker
git -C vendor/job-tracker checkout 0bb5e6df94eba615345039d717fc39bebc5a084e

python3 -m venv .runtime/venv
.runtime/venv/bin/python -m pip install uv
export PATH="$PWD/.runtime/venv/bin:$PATH"
UV_CACHE_DIR="$PWD/.runtime/uv-cache" UV_PYTHON_INSTALL_DIR="$PWD/.runtime/python" uv sync --directory vendor/job-tracker/apps/api --frozen

(cd vendor/job-tracker && pnpm install --frozen-lockfile --ignore-scripts && pnpm run build:web)

python3 tools/dashboard.py start
```

The first API install may compile libsql, download its Rust toolchain into the build cache, and take several minutes. No browser extension is needed.

## Validation

Run `python3 -m unittest discover -s tests -v` for adapter guards. The dashboard's production frontend build, live API import, repeated import, persisted state after restart, and rendered board should be checked during setup. Upstream code changes would also require the upstream repository's full check script.

## Credits

The dashboard is based on Job Tracker by muatAsim (https://github.com/Muatasim-Aswad/job-tracker), MIT licensed. Find Job OS uses a fork at https://github.com/malah-akh/job-tracker.
