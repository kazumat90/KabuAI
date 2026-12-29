import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env", encoding="utf-8-sig")


class Config:
    KABU_API_BASE_URL = os.getenv(
        "KABU_API_BASE_URL",
        "http://localhost:18080/kabusapi"
    ).rstrip("/")

    KABU_API_PASSWORD = os.getenv(
        "KABU_API_PASSWORD", ""
    )

    KABU_API_TIMEOUT = int(
        os.getenv("KABU_API_TIMEOUT", "10")
    )

    KABU_API_ENABLED = (
        os.getenv("KABU_API_ENABLED", "false").lower()
        == "true"
    )

    TRADING_MODE = "PAPER"


