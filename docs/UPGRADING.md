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
