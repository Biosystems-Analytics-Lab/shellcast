"""Shared setup for per-state PQPF classes and the *_main.py entrypoints."""

import logging

import utils
from constants import DB_CONFIG_SECTION
from management import DirectoryConfig, NotificationConfig
from notifications import send_user_notifications
from pqpf_procs import PQPFProcs

logger = logging.getLogger(__name__)

BANNER = "=" * 50


class StatePQPFBase:
    """Common DirectoryConfig fields used by NC, SC, and FL PQPF classes."""

    def __init__(self, config_dirs, state: str):
        self.state = state
        self.config = config_dirs.config
        self.connect_str = config_dirs.connect_str
        self.grb_raw_dir = config_dirs.grb_raw_dir
        self.tiffs_dir = config_dirs.tiffs_dir
        self.lease_shp = config_dirs.lease_shp
        self.outputs_dir = config_dirs.outputs_dir
        self.date_today = config_dirs.date_today
        self.outfile_date = config_dirs.date_today.strftime("%Y-%m-%d")
        self.procs = PQPFProcs(config_dirs)
        self.save = self.config[f"{state}.SaveToDB"].getboolean("SAVE_TO_DB")


def run_state_analysis(
    state: str,
    pqpf_cls,
    *,
    before=None,
    prob_only_today: bool = False,
):
    """
    Log banner, optional pre-step, PQPF.main(), then user notifications.

    Args:
        state: State abbreviation (NC, SC, FL).
        pqpf_cls: Class with ``main()`` taking a DirectoryConfig.
        before: Optional zero-arg callable run before DirectoryConfig (e.g. FL XMRG).
        prob_only_today: Passed to send_user_notifications (FL).
    """
    logger.info(BANNER)
    logger.info(f"\tStart {state} ShellCast Analysis")
    logger.info(BANNER)

    utils.set_run_state(state)

    if before is not None:
        before()

    dir_config = DirectoryConfig(state, DB_CONFIG_SECTION)
    pqpf_cls(dir_config).main()
    send_user_notifications(
        dir_config,
        NotificationConfig(state),
        state,
        prob_only_today=prob_only_today,
    )
    logger.info(BANNER)
