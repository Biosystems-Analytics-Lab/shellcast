"""ShellCast South Carolina daily analysis entrypoint."""

import sys
from pathlib import Path

sys.path.append(str(Path(Path().absolute(), "src")))

import setup_logging  # noqa: E402

STATE = "SC"
setup_logging.create_log_files(STATE)
setup_logging.setup_logger(STATE)

from sc_pqpf.sc_pqpf import SCPQPF  # noqa: E402
from state_pqpf_base import run_state_analysis  # noqa: E402

if __name__ == "__main__":
    run_state_analysis(STATE, SCPQPF)
