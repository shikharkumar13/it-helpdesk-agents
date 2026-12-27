"""Runs one agent at a time and reads its JSON answer."""

import json
import logging
import os

from crewai import LLM, Agent, Crew, Task

from app import prompts, tools

logging.getLogger("crewai.llms.base_llm").setLevel(logging.ERROR)  # hide token-count notices

DEFAULT_MODEL = "openai/gpt-6-luna"
MAX_ITER = 8        # how many rounds one agent may take
CALL_SECONDS = 45   # time limit for one call to the model
AGENT_SECONDS = 90  # time limit for one agent
TOPICS = ("access", "device")
ACCESS_ANSWERS = ("yes", "no", "not_discussed")


class BadAnswer(Exception):
    """An agent returned something that can't be read."""


def ask_agent(who, prompt, agent_tools=()):
    """Give one agent one task, let it work, and return its answer as text."""
    llm = LLM(model=os.getenv("OPENAI_MODEL") or DEFAULT_MODEL, timeout=CALL_SECONDS)
    agent = Agent(**who, llm=llm, tools=list(agent_tools), max_iter=MAX_ITER,
                  max_execution_time=AGENT_SECONDS)
    task = Task(description=prompt, agent=agent, expected_output="A single JSON object")
    return str(Crew(agents=[agent], tasks=[task], cache=False).kickoff())


def parse_json(text):
    """Pull the {...} object out of the AI's reply, even if it added ```fences``` or chatter."""
    start, end = text.find("{"), text.rfind("}")
    try:
        return json.loads(text[start:end + 1])
    except ValueError:
        raise BadAnswer("the answer is not JSON")


def quoted(message):
    return json.dumps(message, ensure_ascii=False)


def read_facts(answer):
    facts = answer.get("facts")
    if not isinstance(facts, list) or not all(isinstance(f, str) for f in facts):
        raise BadAnswer("the facts are not a list of texts")
    return facts


# ---------------------------------------------------------------- The four agents

def run_triage(message):
    answer = parse_json(ask_agent(prompts.TRIAGE,
                                  prompts.TRIAGE_TASK.format(message=quoted(message))))
    topics, apps = answer.get("topics"), answer.get("requested_apps")
    if not isinstance(topics, list) or any(t not in TOPICS for t in topics):
        raise BadAnswer("triage gave an unknown topic")
    if not isinstance(answer.get("needs_human"), bool):
        raise BadAnswer("triage did not say whether a person is needed")
    if not isinstance(apps, list) or not all(isinstance(a, str) for a in apps):
        raise BadAnswer("triage gave unreadable app names")
    return {"topics": [t for t in TOPICS if t in topics],
            "requested_apps": list(dict.fromkeys(tools.clean_app(a) for a in apps if a.strip())),
            "needs_human": answer["needs_human"],
            "reason": str(answer.get("reason") or "")}


def run_access_agent(email, message, requested_apps, tool_log):
    prompt = prompts.ACCESS_TASK.format(message=quoted(message),
                                        requested_apps=", ".join(requested_apps) or "none")
    return read_facts(parse_json(ask_agent(prompts.ACCESS, prompt,
                                           tools.make_access_tools(email, tool_log))))


def run_device_agent(message, tool_log):
    prompt = prompts.DEVICE_TASK.format(message=quoted(message))
    return read_facts(parse_json(ask_agent(prompts.DEVICE, prompt,
                                           tools.make_device_tools(tool_log))))


def run_writer(message, facts, draft=None, problems=()):
    """Write a reply. To correct one, pass the earlier draft and the problems found in it."""
    prompt = prompts.WRITER_TASK.format(message=quoted(message),
                                        facts="\n".join(f"- {f}" for f in facts) or "- none")
    if draft:
        prompt += prompts.FIX_TASK.format(draft=json.dumps(draft, ensure_ascii=False),
                                          problems="\n".join(f"- {p}" for p in problems))
    answer = parse_json(ask_agent(prompts.WRITER, prompt))
    reply, access = answer.get("reply"), answer.get("access")
    if not isinstance(reply, str) or not reply.strip() or access not in ACCESS_ANSWERS:
        raise BadAnswer("the writer's answer is incomplete")
    return {"reply": reply.strip(), "access": access}
