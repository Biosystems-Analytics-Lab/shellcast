"""
Common PQPF data processing
Steps:
1. Pick the PPP forecast cycle and list the 24-hour exceedance files for download.
2. Download, crop to the state, and convert each file to a GeoTIFF.

Source: WPC Probabilistic Precipitation Portal (see constants.PPP_*). Each GRIB2 file
holds one exceedance band for one 24-hour window, so the band comes from the file name.
"""

import logging
import os
import re
import sys
import urllib.error
import warnings
from collections import Counter
from datetime import datetime, timedelta, timezone

import constants as ct
import utils
from shapely.errors import ShapelyDeprecationWarning

warnings.filterwarnings("ignore", category=ShapelyDeprecationWarning)

logger = logging.getLogger(__name__)


def _lead_counts(listing, cycle_tag):
    """
    Count the files (bands) per forecast hour (the "f" number) that a cycle's listing
    has.
    Returns (Counter[int]): Forecast hour -> number of files.
    """
    pattern = re.compile(rf"_{cycle_tag}f(\d{{3}})\.grib2$")
    return Counter(int(m.group(1)) for name in listing if (m := pattern.search(name)))


class PQPFProcs:
    def __init__(self, configs):
        """
        Initialize PQPF processing class.

        Args:
            configs (DirectoryConfig): Configuration and directory management instance
        """
        self.config = configs.config
        self.state = configs.state
        self.grb_raw_dir = configs.grb_raw_dir
        self.tiffs_dir = configs.tiffs_dir
        self.grb_subsets_dir = configs.grb_subsets_dir
        self.inputs_dir = configs.inputs_dir
        self.outfile_date = None

    def get_input_files(self):
        """
        Check that the CMU and lease spatial data are already in the state's inputs
        folder (data/pqpf/<state>/inputs). They are not downloaded; the developers are
        emailed and the run stops when the lease shapefile parts are missing.
        """
        logger.info(f"[Use local CMU and leases spatial data: {self.inputs_dir}]")
        lease_stem = os.path.splitext(self.config[self.state]["LEASE_SHP"])[0]
        required = [f"{lease_stem}{ext}" for ext in (".shp", ".shx", ".dbf")]
        missing = [
            f for f in required if not os.path.isfile(os.path.join(self.inputs_dir, f))
        ]
        if missing:
            msg = f"Input files missing in {self.inputs_dir}: {missing}"
            logger.error(msg)
            utils.record_run_problem(msg)
            utils.send_email(msg, self.state)
            sys.exit(1)
        logger.info(f"{len(os.listdir(self.inputs_dir))} files in inputs folder.")
        logger.info(utils.done_str)

    @staticmethod
    def ppp_cycle_candidates():
        """
        PPP forecast cycles to try, newest first (UTC, naive datetimes): the current UTC
        hour and the ct.PPP_CYCLE_COUNT - 1 hours before it.
        PPP_CYCLE (YYYYMMDDHH) overrides the list, for testing or rerunning a past
        cycle. In test mode (PPP_TEST_MODE) the newest cycle in latest_cycle.txt is
        used.
        """
        override = os.environ.get("PPP_CYCLE")
        if override:
            return [datetime.strptime(override, "%Y%m%d%H")]
        if ct.ppp_test_mode():
            latest = utils.http_get_text(f"{ct.PPP_BASE_URL}/latest_cycle.txt")
            return [datetime.strptime(latest.split()[0], "%Y%m%d%H")]
        # Cycles are in UTC whatever the machine's timezone is
        now = datetime.now(timezone.utc).replace(
            minute=0, second=0, microsecond=0, tzinfo=None
        )
        return [now - timedelta(hours=i) for i in range(ct.PPP_CYCLE_COUNT)]

    @staticmethod
    def ppp_listing(cycle_tag):
        """
        List the 24-hour exceedance files online for a cycle.
        Args:
            cycle_tag (str): Cycle as YYYYMMDDHH
        Returns (set[str] | None): File names, or None if the cycle is not online (404).
        """
        url = f"{ct.PPP_BASE_URL}/ppp_co_24hr_{cycle_tag}/"
        try:
            html = utils.http_get_text(url)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
        return set(re.findall(r'href="(ndfd_co_pp24ige[^"]+\.grib2)"', html))

    @staticmethod
    def ppp_earliest_lead(listing, cycle_tag):
        """
        Smallest forecast hour (the "f" number) published for a cycle, or None.
        Used in test mode, when the cycle is not an early-morning one.
        """
        leads = _lead_counts(listing, cycle_tag)
        return min(leads) if leads else None

    @staticmethod
    def ppp_day_options(day, cycle_hour):
        """
        Forecast hours (the "f" numbers) that can serve ShellCast day N for a cycle,
        best first, each with the hours of the day it covers (24 or 12). A window
        ending at 12Z (7 AM EST) on cycle date + N covers the full day: f = end - cycle
        hour (see ct.ppp_day_ends). Day 3 also has the 12-hour daytime window ending
        00Z on D+3.
        Returns (list[tuple[int, int]]): (forecast hour, hours covered).
        """
        return [
            (end - cycle_hour, 24 if end == 24 * day + 12 else 12)
            for end in ct.ppp_day_ends(day)
        ]

    @staticmethod
    def ppp_available_leads(listing, cycle_tag):
        """Sorted forecast hours (the "f" numbers) published for a cycle."""
        return sorted(_lead_counts(listing, cycle_tag))

    @staticmethod
    def _append_log(file_name, text):
        """
        Append a UTC-timestamped line to logs/<file_name>. A failure to write is only
        logged: these files are diagnostics and must not stop the analysis.
        """
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        log_dir = os.path.join(ct.ROOT_DIR, "logs")
        try:
            os.makedirs(log_dir, exist_ok=True)
            with open(os.path.join(log_dir, file_name), "a") as f:
                f.write(f"{now}  {text}\n")
        except OSError as e:
            logger.warning(f"Could not write logs/{file_name}: {e}")

    @staticmethod
    def record_ppp_hours(cycle_tag, listing):
        """
        Append one line to logs/ppp_f_hours.txt: the forecast hours (the "f" numbers) of
        the 24-hour files online for a cycle right now, with the number of files
        (bands) per hour, and the hours ShellCast days 1-3 need. It shows when each
        window is published.
        Args:
            cycle_tag (str): Cycle as YYYYMMDDHH
            listing (set[str] | None): File names from ppp_listing (None: not online)
        """
        if listing is None:
            online = "cycle not online (404)"
        else:
            counts = _lead_counts(listing, cycle_tag)
            online = " ".join(f"f{h:03d}({n})" for h, n in sorted(counts.items()))
            online = online or "no files"
        cycle_hour = int(cycle_tag[-2:])
        needed = " ".join(
            "/".join(f"f{h:03d}" for h, _ in PQPFProcs.ppp_day_options(d, cycle_hour))
            for d in (1, 2, 3)
        )
        PQPFProcs._append_log(
            "ppp_f_hours.txt", f"cycle {cycle_tag}  {online}  | needed: {needed}"
        )

    def plan_ppp_files(self, cycle_dt, listing, days, bands):
        """
        Choose the file for every (day, band) from a cycle's listing.
        A day is taken from the first window that has every band (see ppp_day_options).
        Returns (tuple[list[dict], list[int]]): One dict per file (url, local_name,
            cycle, day, lead, hours, band) for the days the cycle has, and the days it
            lacks.
        """
        cycle_tag = cycle_dt.strftime("%Y%m%d%H")
        cycle_dir = f"{ct.PPP_BASE_URL}/ppp_co_24hr_{cycle_tag}"
        test_mode = ct.ppp_test_mode()
        if test_mode:
            first_lead = self.ppp_earliest_lead(listing, cycle_tag)
            if first_lead is None:
                logger.warning(f"Cycle {cycle_tag}: no files in listing.")
                return [], list(days)
        plan = []
        missing_days = []
        for day in days:
            if test_mode:
                # Earliest window, then +24 h and +48 h (still 24 h apart).
                options = [(first_lead + 24 * (day - 1), 24)]
            else:
                options = self.ppp_day_options(day, cycle_dt.hour)
            for lead, hours in options:
                names = {
                    band: (
                        f"ndfd_co_pp24ige{ct.PPP_BANDS[band]}_{cycle_tag}"
                        f"f{lead:03d}.grib2"
                    )
                    for band in bands
                }
                if all(n in listing for n in names.values()):
                    break
            else:
                have = self.ppp_available_leads(listing, cycle_tag)
                needs = " or ".join(f"f{h:03d}" for h, _ in options)
                has = f"f{have[0]:03d} to f{have[-1]:03d}" if have else "no files"
                logger.warning(
                    f"Cycle {cycle_tag}: no complete window for ShellCast day {day} "
                    f"(needs {needs}). The cycle has {has}."
                )
                missing_days.append(day)
                continue
            for band, name in names.items():
                plan.append(
                    {
                        "url": f"{cycle_dir}/{name}",
                        # Saved under the NOAA file name, unchanged.
                        "local_name": name,
                        "cycle": cycle_tag,
                        "day": day,
                        "lead": lead,
                        "hours": hours,
                        "band": band,
                    }
                )
        return plan, missing_days

    def get_files_to_download(self, days=(1, 2, 3), bands=None):
        """
        Pick the PPP cycle and list its PQPF files for download.

        Tries each cycle from ppp_cycle_candidates(), newest first, and uses the first
        one that is online and has a file for every requested day. When no cycle has
        them all, the cycle with the most days is used for those days only, and the
        developers are emailed. When no cycle has any day the developers are emailed
        and the run stops. The choice is appended to logs/ppp_used.txt.

        Args:
            days (tuple[int]): ShellCast days to get (1 = today ... 3 = in 2 days)
            bands (list[float]): Exceedance bands in inches. Default:
                ct.PPP_DOWNLOAD_BANDS
        Returns (list[dict]): Files to download (see plan_ppp_files).
        """
        logger.info("[PQPF files to download]")
        if ct.ppp_test_mode():
            logger.warning(
                "PPP_TEST_MODE is ON: using the newest cycle and its earliest 24-hour "
                "windows, NOT the real f024/f048/f072 days. Results are for testing "
                "only; database saves and notifications are disabled."
            )
        bands = [ct.ppp_band(b) for b in (bands or ct.PPP_DOWNLOAD_BANDS)]
        bands = sorted(set(bands))
        unknown = [b for b in bands if b not in ct.PPP_BANDS]
        if unknown:
            msg = f"PQPF bands not available on the portal: {unknown}"
            logger.error(msg)
            utils.record_run_problem(msg)
            utils.send_email(msg, self.state)
            sys.exit(1)
        chosen = None
        partial = []
        skipped = []
        for cycle_dt in self.ppp_cycle_candidates():
            cycle_tag = cycle_dt.strftime("%Y%m%d%H")
            hh = f"{cycle_dt.hour:02d}Z"
            try:
                listing = self.ppp_listing(cycle_tag)
            except Exception as e:
                logger.warning(f"Cycle {cycle_tag}: listing failed: {e}")
                skipped.append(f"{hh} listing failed ({e})")
                continue
            self.record_ppp_hours(cycle_tag, listing)
            if listing is None:
                logger.warning(f"Cycle {cycle_tag} is not online.")
                skipped.append(f"{hh} not online")
                continue
            plan, missing = self.plan_ppp_files(cycle_dt, listing, days, bands)
            if not missing:
                chosen = (cycle_dt, plan, missing)
                break
            skipped.append(f"{hh} missing day {','.join(map(str, missing))}")
            if plan:
                partial.append((cycle_dt, plan, missing))
        if chosen is None and partial:
            # max keeps the first of equals, i.e. the newest cycle
            chosen = max(partial, key=lambda p: len(p[1]))
        if chosen is None:
            msg = f"No usable PPP forecast cycle found. Skipped: {'; '.join(skipped)}."
            logger.error(msg)
            utils.record_run_problem(msg)
            self.email_developers_once(msg)
            sys.exit(1)
        cycle_dt, plan, missing = chosen
        leads = {item["day"]: item["lead"] for item in plan}
        used = self.ppp_used_text(cycle_dt, leads, days)
        logger.info(f"Using PPP cycle {cycle_dt:%Y%m%d%H}Z: {used}")
        for item in plan:
            logger.info(
                f'day {item["day"]} f{item["lead"]:03d} {item["band"]}" '
                f"-> {item['local_name']}"
            )
        self.record_ppp_used(cycle_dt, used, skipped)
        if missing:
            msg = (
                f"PPP cycle {cycle_dt:%Y%m%d%H}Z is used without day "
                f"{', '.join(map(str, missing))}: no forecast for those days. "
                f"{used}. Skipped: {'; '.join(skipped) or 'none'}."
            )
            logger.warning(msg)
            try:
                self.email_developers_once(msg)
            except SystemExit:
                logger.error("Developer email could not be sent; continuing.")
        return plan

    def email_developers_once(self, msg):
        """
        Email the developers about the PPP data, once per problem: NC, SC and FL each
        run the cycle selection and would all send the same message. The last message
        sent is kept in data/pqpf/ppp_last_email.txt (outside the raw folder, which is
        cleaned for every state); a state that finds the same message there skips it.
        """
        msg = f"{datetime.now(timezone.utc):%Y-%m-%d} UTC. {msg}"
        marker = os.path.join(ct.PQPF_DATA_DIR, "ppp_last_email.txt")
        try:
            with open(marker) as f:
                if f.read() == msg:
                    logger.info("Developers already emailed about this; not repeated.")
                    return
        except OSError:
            pass
        utils.send_email(msg, self.state)
        try:
            with open(marker, "w") as f:
                f.write(msg)
        except OSError as e:
            logger.warning(f"Could not write {marker}: {e}")

    @staticmethod
    def ppp_used_text(cycle_dt, leads, days):
        """
        One-line summary of the forecast hour used for each day and the day 3 coverage,
        e.g. "day1 f026  day2 f050  day3 f062  day 3: 12h (daytime only)".
        Args:
            cycle_dt (datetime): The cycle
            leads (dict[int, int]): Day -> forecast hour, for the days that have data
            days (tuple[int]): The days that were asked for
        """
        text = "  ".join(
            f"day{d} f{leads[d]:03d}" if d in leads else f"day{d} none" for d in days
        )
        if 3 in days:
            if 3 not in leads:
                text += "  day 3: none"
            elif cycle_dt.hour + leads[3] == ct.PPP_DAY3_SHORT_END:
                text += "  day 3: 12h (daytime only)"
            else:
                text += "  day 3: 24h (full)"
        return text

    @staticmethod
    def record_ppp_used(cycle_dt, used, skipped):
        """
        Append one line to logs/ppp_used.txt: the cycle and forecast hours the analysis
        uses (ppp_used_text) and the cycles that were skipped, with the reason.
        """
        PQPFProcs._append_log(
            "ppp_used.txt",
            f"cycle {cycle_dt:%Y%m%d%H}  {used}  "
            f"| skipped: {'; '.join(skipped) or 'none'}",
        )

    def find_local_ppp_files(self, days, bands):
        """
        PQPF files already in the raw directory for one of the candidate cycles, from
        an earlier state's download in the same run: the data is CONUS-wide, so the
        portal is not needed again.
        Args:
            days (tuple[int]): ShellCast days needed
            bands (list[float]): Exceedance bands in inches (None for all of them)
        Returns (tuple[str, dict[int, int]] | None): The newest cycle (YYYYMMDDHH)
            whose files for every requested day and band are present, with the forecast
            hour of each day, else None.
        """
        resolved = {ct.ppp_band(b) for b in (bands or ct.PPP_DOWNLOAD_BANDS)}
        if any(b not in ct.PPP_BANDS for b in resolved):
            return None
        wanted_bands = {ct.PPP_BANDS[b] for b in resolved}
        # An hour counts when every wanted band is there. The day of an hour comes from
        # the cycle hour and the forecast hour (ppp_day_options).
        for cycle_dt in self.ppp_cycle_candidates():
            tag = cycle_dt.strftime("%Y%m%d%H")
            pattern = re.compile(rf"^ndfd_co_pp24ige(\d+p\d+)_{tag}f(\d{{3}})\.grib2$")
            bands_by_hour = {}
            for fname in os.listdir(self.grb_raw_dir):
                m = pattern.match(fname)
                path = os.path.join(self.grb_raw_dir, fname)
                if m and os.path.isfile(path) and os.path.getsize(path) > 0:
                    bands_by_hour.setdefault(m.group(2), set()).add(m.group(1))
            complete = sorted(
                int(h) for h, b in bands_by_hour.items() if wanted_bands <= b
            )
            if not days:
                continue
            found = {}
            for day in days:
                if ct.ppp_test_mode():
                    # Test mode: the earliest hours, 24 h apart, are days 1, 2, 3
                    if len(complete) >= day:
                        found[day] = complete[day - 1]
                    continue
                for lead, _ in self.ppp_day_options(day, cycle_dt.hour):
                    if lead in complete:
                        found[day] = lead
                        break
            if len(found) == len(days):
                return tag, found
        return None

    def download_pqpf(self, days=(1, 2, 3), bands=None):
        """
        Download today's PQPF files into the raw directory, which is shared by all
        states (the data is CONUS-wide). Files already there are kept, and if they
        cover every requested day and band the portal is not contacted at all. Files
        from another cycle are removed after the new ones are in, so cycles never mix
        and the previous data stays if the download fails.
        Args:
            days (tuple[int]): ShellCast days to get
            bands (list[float]): Exceedance bands in inches (None for all of them)
        """
        local = self.find_local_ppp_files(days, bands)
        if local:
            cycle, leads = local
            plan = []
            logger.info(
                f"PQPF files of cycle {cycle}Z are already in {self.grb_raw_dir}; "
                "the portal is not used."
            )
        else:
            plan = self.get_files_to_download(days, bands)
            cycle = plan[0]["cycle"]
            leads = {item["day"]: item["lead"] for item in plan}
        cycle_dt = datetime.strptime(cycle, "%Y%m%d%H")
        used = self.ppp_used_text(cycle_dt, leads, days)
        logger.info(f"PPP in use: cycle {cycle}Z  {used}")
        logger.info("[Download PQPF files]")
        try:
            for item in plan:
                fpath = os.path.join(self.grb_raw_dir, item["local_name"])
                if os.path.exists(fpath) and os.path.getsize(fpath) > 0:
                    continue
                utils.http_download(item["url"], fpath)
                logger.info(f"{item['local_name']} downloaded.")
            # NOAA names end with _{cycle}f{hour}.grib2
            keep_tag = f"_{cycle}f"
            for fname in os.listdir(self.grb_raw_dir):
                if fname.endswith(ct.GRB_EXTENSIONS) and keep_tag not in fname:
                    os.remove(os.path.join(self.grb_raw_dir, fname))
                    logger.info(f"{fname} removed (not part of this cycle).")
            if plan and 3 in days:
                # A later window can replace a shorter one (f073 for f062). The days
                # come from the hours on disk, so the replaced file must go.
                planned = {item["local_name"] for item in plan}
                planned_bands = {item["band"] for item in plan}
                for fname in os.listdir(self.grb_raw_dir):
                    parsed = utils.parse_pqpf_filename(fname)
                    if (
                        fname.endswith(ct.GRB_EXTENSIONS)
                        and keep_tag in fname
                        and fname not in planned
                        and parsed
                        and parsed[1] in planned_bands
                    ):
                        os.remove(os.path.join(self.grb_raw_dir, fname))
                        logger.info(f"{fname} removed (replaced by a later window).")
            logger.info(utils.done_str)
        except Exception as e:
            utils.error_process("PQPF file download failed.", e)

    def check_grb_files(self):
        """
        Check downloaded PQPF data is current.

        Returns (bool): True when the analysis results may be saved to the database.
        """
        logger.info("[Check GRB files dates]")
        to_db_bool = False
        grb_files = os.listdir(self.grb_raw_dir)
        # Cycle dates in the file names are UTC
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        grb_file_dates = []
        for f in grb_files:
            if f.endswith(ct.GRB_EXTENSIONS):
                # ndfd_co_pp24ige{band}_{YYYYMMDD}{CC}f{HHH}.grib2 -> YYYYMMDD
                match = re.search(r"_(\d{8})\d{2}f\d{3}\.", f)
                if match:
                    grb_file_dates.append(match.group(1))
        unique_dates = list(set(grb_file_dates))
        if len(unique_dates) == 1:
            dt = datetime.strptime(unique_dates[0], "%Y%m%d")
            self.outfile_date = datetime.strftime(dt, "%Y-%m-%d")
            # In test mode the cycle date may not be today's date; run the analysis
            # anyway (saving to the database is blocked separately in
            # utils.save_to_db).
            if self.outfile_date == today_str or ct.ppp_test_mode():
                to_db_bool = True
            logger.info(f"Date of data: {self.outfile_date}")
            logger.info(utils.done_str)
            if not to_db_bool:
                msg = (
                    f"The PPP data is dated {self.outfile_date}, not today "
                    f"({today_str} UTC), so the analysis ran but nothing was saved to "
                    "the database."
                )
                utils.record_run_problem(msg)
                self.email_developers_once(msg)
            return to_db_bool
        else:
            msg = "All GRB files need to have the same date."
            logger.error(msg)
            detail = (
                f"{msg} Found dates: {sorted(unique_dates) or 'no PPP files'}. The "
                "analysis did not run and nothing was saved to the database."
            )
            utils.record_run_problem(detail)
            self.email_developers_once(detail)
            sys.exit(0)

    def small_grib(self, grb_fpath):
        """
        Crop one GRIB2 file to the state's LON_WE / LAT_SN box and save it as GeoTIFF
        in the subsets directory. GDAL is used because the PPP files are
        JPEG2000-packed, which wgrib2 cannot decode (see utils.crop_grib_to_geotiff).
        """
        grb_fname = os.path.basename(grb_fpath)
        try:
            stem = os.path.splitext(grb_fname)[0]
            out_path = os.path.join(self.grb_subsets_dir, f"sbs_{stem}.tif")
            utils.crop_grib_to_geotiff(
                grb_fpath,
                out_path,
                self.config[self.state]["LON_WE"],
                self.config[self.state]["LAT_SN"],
            )
            logger.info(f"{grb_fname} --- cropped")

        except Exception as e:
            msg = f"{grb_fname} --- subset GRIB file failed."
            utils.error_process(msg, e)

    def small_grb(self) -> None:
        """
        Crop GRB files in small area.
        """
        logger.info("[Subset GRB file for small area]")
        try:
            utils.delete_files(self.grb_subsets_dir)
            grbs = utils.list_files(self.grb_raw_dir, ct.GRB_EXTENSIONS)
            if grbs:
                if self.state == "FL":
                    # Florida uses day 1 only
                    day_tags = utils.pqpf_day_tags(grbs)
                    day1_hours = [h for h, d in day_tags.items() if d == 1]
                    for grb in grbs:
                        parsed = utils.parse_pqpf_filename(os.path.basename(grb))
                        if parsed and parsed[0] in day1_hours:
                            self.small_grib(grb)
                else:
                    for grb in grbs:
                        self.small_grib(grb)
            logger.info(utils.done_str)

        except Exception as e:
            msg = "Subset GRIB file failed."
            utils.error_process(msg, e)

    def grb_to_tiff(self, thresholds=None) -> None:
        """
        Transform cropped PQPF files to Tiff: tp_{24 * day}h_{band}.tif, e.g.
        tp_24h_1p0.tif (day 1, 1.0"). The band and NOAA forecast hour come from the
        file name; the day is the one that hour stands for (utils.pqpf_day_tags), so
        day 3 is tp_72h_*.tif whether it is the 12 h or the 24 h window. NC and SC read
        these.
        Thresholds without a PPP band (e.g. 1.5", 2.5") are read from the band given by
        constants.PPP_THRESHOLD_BAND_MAP (1.0", 2.0").
        Args:
            thresholds (List[float]): Unique rainfall thresholds, or None for all the
                bands
        """
        logger.info("[Transform GRB to Tiff for each threshold]")
        try:
            bands = None
            if thresholds is not None:
                bands = {float(ct.ppp_band(t)) for t in thresholds}
                logger.info(f"PPP bands: {sorted(bands)}")
            self._subset_to_tiffs(bands)
            logger.info(utils.done_str)
        except Exception as e:
            msg = "GRB to TIFF transformation failed."
            utils.error_process(msg, e)

    def _subset_to_tiffs(self, bands) -> None:
        """
        Write one GeoTIFF per cropped subset file (see grb_to_tiff).
        Args:
            bands (set[float] | None): Only these bands (None for all)
        """
        utils.delete_files(self.tiffs_dir)
        dst_srs = "EPSG:4326" if self.state == "FL" else None
        subsets = sorted(
            f for f in os.listdir(self.grb_subsets_dir) if f.endswith(".tif")
        )
        day_tags = utils.pqpf_day_tags(subsets)
        for hour_tag, day in day_tags.items():
            logger.info(f"Forecast hour {hour_tag} is ShellCast day {day}.")
        for fname in subsets:
            parsed = utils.parse_pqpf_filename(fname)
            if parsed is None:
                continue
            hour_tag, band = parsed
            day = day_tags.get(hour_tag)
            if day is None:
                continue
            if bands is not None and band not in bands:
                continue
            rainfall_str = str(band).replace(".", "p")
            tiff_path = os.path.join(
                self.tiffs_dir, f"{ct.TIFF_PREFIX}_{24 * day}h_{rainfall_str}.tif"
            )
            utils.run_gdal_to_tiff(
                os.path.join(self.grb_subsets_dir, fname), tiff_path, [1], dst_srs
            )
