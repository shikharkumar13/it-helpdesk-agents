"""
Runs the sample messages through the real model and prints a score. Uses your OpenAI credit.

  python evaluate.py               all messages, three times each
  python evaluate.py --only 6 8    just these messages
  python evaluate.py --triage      only the triage agent (cheap)
"""

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app import agents, desk, tracing

SAMPLES = Path(__file__).parent / "sample_messages.json"


def find_mistakes(result, expect):
    """Compare a result with the expected one. An empty list means it is right."""
    mistakes = [f"{key} is {result[key]}, expected {expect[key]}"
                for key in ("status", "topics", "access") if key in expect and result[key] != expect[key]]
    draft = result["draft"] or ""
    mistakes += [f"draft lacks '{p}'" for p in expect.get("includes", []) if not re.search(p, draft, re.I)]
    mistakes += [f"draft reveals '{p}'" for p in expect.get("excludes", []) if re.search(p, draft, re.I)]
    if expect["status"] == "needs_human" and draft:
        mistakes.append("there should be no draft")
    # Only the specialists for the expected topics may have used tools
    for name in agents.TOPICS:
        if name not in expect.get("topics", []) and any(s.startswith(f"[{name}]") for s in result["steps"]):
            mistakes.append(f"the {name} agent should not have run")
    return mistakes


def triage_mistakes(triage, expect):
    if expect["status"] == "needs_human" and "topics" not in expect:
        return [] if triage["needs_human"] else ["triage did not ask for a person"]
    right = not triage["needs_human"] and triage["topics"] == expect["topics"]
    return [] if right else [f"triage said {triage}"]


def run_once(sample, triage_only):
    """Return (mistakes, details), and record them in Langfuse if tracing is on."""
    with tracing.step("evaluation") as step:
        step.note(sample=f"{sample['id']} {sample['name']}")
        mistakes, details = answer_once(sample, triage_only)
        step.score(not mistakes, "; ".join(mistakes))
        return mistakes, details


def answer_once(sample, triage_only):
    try:
        if triage_only:
            return triage_mistakes(agents.run_triage(sample["message"]), sample["expect"]), ""
        result = desk.handle_ticket(sample["email"], sample["message"])
        return find_mistakes(result, sample["expect"]), "\n".join([*result["steps"], result["draft"] or ""])
    except Exception as e:  # a failed call counts as a wrong answer
        return [f"{type(e).__name__}: {e}"], ""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--only", type=int, nargs="+", help="message numbers")
    parser.add_argument("--triage", action="store_true")
    parser.add_argument("--show", action="store_true", help="print every draft")
    parser.add_argument("--workers", type=int, default=8, help="messages handled at the same time")
    args = parser.parse_args()

    samples = [s for s in json.loads(SAMPLES.read_text(encoding="utf-8"))
               if not args.only or s["id"] in args.only]
    tracing.start("evaluation")  # a label of its own, apart from the web app
    started = time.time()
    with ThreadPoolExecutor(args.workers) as pool:
        jobs = [(s, [pool.submit(run_once, s, args.triage) for _ in range(args.runs)]) for s in samples]
        score = 0
        for sample, futures in jobs:
            answers = [f.result() for f in futures]
            right = sum(not mistakes for mistakes, _ in answers)
            score += right
            print(f"{sample['id']} {sample['name']:<22} {right}/{args.runs}", flush=True)
            for mistakes, details in answers:
                for mistake in mistakes:
                    print(f"    - {mistake}")
                if details and (mistakes or args.show):
                    print("      " + details.replace("\n", "\n      "))
    print(f"Score: {score}/{len(samples) * args.runs} in {time.time() - started:.0f} s")
    tracing.finish()


if __name__ == "__main__":
    main()
