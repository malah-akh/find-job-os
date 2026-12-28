# Upgrading an existing Job Master setup

Imported bots are separate copies. They do not update automatically when this repository or the Job Master template changes.

Use this file for every later Find Job OS update, not only the first LinkedIn onboarding change.

## Copy-paste upgrade prompt

Send this to your existing Job Master whenever you want to catch up:

```
Check https://github.com/malah-akh/find-job-os/blob/main/docs/UPGRADING.md, compare it with what you've already applied (note the last applied entry date in 02_strategy/search_plan.md), show me the new updates, and apply them after I say yes. Keep everything read-only on LinkedIn and email, and never invent CV facts.
```

Job Master should:

1. Read this file from `main`.
2. Read the last applied entry date in `02_strategy/search_plan.md`.
3. Show only the changelog entries newer than that date.
4. Wait for an explicit yes.
5. Apply those entries: skills, sub-bot instructions, canonical files, and routines.
6. Write the newest applied entry date back to `02_strategy/search_plan.md`.

You can also re-import the latest Job Master template and run its first-run setup again. Re-importing creates a fresh set of bots. Keep any notes, CVs, or tracker data you still need before you replace an older setup.

Do not paste passwords, cookies, or profile exports into chat or into this repository.

## Changelog

Newest first. Each entry is one dated update an existing Job Master can apply.

### 2026-12-28 — In prep status and patch refresh

Existing local dashboards need this entry. The board gains an orange **In prep** column before **Ready to submit**. Use `in_prep` for blocked packs or packs still being prepared. Use `to_apply` only when the pack is unblocked and ready to submit.

`python3 tools/job_agent.py status` and `correct` accept `in_prep`. `python3 tools/job_agent.py prepared` sets `in_prep` when `--blocker` is set, otherwise `to_apply`. Pass `--status in_prep` or `--status to_apply` to override that choice.

**Skills**

- Treat **In prep** as the column for blocked or still-being-prepared application packs.
- Move a job to **Ready to submit** only when it has no blocker.
- Always start the dashboard with `python3 tools/dashboard.py start` from the find-job-os folder. Starting the job-tracker app directly runs the plain upstream app without the find-job-os features.

**Sub-bot instructions**

- Job Master: after this upgrade, tell the owner to pull and restart through `tools/dashboard.py start`.
- Find Job OS Dev: keep the local dashboard as the source of truth. Record blocked or unfinished packs as `in_prep`, and unblocked packs as `to_apply`.
- Application Prep: when a pack still has a blocker, leave the job in `in_prep`. When the blocker is cleared, move it to `to_apply`.

**Canonical files**

- `tools/dashboard-actions.patch`: refreshed local dashboard patch, including the **In prep** column.
- `tools/dashboard-actions-history/2026-12-28-public.patch`: previous public patch, so `tools/dashboard.py start` can replace it on existing installs.
- `tools/job_agent.py`: `status` and `correct` accept `in_prep`; `prepared` chooses `in_prep` or `to_apply`.
- `README.md`: warn that the dashboard must be started with `python3 tools/dashboard.py start`.

**Routines**

1. `git pull` in the find-job-os folder, with the owner's approval.
2. Run `python3 tools/dashboard.py start` from that folder, with approval, so the previous patch is replaced and the web UI is rebuilt.
3. Do not start the job-tracker app directly. That skips the find-job-os features: prep panel, blockers and Reply to agent, Apply with agent buttons, and status badges. `tracker_agent_status` then shows as a raw custom field.

### 2026-12-28 — Local dashboard by default

Existing Job Master bots that built a Canvas Page, or that have no dashboard, need this entry. Install the full local Find Job OS dashboard on the owner's own registered computer, not the bot's computer. Expect 10 to 15 minutes. Each command needs the owner's approval before it runs. Follow the README section **Install the dashboard** and [`agent/README.md`](../agent/README.md) **Build after install**. Keep the current upstream URL `https://github.com/Muatasim-Aswad/job-tracker` and the pinned revision in `agent/upstream.json`.

**Skills**

