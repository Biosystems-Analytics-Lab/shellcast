"""
Email the developers when a state has no probabilities in its database for today,
whatever the reason: the analysis crashed, did not run, found no data, or could not
save. Run it after the state scripts, with the Cloud SQL proxy open:

    python check_saved.py NC=0 SC=1 FL=0

Each argument is a state and the exit code of its script, which goes into the email.
In a dry run nothing is emailed (utils.send_email only logs).
"""

import logging
import sys
from pathlib import Path

sys.path.append(str(Path(Path().absolute(), "src")))

import utils  # noqa: E402
from constants import DB_CONFIG_SECTION  # noqa: E402
from management import DirectoryConfig  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

STATES = ("NC", "SC", "FL")
# Same count utils.save_to_db checks after saving.
COUNT_TODAY = "SELECT COUNT(*) FROM cmu_probabilities WHERE DATE(created) = CURDATE()"

logger = logging.getLogger(__name__)


def count_saved_today(state):
    """Number of rows saved today in the state's database."""
    engine = create_engine(DirectoryConfig(state, DB_CONFIG_SECTION).connect_str)
    try:
        with engine.connect() as conn:
            return conn.execute(text(COUNT_TODAY)).scalar()
    finally:
        engine.dispose()


def describe_problems(counts, exit_codes):
    """
    List the states that have nothing saved today.
    Args:
        counts (dict[str, int | Exception]): Rows saved today per state, or the error
            raised while counting them
        exit_codes (dict[str, str]): Exit code of each state's script (may be empty)
    Returns (list[str]): One line per state with a problem.
    """
    problems = []
    for state, count in counts.items():
        code = exit_codes.get(state)
        ran = "" if code is None else f" (script exit code {code})"
        if isinstance(count, Exception):
            problems.append(f"{state}: could not check the database: {count}{ran}")
        elif count == 0:
            problems.append(f"{state}: no probabilities saved today{ran}.")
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
    problems = describe_problems(counts, exit_codes)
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
