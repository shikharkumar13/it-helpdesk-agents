"""
Exact checks on a draft. They compare it with what the tools really returned (tool_log),
not with what an agent says they returned.
"""

import re

from app.tools import apps_in

PERIOD = re.compile(r"(\d+)[\s-]*(minute|min|hour|day|week|month)s?\b", re.I)
LINK = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]+", re.I)


def periods(text):
    """Return every period of time in the text: 25 minutes, 1 day, 90-day."""
    return {(int(n), {"min": "minute"}.get(unit.lower(), unit.lower())) for n, unit in PERIOD.findall(text)}


def links(text):
    """Return every web address in the text, without the full stop that may follow it."""
    return {link.rstrip(".,;:!?/").lower() for link in LINK.findall(text)}


def access_decisions(tool_log):
    """Return what check_access decided: {"yes"}, {"no"}, both, or an empty set."""
    return {"yes" if c["result"].startswith("allowed") else "no" for c in tool_log
            if c["tool"] == "check_access" and not c["result"].startswith("Error")}


def python_checks(draft, triage, tool_log):
    """Return a list of problems found in the draft. An empty list means it passed."""
    problems = []
    reply = draft["reply"]
    results = "\n".join(c["result"] for c in tool_log if not c["result"].startswith("Error"))

    for number, unit in sorted(periods(reply) - periods(results)):
        problems.append(f"The time '{number} {unit}(s)' is not in any tool result")

    for link in sorted(links(reply) - links(results)):
        problems.append(f"The link {link} is not in any tool result")

    for app in sorted(set(apps_in(reply)) - set(apps_in(results))):
        problems.append(f"The app {app} is not in any tool result. Don't mention it")

    decisions = access_decisions(tool_log)
    if len(decisions) > 1:
        problems.append("The message covers apps with different access decisions")
    else:
        expected = decisions.pop() if decisions else "not_discussed"
        if draft["access"] != expected:
            problems.append(f"The access answer is {draft['access']}, but should be {expected}")

    if "access" in triage["topics"]:
        if not any(c["tool"] == "get_account" for c in tool_log):
            problems.append("The account was never looked up")
        checked = {c["input"] for c in tool_log if c["tool"] == "check_access"}
        for app in triage["requested_apps"]:
            if app not in checked:
                problems.append(f"Access to {app} was never checked")
    return problems
