"""
Configuration and directory management for PQPF data processing.
Uses properties for better encapsulation and control over directory paths.
"""

import configparser
import logging
import os
from datetime import datetime

import pytz
import utils
from constants import (
    CONFIG_INI,
    PQPF_DATA_DIR,
    ROOT_DIR,
    dry_run,
    grb_raw_subdir,
)

logger = logging.getLogger(__name__)

_SHELLCAST_DETAILS = "Visit https://go.ncsu.edu/shellcast for details."


def _load_config() -> configparser.ConfigParser:
    config = configparser.ConfigParser()
    config.read(CONFIG_INI)
    return config


class DirectoryConfig:
    def __init__(self, state: str, db: str):
        """
        Initialize configuration and directory management.

        Args:
            state (str): State abbreviation
            db (str): Database configuration section name
        """
        self._state = state.upper()
        self._db = db
        self._config = _load_config()
        self._date_today = datetime.now(pytz.timezone("America/New_York")).date()
        self._data_root = os.path.join(PQPF_DATA_DIR, self._state.lower())

    @property
    def state(self) -> str:
        """State abbreviation in uppercase."""
        return self._state

    @property
    def date_today(self) -> datetime.date:
        """Today's date in America/New_York timezone."""
        return self._date_today

    @property
    def config(self) -> configparser.ConfigParser:
        """Configuration parser instance."""
        return self._config

    @property
    def data_root(self) -> str:
        """Root directory for state-specific data."""
        return self._data_root

    @property
    def connect_str(self) -> str:
        """Database connection string."""
        return utils.get_connection_string(
            self._config[self._db], self._config[self._state]["DB_NAME"]
        )

    @property
    def inputs_dir(self) -> str:
        """Directory for input files."""
        return os.path.join(self._data_root, "inputs")

    def _cleared_path(self, *parts: str) -> str:
        """Join under data_root (or absolute parts) and recreate empty."""
        return utils.create_directory(os.path.join(*parts), delete=True)

    @property
    def outputs_dir(self) -> str:
        """Directory for output files (emptied on each access)."""
        return self._cleared_path(self._data_root, "outputs")

    @property
    def grb_raw_dir(self) -> str:
        """Directory for raw GRIB files."""
        return utils.create_directory(os.path.join(PQPF_DATA_DIR, grb_raw_subdir()))

    @property
    def intermediate_dir(self) -> str:
        """Parent for intermediate files. Not emptied — subsets/tiffs clear themselves."""
        return utils.create_directory(os.path.join(self._data_root, "intermediate"))

    @property
    def grb_subsets_dir(self) -> str:
        """Directory for subset GRIB files (emptied on each access)."""
        return self._cleared_path(self._data_root, "intermediate", "subsets")

    @property
    def tiffs_dir(self) -> str:
        """Directory for TIFF files (emptied on each access)."""
        return self._cleared_path(self._data_root, "intermediate", "tiffs")

    @property
    def lease_shp(self) -> str:
        """Path to lease shapefile."""
        return os.path.join(
            self._data_root, "inputs", self._config[self._state]["LEASE_SHP"]
        )


class NotificationConfig:
    """Notification settings from the configuration file, plus message templates."""

    def __init__(self, state: str = None):
        self.config = _load_config()
        self._state = state

    def _notification_section(self):
        """Return ``{STATE}.Notification`` section if present, else None."""
        if not self._state:
            return None
        key = f"{self._state}.Notification"
        return self.config[key] if key in self.config else None

    @property
    def notifications_enabled(self):
        """True when user notifications are on for the state (never in a dry run)."""
        if dry_run():
            logger.warning("DRY RUN: notifications are disabled.")
            return False
        if not self._state:
            logger.warning("No state specified for notification settings")
            return False

        section = self._notification_section()
        if section is not None and "ENABLE_NOTIFICATIONS" in section:
            return section.getboolean("ENABLE_NOTIFICATIONS")

        logger.warning(f"No notification setting found for {self._state}")
        return False

    @property
    def gmail_api_credential_file(self):
        return ROOT_DIR / self.config["Notification"]["GMAIL_API_CREDENTIAL_FILE"]

    @property
    def token_file(self):
        return ROOT_DIR / self.config["Notification"]["GMAIL_API_TOKEN_FILE"]

    @property
    def stored_procedure(self):
        return self.config["Notification"]["DB_STORED_PROCEDURE"]

    @property
    def scopes(self):
        return ["https://www.googleapis.com/auth/gmail.send"]

    @property
    def sender(self):
        return self.config["Notification"]["EMAIL_SENDER"]

    @property
    def subject_template(self):
        return "{} ShellCast Forecasts for {}"

    @property
    def lease_template(self):
        return (
            "One or more of your leases is at risk of closing today, tomorrow or in "
            f"2 days.\n{_SHELLCAST_DETAILS}"
        )

    @property
    def lease_template_today_only(self):
        return (
            "One or more of your leases is at risk of closing today\n"
            f"{_SHELLCAST_DETAILS}"
        )

    @property
    def notification_footer(self):
        return (
            "\nThese predictions are in no way indicative of whether or not a lease "
            "will actually be temporarily closed for harvest."
        )

    @property
    def dev_email_receivers(self):
        return self.config["Developer"]["EMAIL_RECEIVER"]

    @property
    def web_base_url(self):
        """State web base URL from [Web] WEB_URL_{STATE} in analysis_settings.ini."""
        if not self._state:
            logger.warning("No state specified for web URL")
            return ""
        key = f"WEB_URL_{self._state.upper()}"
        if "Web" in self.config and key in self.config["Web"]:
            return self.config["Web"][key].strip()
        logger.warning(f"No {key} in [Web] section of analysis_settings.ini")
        return ""

    @property
    def secret_key(self):
        """Secret key for unsubscribe tokens (env, then state INI, then shared)."""
        env_key = os.environ.get("EMAIL_SECRET_KEY")
        if env_key:
            return env_key

        section = self._notification_section()
        if section is not None and "EMAIL_SECRET_KEY" in section:
            return section["EMAIL_SECRET_KEY"]

        return self.config["Notification"]["EMAIL_SECRET_KEY"]
