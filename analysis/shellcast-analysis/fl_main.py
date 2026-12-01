"""ShellCast Florida daily analysis entrypoint."""

import sys
from pathlib import Path

sys.path.append(str(Path(Path().absolute(), "src")))

import setup_logging  # noqa: E402

STATE = "FL"
setup_logging.create_log_files(STATE)
setup_logging.setup_logger(STATE)

from fl_pqpf.fl_pqpf import FLPQPF  # noqa: E402
from fl_pqpf.tp_xmrg import TPXMRG  # noqa: E402
from state_pqpf_base import run_state_analysis  # noqa: E402

if __name__ == "__main__":
    run_state_analysis(
        STATE,
        FLPQPF,
        before=lambda: TPXMRG(STATE, 7).main(),
        prob_only_today=True,
    )
