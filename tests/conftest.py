"""Fixed settings for the tests, so they don't depend on your .env file."""

import os

os.environ["APP_USERNAME"] = "helpdesk"
os.environ["APP_PASSWORD"] = "test-password"
os.environ["OPENAI_API_KEY"] = "not-a-real-key"
os.environ["LANGFUSE_PUBLIC_KEY"] = ""  # tests never send traces to the real Langfuse
os.environ["LANGFUSE_SECRET_KEY"] = ""
