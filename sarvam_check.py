"""One Sarvam AI chat completion, to check the API key works.

    .venv/bin/python sarvam_check.py

The key is read from SARVAM_API_KEY (the project's .env file is loaded by app.config).
"""
import os
import sys

import app.config  # noqa: F401 - loads .env into the environment
from sarvamai import SarvamAI

key = os.environ.get("SARVAM_API_KEY")
if not key:
    sys.exit("SARVAM_API_KEY is not set. Paste your key into .env after SARVAM_API_KEY=")

client = SarvamAI(api_subscription_key=key)
response = client.chat.completions(
    model="sarvam-105b-conversations",
    messages=[{"role": "user", "content": "Namaste! Introduce yourself in one short sentence in Hindi."}],
)
print(response.choices[0].message.content)
