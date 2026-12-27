import pytest

from app import tools


def use(email, name, log=None, **inputs):
    made = tools.make_access_tools(email, [] if log is None else log)
    return next(t for t in made if t.name == name).run(**inputs)


def test_get_account():
    assert use("anna@example.com", "get_account") == (
        "Anna, Design team; account not locked; password expires in 70 days; has these apps: TeamChat")
    assert use(" Anna@Example.com ", "get_account").startswith("Anna, Design team")
    assert "unlocks by itself in 25 minutes" in use("carla@example.com", "get_account")
    assert "password expired 5 days ago" in use("dev@example.com", "get_account")


def test_the_model_cannot_choose_the_account():
    get_account, check_access = tools.make_access_tools("ben@example.com", [])
    assert get_account.args_schema.model_json_schema().get("properties", {}) == {}
    assert list(check_access.args_schema.model_json_schema()["properties"]) == ["app"]


def test_unknown_employee():
    assert use("mallory@example.com", "get_account") == tools.NO_ACCOUNT
    assert use("mallory@example.com", "check_access", app="TeamChat") == tools.NO_ACCOUNT


@pytest.mark.parametrize("email, app, start", [
    ("anna@example.com", "SketchBoard", "allowed: the Design team may have SketchBoard"),
    ("anna@example.com", " sketch board ", "allowed: the Design team may have SketchBoard"),
    ("anna@example.com", "TeamChat", "allowed: this employee already has TeamChat"),
    ("ben@example.com", "LedgerPro", "not allowed: LedgerPro is only for these teams: Finance"),
    ("ben@example.com", "Minesweeper", "Error: no app called 'Minesweeper'"),
])
def test_check_access(email, app, start):
    assert use(email, "check_access", app=app).startswith(start)


def test_apps_in():
    assert tools.apps_in("I use codehub and Team Chat, not a ledger.") == ["TeamChat", "CodeHub"]


@pytest.mark.parametrize("days, text", [(89, "expires in 1 days"), (90, "expires in 0 days"), (91, "expired 1 days ago")])
def test_password_limit(days, text):
    account = {"name": "A", "team": "Design", "password_age_days": days, "apps": []}
    assert text in tools.describe_account(account)


def test_articles():
    list_articles, read_article = tools.make_device_tools([])
    assert len(list_articles.run().splitlines()) == 5
    assert "vpn-wont-connect: VPN won't connect" in list_articles.run()
    assert "gateway" in read_article.run(name="vpn-wont-connect")


@pytest.mark.parametrize("name", ["../accounts.json", "../accounts", "/etc/passwd", "", "slow-laptop.md"])
def test_only_articles_can_be_read(name):
    _, read_article = tools.make_device_tools([])
    assert read_article.run(name=name).startswith("Error: no article")


def test_every_call_is_logged():
    log = []
    result = use("anna@example.com", "check_access", log, app="sketchboard")
    assert log == [{"agent": "access", "tool": "check_access", "input": "SketchBoard", "result": result}]
