"""Settings that must be in place before CrewAI is imported anywhere."""

import os

from dotenv import load_dotenv

# CrewAI sends anonymous usage data by default. Turn that off.
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")

load_dotenv()  # reads .env on your own computer. On the server there is no .env
