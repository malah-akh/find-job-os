# Upgrading an older Job Master template

Imported bots are separate copies. They do not update automatically when this repository or the Job Master template changes. An older import keeps its original onboarding, including a setup that never asked the owner to sign in to LinkedIn.

You can upgrade in either of these ways:

1. Send the message below to your existing Job Master.
2. Re-import the latest Job Master template and run its first-run setup again.

Re-importing creates a fresh set of bots. Keep any notes, CVs, or tracker data you still need before you replace an older setup.

## Copy-paste upgrade message

Send this to Job Master:

```
Please upgrade my job-search setup to the latest Find Job OS onboarding: ask me to sign in to LinkedIn once in your computer's browser (read-only use only), then read my LinkedIn profile, cross-check it with my CV and update current_facts.md, note the LinkedIn session status in search_plan.md, and update Job Scout's and Application Prep's instructions so they use the signed-in LinkedIn session for job searches and connection checks, never messaging, posting, connecting or applying without my approval.
```

## What the upgrade should do

- Ask the owner to sign in once to LinkedIn in the bot's computer browser. That one session is shared by all bots on that computer.
- Use LinkedIn read-only. Job Scout may run logged-in Jobs searches and filters (date posted, remote, **In your network**), check 1st- and 2nd-degree connections at each company for referrals, and read the owner's profile.
- Seed `01_profile/current_facts.md` from the profile and flag CV vs LinkedIn mismatches.
- Record whether a LinkedIn session is available in `02_strategy/search_plan.md`.
- Update Job Scout and Application Prep so they use the signed-in session for searches and connection checks.
- Never post, message, connect, endorse, or apply without the owner's explicit approval.
- If the session expires, ask the owner to sign in again.

Do not paste passwords, cookies, or profile exports into chat or into this repository.
