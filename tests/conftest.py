"""Test-wide environment isolation for eager model imports."""

import os


os.environ["CHAT_API_KEY"] = "test-chat-api-key"
os.environ["EMBEDDING_API_KEY"] = "test-embedding-api-key"
