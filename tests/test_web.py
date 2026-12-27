import os
import subprocess
import sys
import time
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import desk, main, tracing

LOGIN = ("helpdesk", "test-password")
TICKET = {"email": "anna@example.com", "message": "My secret laptop is slow"}
RESULT = {"status": "draft_ready", "reason": "", "topics": ["access"], "draft": "Hi", "access": "no",
          "facts": [], "tools": ["get_account"], "steps": []}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "daily_limit", main.DailyLimit())
    monkeypatch.setattr(desk, "handle_ticket", lambda email, message: RESULT)
    return TestClient(main.app)


def test_health_needs_no_password(client):
    reply = client.get("/health")
    assert (reply.status_code, reply.text) == (200, "ok")


@pytest.mark.parametrize("login", [None, ("helpdesk", "wrong"), ("wrong", "test-password"), ("helpdesk", "")])
def test_password_is_needed(client, login):
    for path in ["/", "/docs", "/openapi.json"]:
        assert client.get(path, auth=login).status_code == 401
    assert client.post("/api/tickets", json=TICKET, auth=login).status_code == 401


def test_page_and_docs(client):
    assert "IT Helpdesk" in client.get("/", auth=LOGIN).text
    assert client.get("/docs", auth=LOGIN).status_code == 200
    assert "/api/tickets" in client.get("/openapi.json", auth=LOGIN).json()["paths"]


def test_browser_checks_for_a_newer_page(client):
    assert client.get("/", auth=LOGIN).headers["cache-control"] == "no-cache"


def test_a_ticket(client):
    reply = client.post("/api/tickets", json=TICKET, auth=LOGIN)
    assert (reply.status_code, reply.json()) == (200, RESULT)


@pytest.mark.parametrize("change", [{"message": "x" * 2001}, {"message": "  "}, {"email": "secret"}, {"email": None}])
def test_invalid_input(client, change):
    reply = client.post("/api/tickets", json={**TICKET, **change}, auth=LOGIN)
    assert reply.status_code == 422
    assert "2,000" in reply.json()["detail"] and "secret" not in reply.text


def test_longest_message_is_accepted(client):
    assert client.post("/api/tickets", json={**TICKET, "message": "é" * 2000}, auth=LOGIN).status_code == 200


def test_huge_request(client):
    assert client.post("/api/tickets", json={**TICKET, "message": "x" * 30_000}, auth=LOGIN).status_code == 413


def test_daily_limit(client):
    for _ in range(main.DAILY_LIMIT):
        assert client.post("/api/tickets", json=TICKET, auth=LOGIN).status_code == 200
    reply = client.post("/api/tickets", json=TICKET, auth=LOGIN)
    assert reply.status_code == 429 and "daily limit" in reply.json()["detail"]
    main.daily_limit.day = date(2020, 1, 1)  # a new day starts
    assert client.post("/api/tickets", json=TICKET, auth=LOGIN).status_code == 200


def test_errors_are_plain_and_private(client, monkeypatch, caplog):
    def broken(email, message):
        try:
            raise TimeoutError(message)
        except TimeoutError as e:
            raise RuntimeError(f"key sk-123 failed for {email}: {message}") from e
    monkeypatch.setattr(desk, "handle_ticket", broken)
    reply = client.post("/api/tickets", json=TICKET, auth=LOGIN)
    assert reply.status_code == 503
    for secret in ["sk-123", "anna@", "secret laptop"]:
        assert secret not in reply.text and secret not in caplog.text
    assert "RuntimeError < TimeoutError" in caplog.text


def test_other_libraries_stay_out_of_the_log():
    code = ("import logging, app.main; logging.getLogger('crewai.x').error('secret laptop'); "
            "logging.error('secret laptop'); app.main.log.info('our line')")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert "our line" in done.stderr and "secret laptop" not in done.stderr + done.stdout


def test_log_has_no_message_or_email(client, caplog):
    client.post("/api/tickets", json=TICKET, auth=LOGIN)
    assert "tools=get_account" in caplog.text
    assert "anna@" not in caplog.text and "secret laptop" not in caplog.text


def test_no_password_no_start():
    done = subprocess.run([sys.executable, "-c", "import app.main"], capture_output=True, text=True,
                          env={**os.environ, "APP_PASSWORD": ""})
    assert done.returncode != 0 and "APP_PASSWORD is not set" in done.stderr


def test_the_web_app_turns_on_tracing():
    code = "import app.main; from app import tracing; print(bool(tracing.client))"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env={**os.environ, "LANGFUSE_PUBLIC_KEY": "pk-test", "LANGFUSE_SECRET_KEY": "sk-test",
                               "LANGFUSE_BASE_URL": "http://127.0.0.1:9"})
    assert done.stdout.strip() == "True"


def test_waiting_traces_are_sent_when_the_app_stops(monkeypatch):
    sent = []
    monkeypatch.setattr(tracing, "finish", lambda seconds: sent.append(True))
    with TestClient(main.app):
        assert sent == []
    assert sent == [True]


@pytest.mark.parametrize("fails", [False, True])
def test_traces_are_sent_before_the_reply(client, monkeypatch, fails):
    order = []

    def handle(email, message):
        order.append("agents")
        if fails:
            raise RuntimeError
        return RESULT
    monkeypatch.setattr(desk, "handle_ticket", handle)
    monkeypatch.setattr(tracing, "finish", lambda seconds: order.append("traces"))
    assert client.post("/api/tickets", json=TICKET, auth=LOGIN).status_code == (503 if fails else 200)
    assert order == ["agents", "traces"]


def test_a_slow_langfuse_does_not_hold_up_the_reply(monkeypatch, caplog):
    class Slow:
        def flush(self):
            time.sleep(2)
    monkeypatch.setattr(tracing, "client", Slow())
    started = time.monotonic()
    tracing.finish(0.1)
    assert time.monotonic() - started < 1
    assert "Langfuse is slow" in caplog.text
