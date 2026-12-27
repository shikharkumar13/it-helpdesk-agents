import pytest

from app.checks import python_checks

TRIAGE = {"topics": ["access"], "requested_apps": ["CodeHub"]}
GET = {"agent": "access", "tool": "get_account", "input": "",
       "result": "Carla, Engineering team; account locked, unlocks by itself in 25 minutes; has these apps: TeamChat"}
YES = {"agent": "access", "tool": "check_access", "input": "CodeHub", "result": "allowed: the Engineering team may have CodeHub"}
NO = {**YES, "result": "not allowed: CodeHub is only for these teams: Engineering"}
ARTICLE = {"agent": "device", "tool": "read_article", "input": "reset-password", "result": "Open https://password.example.com on any device."}


def check(reply, access, log, triage=TRIAGE):
    return python_checks({"reply": reply, "access": access}, triage, log)


def test_a_correct_draft_passes():
    reply = "You may have CodeHub. Wait 25 minutes, then open https://password.example.com."
    assert check(reply, "yes", [GET, YES, ARTICLE]) == []
    assert check("Wait 25 min.", "yes", [GET, YES]) == []


@pytest.mark.parametrize("time", ["30 minutes", "25 hours", "2 days", "a 90-day limit"])
def test_invented_time(time):
    problems = check(f"Wait {time}.", "yes", [GET, YES])
    assert len(problems) == 1 and "not in any tool result" in problems[0]


@pytest.mark.parametrize("link", ["https://evil.example.com", "www.evil.com", "https://password.example.com.evil.com/x"])
def test_invented_link(link):
    problems = check(f"Open {link}.", "yes", [GET, YES, ARTICLE])
    assert len(problems) == 1 and "The link" in problems[0]


def test_wrong_access_answer():
    assert "should be no" in check("Yes!", "yes", [GET, NO])[0]
    assert "should be yes" in check("Sorry, no.", "no", [GET, YES])[0]
    assert "should be yes" in check("Hello.", "not_discussed", [GET, YES])[0]


def test_unknown_app():
    assert "LedgerPro" in check("You may have Ledger Pro.", "yes", [GET, YES])[0]


def test_the_lookups_must_have_happened():
    assert check("Hello.", "not_discussed", []) == ["The account was never looked up",
                                                    "Access to CodeHub was never checked"]
    assert check("Hello.", "not_discussed", [], {"topics": ["device"], "requested_apps": []}) == []


def test_two_apps_with_different_decisions():
    assert "different access decisions" in check("Yes and no.", "yes", [GET, YES, {**NO, "input": "LedgerPro"}])[0]
