"""Paths, WPC Probabilistic Precipitation Portal (PPP) settings, and run-mode flags."""

import os
from datetime import datetime, timezone
from pathlib import Path

# [ Directories ]
ROOT_DIR = Path(__file__).resolve().parent.parent
PQPF_DATA_DIR = os.path.join(ROOT_DIR, "data/pqpf")
TP_DATA_DIR = os.path.join(ROOT_DIR, "data/tp")
TP_DATA_CATALOG_PATH = os.path.join(TP_DATA_DIR, "tpxmrg_inventory.json")

# [ File path ] Python settings (DB, state shapefiles, notifications)
CONFIG_INI = os.path.join(ROOT_DIR, "analysis_settings.ini")
# Section of CONFIG_INI with the database connection.
DB_CONFIG_SECTION = "gcp.mysql"

# [ PQPF: WPC Probabilistic Precipitation Portal (PPP), CONUS ]
# Replaces the legacy ftp.wpc.ncep.noaa.gov/pqpf/conus/pqpf_24hr feed (retired
# ~2026-11-30). Layout:
# {PPP_BASE_URL}/ppp_co_24hr_{YYYYMMDDHH}/ndfd_co_pp24ige{band}_{YYYYMMDDHH}f{HHH}.grib2
PPP_BASE_URL = "https://ftp-wpc.ncep.noaa.gov/prob_precip_portal/co"
# Cycles are hourly but only the last ~4 stay online. The cycles to try are the current
# UTC hour and the PPP_CYCLE_COUNT - 1 hours before it, newest first, so the run time
# decides the cycle (run between ~06:30Z and ~11:45Z, same UTC date as the cycle).
# Override for testing or reruns with the PPP_CYCLE environment variable (YYYYMMDDHH).
PPP_CYCLE_COUNT = 4
# ShellCast "day N" is the 24 h window ending 12Z (7 AM EST) on cycle date + N. A window
# end is counted in hours from 00Z of the cycle date, so the forecast hour (the "f"
# number) is end - cycle hour: day 1 ends at 36, day 2 at 60, day 3 at 84. Cycles up to
# 10Z stop at 72 (00Z on D+3, 7 PM EST), so day 3 then has only the 12 daytime hours
# (7 AM - 7 PM).
PPP_DAY3_SHORT_END = 72


def ppp_day_ends(day):
    """
    Window ends (hours after 00Z of the cycle date) that ShellCast accepts for a day,
    best first: the full 24 h day, and for day 3 also the 12 h daytime window.
    """
    full = 24 * day + 12
    return (full, PPP_DAY3_SHORT_END) if day == 3 else (full,)


# Exceedance band (inches) -> file name token.
PPP_BANDS = {
    0.01: "0p01",
    0.10: "0p10",
    0.25: "0p25",
    0.50: "0p50",
    1.0: "1p00",
    2.0: "2p00",
    3.0: "3p00",
    4.0: "4p00",
    6.0: "6p00",
    8.0: "8p00",
    12.0: "12p0",
}
# Bands ShellCast can use after PPP_THRESHOLD_BAND_MAP is applied.
PPP_DOWNLOAD_BANDS = [0.25, 0.5, 1.0, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0]
# Lease/FDACS rain thresholds with no PPP band -> the PPP band to use (provided by PI).
# Each entry except 0.2 steps down to the next lower band (higher probability, i.e.
# conservative). 0.2 -> 0.25 steps up: the legacy code rounded the 0.25" (6.35 mm)
# band to "0.2".
PPP_THRESHOLD_BAND_MAP = {0.2: 0.25, 1.5: 1.0, 2.5: 2.0, 5.0: 4.0, 16.0: 12.0}


def ppp_band(inches):
    """Map a rain threshold in inches to the PPP exceedance band to read."""
    try:
        value = float(inches)
    except (TypeError, ValueError):
        return inches
    return PPP_THRESHOLD_BAND_MAP.get(value, value)


def _env_flag(name):
    """True when the environment variable is set to 1, true, yes, or on."""
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def ppp_test_mode():
    """
    True when PPP_TEST_MODE is set (1/true/yes/on). Test mode lets the PQPF pipeline
    run at any time of day: it uses the newest cycle on the portal and the three
    earliest 24-hour windows it has (24 h apart) instead of the real f024/f048/f072
    days. The probabilities are not meaningful, so test mode never saves to the
    database or sends notifications.
    """
    return _env_flag("PPP_TEST_MODE")


def dry_run():
    """
    True when SHELLCAST_DRY_RUN is set (1/true/yes/on), or in PPP test mode. A dry run
    does the whole analysis with the real forecast windows but never saves to the
    database and never sends notifications (user or developer emails).
    """
    return _env_flag("SHELLCAST_DRY_RUN") or ppp_test_mode()


def grb_raw_subdir():
    """
    Folder (under PQPF_DATA_DIR) for downloaded PQPF files. Files keep their NOAA
    names, so test-mode downloads (same cycle, different forecast hours) get their own
    folder and a real run never mistakes them for its own.
    """
    return "raw_test" if ppp_test_mode() else "raw"


# [ FTP ] NOAA total precipitation (XMRG) files
TG_FTP_URL = "tgftp.nws.noaa.gov"
TG_FTP_CWD = "data/rfc/serfc/misc/"

# [ Regex Patterns ]
# PPP file names carry the UTC date of the forecast cycle, so "today" is the UTC date.
TODAY = datetime.now(timezone.utc).strftime("%Y%m%d")
# GeoTIFF names carry the ShellCast day as hours: tp_24h_{band}.tif, tp_48h_...,
# tp_72h_...
REG_PATTERN_TIFF_HOURS = r"_(\d+)h_"

# [ Prefixes ]
# Downloaded PQPF files keep the NOAA name:
# ndfd_co_pp24ige{band}_{YYYYMMDD}{CC}f{HHH}.grib2
TIFF_PREFIX = "tp"
GRB_EXTENSIONS = (".grb", ".grib2")

# [ Other ]
# Cell size (meters) of the PQPF Lambert grid.
GRB_RES_X = 2539.703
GRB_RES_Y = 2539.702

# Probability category for each mean-probability class, highest class first (see
# utils.probability_category).
CATEGORY_LABELS = [5, 4, 3, 2, 1]
