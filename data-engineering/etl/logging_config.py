"""Logging for the ETL: one format, to the console and to a log file.

Call setup_logging() once when a run starts (pipeline.py does this).
Every module then gets its own logger with:
    logger = logging.getLogger(__name__)
"""
import logging
from pathlib import Path

# data-engineering/logs on a laptop, /app/logs in the Docker image (ignored by git: logs/).
LOG_DIR = Path(__file__).resolve().parents[1] / "logs"
LOG_FILE = LOG_DIR / "etl.log"
LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup_logging(level: int = logging.INFO) -> None:
    """Send log messages to the console and append them to logs/etl.log."""
    LOG_DIR.mkdir(exist_ok=True)
    logging.basicConfig(
        level=level,
        format=LOG_FORMAT,
        handlers=[
            logging.StreamHandler(),  # console
            logging.FileHandler(LOG_FILE, encoding="utf-8"),  # file (appends)
        ],
        force=True,  # replace any earlier setup, so calling it twice is harmless
    )