- Replace a Canvas Page dashboard, or a missing dashboard, with the local Find Job OS dashboard.
- Run the install only on the owner's registered computer. Do not install it on the bot's computer.
- Ask for approval before every command. Do not batch-run the install without a yes for each step.

**Sub-bot instructions**

- Job Master: offer this upgrade when the current setup uses a Canvas Page or has no dashboard. After the dashboard is running, hand ownership to Find Job OS Dev.
- Find Job OS Dev: own the local dashboard after handoff. Keep it as the application-status source of truth at `http://127.0.0.1:3456/?sort=fit_highest`.
- Job Scout and Application Prep: write jobs and application records through the local dashboard and `tools/job_agent.py`. Do not keep a separate Canvas Page tracker.

**Canonical files**

- Follow [`agent/README.md`](../agent/README.md) **Build after install** and the README **Install the dashboard** section.
- Clone `find-job-os`, then clone the pinned Job Tracker from `https://github.com/Muatasim-Aswad/job-tracker` at the revision in `agent/upstream.json` into `vendor/job-tracker`.
- Create the venv and run `uv sync`, then `pnpm install` and `pnpm run build:web`.
- Start with `python3 tools/dashboard.py start`.
- Import existing tracked jobs with `tools/job_agent.py`.
- Record `Last applied Find Job OS upgrade entry` in `02_strategy/search_plan.md` after the owner approves the finished install.

**Routines**

1. Confirm the owner's registered computer and get approval to start.
2. Clone Find Job OS onto that computer, with approval.
3. Clone `https://github.com/Muatasim-Aswad/job-tracker.git` into `vendor/job-tracker` and check out the pinned revision from `agent/upstream.json`, with approval.
4. Create `.runtime/venv`, install `uv`, and run `uv sync` for the dashboard API, with approval for each command.
5. Run `pnpm install --frozen-lockfile --ignore-scripts` and `pnpm run build:web` in `vendor/job-tracker`, with approval for each command.
6. Run `python3 tools/dashboard.py start`, with approval.
7. Open `http://127.0.0.1:3456/?sort=fit_highest`.
8. Import existing tracked jobs with `tools/job_agent.py`, with approval.
9. Hand ownership to Find Job OS Dev.

The first API install may take several minutes. If a command fails, stop and report the actual error; do not invent a second tracker.

### 2026-12-28 — LinkedIn onboarding (read-only session)

Existing setups that never asked the owner to sign in to LinkedIn need this entry.

**Skills**

- Add or update a LinkedIn session skill: the owner signs in once in the bot computer's browser; every bot on that computer shares the session.
- LinkedIn and email stay read-only. Never post, message, connect, endorse, apply, or send mail without explicit approval.
- If the session expires, ask the owner to sign in again. Do not extract cookies or bypass a login challenge.

**Sub-bot instructions**

- Job Scout: when a session is available, use logged-in LinkedIn Jobs search and filters (date posted, remote, **In your network**); check 1st- and 2nd-degree connections at each company for referrals; read the owner's profile.
- Application Prep: use the signed-in session only to read profile or posting facts needed for a pack. Do not message, connect, or apply on LinkedIn.
- Job Master: during onboarding and upgrades, ask for the one-time LinkedIn sign-in and keep the read-only rule in every sub-bot.

**Canonical files**

- `01_profile/current_facts.md`: seed verified profile facts and flag CV vs LinkedIn mismatches. Never invent CV facts.
- `02_strategy/search_plan.md`: record whether a LinkedIn session is available, the last check time, and `Last applied Find Job OS upgrade entry`.
- `agent/WORKFLOW.md`, `agent/README.md`, `AGENTS.md`, and `README.md`: keep the LinkedIn onboarding and read-only rules aligned with this repository.

**Routines**

- First-run onboarding: include the LinkedIn sign-in step.
- Scheduled Job Scout runs: use the shared session when `search_plan.md` says it is available; otherwise continue with public sources and ask the owner to sign in if logged-in search is required.
- Session expiry: ask the owner to sign in again and update `search_plan.md`.
