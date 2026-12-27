# IT Helpdesk (multi-agent pattern, on Google Cloud Run)

Paste in an employee's message and get back a draft reply, plus the facts it is based on. A person reads the draft and decides whether to send it. The app never sends anything and never changes an account.

Four AI agents share the work, and each one has only the tools it needs. The company, accounts and help articles are made up. Messages are sent to OpenAI, and to Langfuse if you turn on tracing, so use only made-up data.

**To put it online, follow one of these guides.** Both explain every step for a beginner:

- [Deploy_visual.md](Deploy_visual.md): in the browser, with the Google Cloud console
- [Deploy_CLI.md](Deploy_CLI.md): in the terminal, with commands

## Run it

You need Python 3.12 and an OpenAI API key. Langfuse keys are optional.

```bash
uv venv --python 3.12 .venv      # or: python3.12 -m venv .venv
source .venv/bin/activate
uv pip install -r requirements.txt
cp .env.example .env             # then fill in your OpenAI key and choose a password
uvicorn app.main:app --reload
```

Open http://localhost:8000 and log in with `APP_USERNAME` and `APP_PASSWORD` from `.env`. The API description is at `/docs`.

Or handle one message in the terminal:

```bash
python -m app.desk dev@example.com "My VPN won't connect. Can I also get CodeHub?"
```

## How it works

```
message ──► Triage ──► Access agent and/or Device agent ──► Writer ──► Python checks ──► draft
              │                                               ▲             │
              └──► needs a person                             └── problems? ┴─ once, then a person
```

| File | What it does |
|---|---|
| `app/desk.py` | Runs the agents in order |
| `app/agents.py` | Runs one agent and reads its JSON answer |
| `app/prompts.py` | Every role and task, as plain text |
| `app/tools.py` | The four tools, and the access rule |
| `app/checks.py` | Compares the draft with what the tools really returned |
| `app/tracing.py` | Sends traces to Langfuse, if the keys are set |
| `app/main.py`, `app/page.html` | The web app, its password and its limits |

- **Python decides who may have an app.** The agents only pass the answer on.
- **The model can't choose whose account it sees.** The employee's email is fixed inside the tools.
- **Security incidents go straight to a person:** opened phishing links, lost laptops, shared passwords.
- **Made-up times, links and app names are caught** by the Python checks. The writer gets one more try, then a person takes over.
- **The email address is not proof of who someone is.** Anyone with the password can type any address. A real system would take it from a verified login.
- **The checks can't judge tone** or tell whether the reply answers the question. They read times such as "25 minutes" in English only. That is why a person reads every draft.

## Test it

```bash
pytest                          # no AI, no key, a few seconds
python evaluate.py              # the real model: 20 messages, 3 times each
python evaluate.py --only 6 8   # just these messages
python evaluate.py --triage     # only the first agent
```

`evaluate.py` uses your OpenAI credit. Run it before you deploy and after every prompt change.

## Change it

- **Accounts:** `data/accounts.json`. Times are stored as ages, so the sample answers stay right.
- **Who may have which app, and the password limit:** `data/policy.json`. Write app names as joined words, such as `CodeHub`.
- **Help articles:** add `.md` files to `data/articles/`. The first line is the title.
- **Model:** set `OPENAI_MODEL`
- **Tracing:** set the three `LANGFUSE_` lines in `.env`, then start the app again. Langfuse stores the full text.

## Limits

| Limit | Value | Where |
|---|---|---|
| Message length | 2,000 characters | `app/main.py` |
| Messages a day, everyone together | 50, counted in memory, so it resets when the app sleeps or restarts | `app/main.py` |
| Rounds and time for one agent | 8 rounds, 90 seconds | `app/agents.py` |
| One request | 10 minutes | Cloud Run setting in `Deploy_CLI.md` |

The app's own log records the topics, tool names and time taken, never the message or the email address.
