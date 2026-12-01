"""Logging setup: console plus rotating info and error log files per state."""

import logging.config
import os
from pathlib import Path

LOGS_DIR = str(Path(Path().absolute().parent, "logs"))


def _rotating_file_handler(state, level, file_name):
    """Config of a handler writing to logs/<state>/<file_name> (10 MB, 20 backups)."""
    return {
        "level": level,
        "class": "logging.handlers.RotatingFileHandler",
        "formatter": "standard",
        "filename": os.path.join(LOGS_DIR, state.lower(), file_name),
        "maxBytes": 10485760,
        "backupCount": 20,
        "encoding": "utf8",
    }


def set_logging_config(state):
    """Logging dictConfig for a state."""
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "standard": {
                "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
            },
        },
        "handlers": {
            "console": {
                "level": "INFO",
                "class": "logging.StreamHandler",
                "formatter": "standard",
            },
            "info_file_handler": _rotating_file_handler(state, "INFO", "info.log"),
            "error_file_handler": _rotating_file_handler(state, "ERROR", "error.log"),
        },
        "loggers": {
            "": {
                "handlers": ["console", "info_file_handler", "error_file_handler"],
                "level": "INFO",
                "propagate": True,
            }
        },
    }


def create_log_files(state):
    """Create the state's log directory and empty info.log and error.log files."""
    log_dir = os.path.join(LOGS_DIR, state.lower())
    os.makedirs(log_dir, exist_ok=True)
    for file_name in ("info.log", "error.log"):
        Path(log_dir, file_name).touch()


def setup_logger(state):
    """Configure logging for a state and send warnings to the log."""
    logging.config.dictConfig(set_logging_config(state))
    logging.captureWarnings(True)
