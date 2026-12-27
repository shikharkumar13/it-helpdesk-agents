FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 CREWAI_DISABLE_TELEMETRY=true
WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app app
COPY data data

# Don't run as the administrator. CrewAI needs a home folder it can write to.
RUN useradd --create-home desk
USER desk

# Cloud Run chooses the port and passes it in PORT
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
