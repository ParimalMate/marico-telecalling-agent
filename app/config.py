"""Central place for file paths and settings, so every module agrees.

Settings can come from environment variables or from a `.env` file in the
project folder (one KEY=value per line). Keep API keys in `.env`, never in code.
"""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

EXCEL_PATH = DATA_DIR / "Marico_Synthetic_Data.xlsx"
DB_PATH = DATA_DIR / "marico.db"
ENV_PATH = PROJECT_ROOT / ".env"


def _load_env_file(path: Path = ENV_PATH) -> None:
    """Read KEY=value lines from .env into the environment (real env vars win)."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file()

# ---------- which language model to use ----------
# LLM_PROVIDER: sarvam (default when a Sarvam key is set), gemini (free tier), groq, or ollama (local).
LLM_PROVIDER = os.environ.get("LLM_PROVIDER") or ("sarvam" if os.environ.get("SARVAM_API_KEY") else "gemini")

DEFAULT_MODELS = {
    "gemini": "gemini-3.5-flash-lite",   # fastest usable free model (~1-2 s per reply, Dec 2026)
    "groq": "openai/gpt-oss-120b",
    "sarvam": "sarvam-105b",
    "ollama": "qwen3:8b",
}
# The agent's model, and optional separate models for the test harness roles.
LLM_MODEL = os.environ.get("LLM_MODEL") or DEFAULT_MODELS.get(LLM_PROVIDER, "")
SIM_MODEL = os.environ.get("SIM_MODEL") or LLM_MODEL
JUDGE_MODEL = os.environ.get("JUDGE_MODEL") or LLM_MODEL
# Optional thinking level for models that support it (e.g. "low"); unset = provider default.
LLM_REASONING_EFFORT = os.environ.get("LLM_REASONING_EFFORT") or None
# How many test scenarios to run at once. Free tiers allow few requests per minute.
SCENARIO_WORKERS = int(os.environ.get("SCENARIO_WORKERS") or 1)
