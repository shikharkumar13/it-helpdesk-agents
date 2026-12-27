"""
IT Helpdesk (multi-agent pattern)

  1. Triage       decides what the message is about, and whether a person must take over
  2. Specialists  the access agent, the device agent, or both, collect facts with their tools
  3. Writer       turns the facts into one reply
  4. Check        Python compares the reply with the tool results. The writer gets one more try

Nothing is ever sent or changed: a person reads every draft.

Try it:  python -m app.desk dev@example.com "My VPN won't connect."
"""

import json
import sys

from app import agents, tracing
from app.checks import python_checks, access_decisions


def handle_ticket(email, message):
    """Run the agents and return the result. Raises an exception if the AI can't be reached."""
    with tracing.step("ticket") as step:
        step.text(input={"email": email, "message": message})
        result = run_agents(email, message, step)
        step.note(status=result["status"], topics=result["topics"], tools=result["tools"])
        step.text(output=result)
        return result


def run_agents(email, message, step):
    triage, facts, tool_log, notes = None, [], [], []

    def result(status, draft=None, reason=""):
        return {"status": status, "reason": reason,
                "topics": triage["topics"] if triage else [],
                "draft": draft["reply"] if draft else None,
                "access": draft["access"] if draft else None,
                "facts": facts, "tools": [c["tool"] for c in tool_log],
                "steps": list_steps(triage, tool_log, notes)}

    try:
        triage = agents.run_triage(message)
        if triage["needs_human"] or not triage["topics"]:
            return result("needs_human",
                          reason=triage["reason"] or "The message fits none of the topics.")

        if "access" in triage["topics"]:
            facts += agents.run_access_agent(email, message, triage["requested_apps"], tool_log)
            if len(access_decisions(tool_log)) > 1:  # one reply has room for one access answer
                return result("needs_human", reason="The apps have different access answers.")
        if "device" in triage["topics"]:
            facts += agents.run_device_agent(message, tool_log)

        draft = agents.run_writer(message, facts)
        notes.append("[writer] draft written")
        problems = python_checks(draft, triage, tool_log)
        if problems:
            step.note(writer_retried=True)
            notes += [f"[check] {p}" for p in problems]
            draft = agents.run_writer(message, facts, draft, problems)
            notes.append("[writer] draft corrected")
            problems = python_checks(draft, triage, tool_log)
    except agents.BadAnswer as e:
        notes.append(f"[error] {e}")
        return result("needs_human", reason="An agent gave an answer that could not be read.")

    if problems:
        notes += [f"[check] {p}" for p in problems]
        return result("needs_human", reason="The draft did not pass the checks.")
    notes.append("[check] passed")
    return result("draft_ready", draft)


def list_steps(triage, tool_log, notes):
    """Describe what happened, one line per step."""
    steps = []
    if triage:
        steps.append(f"[triage] topics: {', '.join(triage['topics']) or 'none'} | "
                     f"asks for: {', '.join(triage['requested_apps']) or 'none'} | "
                     f"needs a person: {'yes' if triage['needs_human'] else 'no'}")
    for call in tool_log:
        lines = call["result"].splitlines()
        more = " ..." if len(lines) > 1 else ""
        shown = json.dumps(call["input"]) if call["input"] else ""
        steps.append(f"[{call['agent']}] {call['tool']}({shown}) -> {lines[0]}{more}")
    return steps + notes


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit('Usage: python -m app.desk EMAIL "MESSAGE"')
    tracing.start()
    outcome = handle_ticket(sys.argv[1], sys.argv[2])
    tracing.finish()
    print("\n".join(outcome["steps"]))
    print(f"\nStatus: {outcome['status']} {outcome['reason']}\n\n{outcome['draft'] or ''}")
