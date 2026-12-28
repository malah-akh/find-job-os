# Job Search OS action map

The dashboard at `http://127.0.0.1:3456` stores jobs and application history. Your agent or bots perform research and document work. Dashboard buttons queue job-specific requests: with `dashboard_handoff: bots` (the default), in `05_tracker/agent-data/bot-requests.jsonl` for your bots; with `codex`, in the connected Codex task. They do not run a separate AI service or mark work complete on their own.

| Trigger | Scope | Agent work | Tracker result |
|---|---|---|---|
| Scheduled run (for example weekday mornings in your timezone) | Search queue | Follow `WORKFLOW.md`: check saved jobs, find and verify new postings, score them, prepare up to three strong matches. If a LinkedIn session is available, use it read-only for Jobs search and connection checks | New listings, dated notes, shortlisted jobs, attached CVs, observed connections |
| LinkedIn session missing or expired | Owner sign-in | Ask the owner to sign in once in the bot computer's browser. Do not post, message, connect, endorse, or apply | Update the LinkedIn session status in `02_strategy/search_plan.md` |
| **Find jobs** in dashboard header | Whole search | Request the same search workflow immediately | Results appear as the agent writes them |
| **Tailor CV + cover letter** at bottom of a job | One job | Verify source and duplicate status, assess fit, build a tailored CV and cover letter, export and review their PDFs, prepare answers, attach both PDFs | CV and cover letter PDF records with local paths and SHA-256; application stays unsubmitted |
| **Apply with agent** in a job drawer | One job | Check live posting and duplicate status; use or prepare a tailored CV; inspect and answer the exact form; submit only when supported and authorized | Centered **Sent to your agents** / **Request not sent** dialog; live badge (`Queued for agent`, `Agent working`, `Waiting on you`, `Agent done`, `Agent failed`); `applied` only after visible submission confirmation; otherwise note the actual blocker or uncertainty. A duplicate open request returns HTTP 409 |
| **Reply to agent** in the job drawer | One job | Read the queued `answer_blocker` reply, fill supported answers, and submit only if the user approved that one application and the checks pass | Note plus `jobs.meta` reply fields; **Reply queued** badge; confirmation dialog. Nothing is submitted by the reply itself |
| Job moved to **Ready to submit** (`to_apply`) after preparation | One job | Keep the CV path, apply URL, and blocker current with `tools/job_agent.py prepared` | Card shows **Ready** or **Blocked**; drawer `PrepPanel` shows CV path, apply URL, and blocker |
| **+ Add connection** or `tools/job_agent.py connection` | One job | Record only people the user named; update status from observed outreach | `jobs.meta.connections`; card `N connections` or green **Referred**; drawer **Connections & referrals** |
| Header `SyncStatusChip` / `GET /job-search/sync-status` | Whole board | If last sync is missing or older than 8 hours, treat badges as possibly stale and refresh before acting | Warning chip; do not assume an old **Agent working** badge is still true |

## State and handoff rules

1. `new` or `seen` means a lead exists, not an application. A scored strong match can move to `to_apply` (**Ready to submit**). After the pack is prepared, record CV path, apply URL, and any blocker with `tools/job_agent.py prepared`.
2. Prepared documents are local files and tracker fingerprints, not an employer upload. The job stays in Ready to submit until a confirmed submission.
3. Clicking **Apply with agent** authorizes that one job application and the fingerprinted CV it names, unless the user has chosen a stricter review rule. The agent still asks about missing mandatory facts, consent choices, or an uncertain destination. It must not invent an answer or submit a duplicate. Reuse a confirmed answer from `01_profile/application_qa.md` only when the live question matches. A dashboard **Reply to agent** is the user's answer to that blocker; `approve_submit` is still limited to that one job.
4. If a browser submission is ambiguous, record that uncertainty and inspect application history before any retry. Never mark `applied` from a button click or form draft.
5. Recruiter responses and interviews require observed evidence. A follow-up reminder or elapsed time does not prove a rejection.

In bots mode only the local server is needed; bots read the queue with `python3 tools/bot_requests.py list --pending` and record progress with `mark ID claimed|done|failed --note ...`. In Codex mode the dashboard also needs the Codex app and connected task; run `python3 tools/dashboard.py start` from the active task to reconnect it when needed.
