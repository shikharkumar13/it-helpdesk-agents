"""
Sends traces to Langfuse, so you can see what each agent did, how long it took and what it cost.

Off unless LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set. Traces hold the full text: the
employee's email address and message, the prompts, the tool results and the draft. Our own log
never does.
"""

import logging
import os
import threading
from contextlib import contextmanager

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

log = logging.getLogger("it_helpdesk")

client = None  # the Langfuse client, or None while tracing is off


def error_kinds(error):
    """Name an error and what caused it, without its text: 'RuntimeError < AuthenticationError 401'."""
    kinds = []
    while error and len(kinds) < 6:
        kinds.append(f"{type(error).__name__} {getattr(error, 'status_code', '')}".strip())
        error = error.__cause__ or error.__context__
    return " < ".join(kinds)


class SendingFailed(logging.Handler):
    """Replaces the sender's own error, which could quote what it was sending."""

    def emit(self, record):
        log.warning("tracing: Langfuse could not be reached or refused the traces")


# ---------------------------------------------------------------- Start and stop

def start(label="live"):
    """Turn tracing on if the keys are set. A problem here is logged and never raised."""
    global client
    public_key, secret_key = os.getenv("LANGFUSE_PUBLIC_KEY"), os.getenv("LANGFUSE_SECRET_KEY")
    if client or not (public_key and secret_key):
        return
    try:
        from langfuse import Langfuse
        from openinference.instrumentation.crewai import CrewAIInstrumentor
        from openinference.instrumentation.openai import OpenAIInstrumentor

        sender = logging.getLogger("opentelemetry.exporter.otlp.proto.http.trace_exporter")
        sender.handlers, sender.propagate = [SendingFailed(logging.ERROR)], False
        # The label goes on the resource as well, because the libraries' own spans don't get it
        provider = TracerProvider(resource=Resource.create({"langfuse.environment": label}))
        new_client = Langfuse(public_key=public_key, secret_key=secret_key, tracer_provider=provider,
                              environment=label)
        CrewAIInstrumentor().instrument(tracer_provider=provider)
        OpenAIInstrumentor().instrument(tracer_provider=provider)
        client = new_client
    except Exception as e:
        log.warning("tracing is off: %s", error_kinds(e))


def finish(seconds=30):
    """Send what is still waiting, and wait for it no longer than this many seconds.

    Cloud Run can cut the CPU as soon as a reply is sent, so the web app calls this before it
    replies. Traces that are not sent in time stay in the queue for the next call.
    """
    if not client:
        return

    def send():
        try:
            client.flush()
        except Exception as e:
            log.warning("tracing: %s", error_kinds(e))

    sender = threading.Thread(target=send, daemon=True)
    sender.start()
    sender.join(seconds)
    if sender.is_alive():
        log.warning("tracing: Langfuse is slow, so the traces were not all sent yet")


# ---------------------------------------------------------------- Used by the desk

class Step:
    """One span. Does nothing while tracing is off, and never raises."""

    def __init__(self, span=None):
        self.span = span

    def _try(self, action):
        if self.span:
            try:
                action()
            except Exception as e:
                log.warning("tracing: %s", error_kinds(e))

    def note(self, **details):
        """Add details, such as status="draft_ready"."""
        self._try(lambda: self.span.update(metadata=details))

    def text(self, **texts):
        """Add input= or output=."""
        self._try(lambda: self.span.update(**texts))

    def score(self, passed, comment=""):
        """Mark the whole trace as passed or failed."""
        self._try(lambda: self.span.score_trace(name="passed", value=int(passed), data_type="BOOLEAN",
                                                comment=comment or None))


@contextmanager
def step(name):
    """Everything the agents do inside this block belongs to one step."""
    try:
        opened = client.start_as_current_observation(name=name) if client else None
        current = Step(opened.__enter__() if opened else None)
    except Exception as e:
        log.warning("tracing: %s", error_kinds(e))
        opened, current = None, Step()
    try:
        yield current
    except Exception as e:
        current.note(error=error_kinds(e))
        raise
    finally:
        if opened:
            try:
                opened.__exit__(None, None, None)
            except Exception as e:
                log.warning("tracing: %s", error_kinds(e))
