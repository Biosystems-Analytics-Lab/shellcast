"""
Email the developers when a state has no probabilities in its database for today,
whatever the reason: the analysis crashed, did not run, found no data, or could not
save. Run it after the state scripts, with the Cloud SQL proxy open:

    python check_saved.py NC=0 SC=1 FL=0

Each argument is a state and the exit code of its script, which goes into the email.
When a state recorded why it did not save (logs/<state>_problem.txt), that reason is
included. For Florida, missing XMRG files in data/tp/tpxmrg_inventory.json are used
if no reason was recorded.
In a dry run nothing is emailed (utils.send_email only logs).
"""

import json
import logging
import sys
from datetime import datetime
from pathlib import Path

sys.path.append(str(Path(Path().absolute(), "src")))

import constants as ct  # noqa: E402
import utils  # noqa: E402
from fl_pqpf.tp_xmrg import missing_tp_file_names  # noqa: E402
from management import DirectoryConfig  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

STATES = ("NC", "SC", "FL")
# Same count utils.save_to_db checks after saving.
COUNT_TODAY = "SELECT COUNT(*) FROM cmu_probabilities WHERE DATE(created) = CURDATE()"

logger = logging.getLogger(__name__)


def count_saved_today(state):
    """Number of rows saved today in the state's database."""
    engine = create_engine(DirectoryConfig(state, ct.DB_CONFIG_SECTION).connect_str)
    try:
        with engine.connect() as conn:
            return conn.execute(text(COUNT_TODAY)).scalar()
    finally:
        engine.dispose()


def inventory_is_today(inventory, today=None):
    """True when the XMRG inventory names include today's date (MMDDYYYY)."""
    today = today or datetime.now().strftime("%m%d%Y")
    for item in inventory:
        for ele in item.get("values", []):
            if today in ele.get("tpxmrg_name", ""):
                return True
    return False


def fl_missing_xmrg_reason():
    """Florida XMRG files marked missing in today's inventory, or None."""
    try:
        with open(ct.TP_DATA_CATALOG_PATH, encoding="utf-8") as f:
            inventory = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    if not inventory_is_today(inventory):
        return None
    missing = missing_tp_file_names(inventory)
    if not missing:
        return None
    label = "file" if len(missing) == 1 else "files"
    return f"XMRG {label} not found on NOAA FTP: " + ", ".join(missing)


def describe_problems(counts, exit_codes, reasons=None):
    """
    List the states that have nothing saved today.
    Args:
        counts (dict[str, int | Exception]): Rows saved today per state, or the error
            raised while counting them
        exit_codes (dict[str, str]): Exit code of each state's script (may be empty)
        reasons (dict[str, str] | None): Why each state did not save, when recorded
    Returns (list[str]): One block per state with a problem.
    """
    reasons = reasons or {}
    problems = []
    for state, count in counts.items():
        code = exit_codes.get(state)
        ran = "" if code is None else f" (script exit code {code})"
        why = reasons.get(state)
        if isinstance(count, Exception):
            line = f"{state}: could not check the database: {count}{ran}"
        elif count == 0:
            line = f"{state}: no probabilities saved today{ran}."
        else:
            continue
        if why:
            line = f"{line}\nWhy: {why}"
        problems.append(line)
    return problems


def main(args):
    """Check every state; email the developers about the ones with nothing saved."""
    exit_codes = dict(arg.split("=", 1) for arg in args)
    counts = {}
    for state in STATES:
        try:
            counts[state] = count_saved_today(state)
        except Exception as e:
            counts[state] = e
        logger.info(f"{state}: {counts[state]} rows saved today")
    reasons = {}
    for state in STATES:
        why = utils.read_run_problem(state)
        if not why and state == "FL":
            why = fl_missing_xmrg_reason()
        if why:
            reasons[state] = why
    problems = describe_problems(counts, exit_codes, reasons)
    if not problems:
        return 0
    message = "ShellCast analysis: data is NOT in the database.\n" + "\n".join(problems)
    logger.error(message)
    utils.send_email(message)
    return 1


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    sys.exit(main(sys.argv[1:]))
