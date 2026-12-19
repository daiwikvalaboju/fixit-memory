"""
All settings in one place, read from the .env file.
WHY: keys and URLs must never be written inside the code (they would leak on GitHub).
"""

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent   # the project folder
DATA_DIR = ROOT / "data"
RUNTIME_DIR = DATA_DIR / "runtime"               # files the app writes while running
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

load_dotenv(ROOT / ".env")

# The app's own database (complaints, repairs, workers, flats, settings).
DB_PATH = Path(os.getenv("FIXIT_DB", RUNTIME_DIR / "fixit.db"))

# Technical errors go to a log file for the developer; customers see simple messages instead.
LOG_PATH = RUNTIME_DIR / "fixit.log"
logging.basicConfig(filename=LOG_PATH, level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("fixit")


@dataclass(frozen=True)
class Settings:
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_model: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
    hindsight_url: str = os.getenv("HINDSIGHT_URL", "http://localhost:8888")
    hindsight_api_key: str | None = os.getenv("HINDSIGHT_API_KEY") or None  # only for Hindsight Cloud
    bank_id: str = os.getenv("BANK_ID", "green-meadows")


settings = Settings()
