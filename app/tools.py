"""
The four tools the agents can use. No AI in this file, so it can all be tested without a key.

Each tool's docstring is part of the prompt: the model reads it to decide when to call the
tool. When something goes wrong, a tool returns "Error: ..." as text, so the agent can read
it. All tools are read-only.

Tools are created fresh for each message. The employee's email is fixed inside the access
tools, so the model can never choose whose account it sees.
"""

import json
import re
from pathlib import Path

from crewai.tools import tool

DATA_DIR = Path(__file__).parent.parent / "data"
ARTICLES_DIR = DATA_DIR / "articles"


# ---------------------------------------------------------------- Plain helpers

def read_data(name):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def clean_app(app):
    """Return the app's official spelling, or the text itself if there is no such app."""
    wanted = re.sub(r"\s+", "", str(app)).lower()
    return next((a for a in read_data("policy.json")["apps"] if a.lower() == wanted), str(app).strip())


def apps_in(text):
    """Return every known app named in the text. 'Code Hub' counts as CodeHub."""
    found = []
    for app in read_data("policy.json")["apps"]:
        words = re.findall(r"[A-Z][a-z]+", app)
        if re.search(rf"\b{r'\s*'.join(words)}\b", text, re.I):
            found.append(app)
    return found


def find_account(email):
    return read_data("accounts.json").get(email.strip().lower())


NO_ACCOUNT = "Error: no account for this email address."


def describe_account(account):
    limit = read_data("policy.json")["password_days"]
    age = account["password_age_days"]
    if age > limit:
        password = f"password expired {age - limit} days ago"
    else:
        password = f"password expires in {limit - age} days"
    minutes = account.get("unlocks_in_minutes")
    state = (f"locked after too many wrong passwords, unlocks by itself in {minutes} minutes"
             if minutes else "not locked")
    return (f"{account['name']}, {account['team']} team; account {state}; {password}; "
            f"has these apps: {', '.join(account['apps'])}")


def access_decision(account, app):
    """Apply the access rule. The answer always starts with 'allowed' or 'not allowed'."""
    app, apps = clean_app(app), read_data("policy.json")["apps"]
    if app not in apps:
        return f"Error: no app called '{app}'. Known apps: {', '.join(apps)}."
    if app in account["apps"]:
        return f"allowed: this employee already has {app}"
    if account["team"] in apps[app]:
        return f"allowed: the {account['team']} team may have {app}. The IT team still has to turn it on"
    return f"not allowed: {app} is only for these teams: {', '.join(apps[app])}"


def article_names():
    return sorted(p.stem for p in ARTICLES_DIR.glob("*.md"))


def article_text(name):
    return (ARTICLES_DIR / f"{name}.md").read_text(encoding="utf-8")


def record(tool_log, agent, name, tool_input, result):
    """Save what a tool really returned. python_checks() compares the draft with this."""
    tool_log.append({"agent": agent, "tool": name, "input": tool_input, "result": result})
    return result


# ---------------------------------------------------------------- The four tools

def make_access_tools(email, tool_log):
    @tool("get_account")
    def get_account() -> str:
        """Look up the account of the employee who wrote the message: team, whether it is
        locked, the password's age and the apps they have. Takes no input."""
        account = find_account(email)  # the email comes from Python, not the model
        result = describe_account(account) if account else NO_ACCOUNT
        return record(tool_log, "access", "get_account", "", result)

    @tool("check_access")
    def check_access(app: str) -> str:
        """Decide whether the employee who wrote the message may have an app, and why. app is
        its name, such as TeamChat. Use it only when they ask to get an app or ask whether they
        may have it. The answer is final."""
        account = find_account(email)
        result = access_decision(account, app) if account else NO_ACCOUNT
        return record(tool_log, "access", "check_access", clean_app(app), result)

    return [get_account, check_access]


def make_device_tools(tool_log):
    @tool("list_articles")
    def list_articles() -> str:
        """List the name and title of every help article. Takes no input. Call this first."""
        lines = [f"{name}: {article_text(name).splitlines()[0].lstrip('# ')}"
                 for name in article_names()]
        return record(tool_log, "device", "list_articles", "", "\n".join(lines))

    @tool("read_article")
    def read_article(name: str) -> str:
        """Return the text of one help article. name must be exactly as given by
        list_articles, such as 'printer-offline'."""
        names = article_names()
        if name in names:  # also blocks paths such as ../accounts.json
            result = article_text(name)
        else:
            result = f"Error: no article called '{name}'. Available: {', '.join(names)}."
        return record(tool_log, "device", "read_article", name, result)

    return [list_articles, read_article]
