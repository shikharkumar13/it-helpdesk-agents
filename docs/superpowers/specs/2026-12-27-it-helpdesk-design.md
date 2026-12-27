# IT Helpdesk: design

Approved on 2026-12-27. It follows the pattern of `Support_desk_agents`, with a new use case and Google Cloud Run as the host.

## What it does

A helpdesk worker pastes in an employee's email address and message. The app returns a draft reply with the facts behind it (`draft_ready`), or says that a person must answer (`needs_human`). It never sends anything and never changes an account.

## Agents

| Agent | Job | Tools |
|---|---|---|
| Triage | Choose the topics: `access`, `device` or both. Send security incidents to a person | none |
| Access | Find the facts about the employee's account and apps | `get_account`, `check_access` |
| Device | Find the answer in the help articles | `list_articles`, `read_article` |
| Writer | Turn the facts into one reply | none |

Plain Python runs them in order. Python then checks the draft. A draft with problems goes back to the writer once, then to a person.

## Rules

- **Python decides access.** `check_access` applies `data/policy.json`. The agents only pass the answer on.
- **The model can't choose whose account it sees.** The email address is fixed inside the tools, and `get_account` takes no input.
- **The checks compare the draft with real tool results:** time periods, app names, links, and the access answer. The account must have been looked up, and every requested app must have been checked.
- **A person takes over** for security incidents, safety risks, legal or HR matters, unclear messages, apps with different access answers, unreadable agent answers, and drafts that fail twice.

## Cloud Run

| Setting | Value | Why |
|---|---|---|
| Keys | Secret Manager | Not visible in the service's settings |
| Timeout | 600 s | Five agent runs of 90 s are 450 s, over the default of 300 s |
| Instances | 0 to 1 | The daily limit is counted in memory. It resets when the app sleeps |
| Tracing | Sent before the reply, 5 s at most | Cloud Run can cut the CPU after a reply |
| First deployment | By hand, with `gcloud` | To learn the pieces |
| Later deployments | GitHub Actions, only if the tests pass | No Google key is stored in GitHub |

`Deploy_CLI.md` explains every step for a beginner.
