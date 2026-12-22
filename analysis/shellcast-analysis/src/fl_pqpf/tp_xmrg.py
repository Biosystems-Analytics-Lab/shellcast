"""
Download the hourly XMRG total precipitation (TP) files and process them with
xmrg_proc.sh.

Notes: Florida's maximum accumulation of total precipitation is 7 days. The ShellCast
forecasts the total precipitation for today. The forecast today and 6 days of past data
make up a total of 7 days. Operationally the XMRG window ends at 05Z (hour_from=6) so
the 6:40 AM ET cron run does not depend on 06Z, which is often posted after job start.
"""

import gzip
import json
import logging
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from ftplib import FTP, error_perm
from pathlib import Path
from typing import List

import constants as ct
import pytz
import utils

logger = logging.getLogger(__name__)


def divide_chunks(lst, n):
    """Yield successive n-sized chunks of a list."""
    for i in range(0, len(lst), n):
        yield lst[i : i + n]


class MissingTPGRBsError(Exception):
    """
    Raw XMRG Total Precipitation file directory must contain 120 (5 days), 144 (6 days),
    or 163 (7days) files.
    """


class TPXMRG:
    def __init__(self, state, hour_from):
        """
        Download the XMRG GRIB files for the past 120 hours (5 days) from NOAA's FTP
        site. Upon downloading 120 XMRG GRIB files, run the [xmrg_proc.sh] command to
        process them.

        Args:
            state (str): Abbreviated state name in upper case.
            hour_from (int): End of the XMRG window in Eastern local hour. Required
                files run through (hour_from - 1)Z. Production uses 6 so the newest
                file is 05Z (available before the 6:40 AM ET job).
        """
        self.state = state.upper()
        self.tp_proc_sh = os.path.join(os.path.dirname(__file__), "xmrg_proc.sh")
        self.tp_raw_dir = os.path.join(ct.TP_DATA_DIR, "raw")
        utils.create_directory(self.tp_raw_dir)
        self.hour_from = hour_from
        self.max_threshold_days = 6

    def list_required_tp_data(self) -> List[str]:
        """
        List required total precipitation files: one per hour for the past
        max_threshold_days days, counted back from hour_from today.
        Returns:
            file_names: A list of hourly total precipitation date and time.
        """
        try:
            today = datetime.now(pytz.timezone("America/New_York")).today()
            days_in_hours = self.max_threshold_days * 24
            file_names = []
            new_datetime = today.replace(hour=self.hour_from, minute=0, second=0)

            while days_in_hours > 0:
                past = new_datetime - timedelta(hours=days_in_hours)
                dt_format = past.strftime("%m%d%Y%H")
                fname = f"xmrg{dt_format}z.grb"
                file_names.append(fname)
                days_in_hours -= 1

            return file_names

        except Exception as e:
            logger.error(e)
            utils.record_run_problem(f"Could not list required XMRG files: {e}")
            sys.exit(1)

    def list_existing_tp_data(self) -> List[str]:
        """
        List names of existing XMRG files.

        Returns:
            exist_files: A list of existing XMRG files.
        """
        exist_files = [f.name for f in Path(self.tp_raw_dir).glob("xmrg*.grb")]
        return exist_files

    def ungz(self, gz_fpath):
        """Decompress a .gz file next to itself and delete the .gz file."""
        unzipped = str(gz_fpath).split(".gz")[0]
        with gzip.open(gz_fpath, "rb") as rf:
            with open(unzipped, "wb") as wf:
                shutil.copyfileobj(rf, wf)
                os.remove(gz_fpath)

    def tp_data_inventory(self, required_files, existing_files):
        """
        Catalog total precipitation data.
        Args:
            required_files (list[str]): Required total precipitation file names (e.g.
                "xmrg0114202413z.grb")
            existing_files (list[str]): Total precipitation data already in tp/raw
                folder.

        Returns (list[dict]):
         {'
            day': <int: 1 through 7 - Florida rain threshold days>,
            values: <list(dict)>: [
                {'tpxmrg_name': <str: name of grb file>,
                'path': <str: path for compressed gz file>,
                'exists': <bool: True when file is in tp/raw folder, otherwise False>},
                ...] (length of the list should be 24),
            'check': <bool: True for required data for "day" is in tp/raw folder,
                otherwise False.>,
        """

        chunk_lst = divide_chunks(required_files[::-1], 24)
        inventory = []

        for idx, vals in enumerate(chunk_lst):
            dt_dict = {"day": idx + 1, "values": [], "check": None}
            for val in vals:
                data = {
                    "tpxmrg_name": val,
                    "path": os.path.join(self.tp_raw_dir, val + ".gz"),
                    "exists": False,
                }
                if val in existing_files:
                    data["exists"] = True
                dt_dict["values"].append(data)
            inventory.append(dt_dict)
        return inventory

    def download_tp_data(self, data_inventory, ftp_url, ftp_cwd):
        """
        Download total precipitation data that is not in tp/raw directory. Successful
        file download, updates data_inventory['values']['exists'] to True.
        Args:
            data_inventory (list[dict]): Data catalog created in
                :func:`.tp_data_inventory`.
            ftp_url (str): NOAA total precipitation FTP URL root
            ftp_cwd (str): NOAA total precipitation FTP subdirectory

        Returns (list[dict]): Updated data_inventory.

        """
        logger.info("[Download GRIBs from FTP]")

        try:
            if data_inventory:
                ftp = FTP(ftp_url)
                ftp.login()
                ftp.encoding = "utf-8"
                ftp.cwd(ftp_cwd)
                for item in data_inventory:
                    if item["day"] < 6:
                        for ele in item["values"]:
                            if not ele["exists"]:
                                try:
                                    with open(ele["path"], "wb") as f:
                                        ftp.retrbinary(
                                            "RETR " + ele["tpxmrg_name"] + ".gz",
                                            f.write,
                                        )
                                    self.ungz(ele["path"])
                                    grb_fpath = ele["path"].split(".gz")[0]
                                    file_size = os.path.getsize(grb_fpath)
                                    if file_size > 0:
                                        ele["exists"] = True
                                        logger.info(f"{ele['tpxmrg_name']} downloaded.")
                                    else:
                                        os.remove(ele["path"])
                                        logger.info(
                                            f"{ele['tpxmrg_name']} file size 0 -> "
                                            "file deleted."
                                        )

                                except error_perm:
                                    logger.error(
                                        f"Download failed -> {item['day']}: "
                                        f"{ele['tpxmrg_name']}"
                                    )
                                    os.unlink(ele["path"])
                ftp.quit()
            else:
                logger.info("Skip download")
            logger.info(utils.done_str)

            return data_inventory

        except Exception as e:
            msg = "TP GRB file download failed."
            utils.error_process(msg, e)

    @staticmethod
    def check_tp_data(data_inventory):
        """
        Verify that the precipitation data for a given day exist in the tp/raw
        directory and record them in the JSON file.

        Args:
            data_inventory list(dict): Data inventory from :func:`.download_tp_data`.

        Returns (list[dict]): The inventory with "check" set for every day.
        """
        for item in data_inventory:
            for ele in item["values"]:
                if ele["exists"]:
                    item["check"] = True
                else:
                    item["check"] = False
                    break
        with open(ct.TP_DATA_CATALOG_PATH, "w") as f:
            json.dump(data_inventory, f)

        return data_inventory

    def delete_tp_data(self, data_inventory):
        """
        Deletes unnecessary total precipitation data from tp/raw directory.

        Args:
            data_inventory (list[dict]): Data inventory data after
                :func:`.check_tp_data`
        """
        existing_files = self.list_existing_tp_data()
        required_files = []
        for item in data_inventory:
            for ele in item["values"]:
                required_files.append(ele["tpxmrg_name"])
        delete_files = list(set(existing_files).symmetric_difference(required_files))

        for f in delete_files:
            path = os.path.join(self.tp_raw_dir, f)
            try:
                os.remove(path)
            except FileNotFoundError:
                pass

    def days_to_process_tp_data(self, data_inventory):
        """
        Hours of total precipitation data to process.

        Args:
            data_inventory (list[dict]): Data inventory data after
                :func:`.check_tp_data`

        Returns (int | None): All hours when every day is complete, one day less when
            only the last day is incomplete, and 0 when an earlier day is incomplete.
        """
        xth_day = None
        for item in data_inventory:
            for num in range(1, self.max_threshold_days + 1):
                if item["day"] == num and not item["check"]:
                    xth_day = num
                    break
            else:
                continue
            break

        if xth_day is None:
            return self.max_threshold_days * 24
        elif xth_day == self.max_threshold_days:
            return (self.max_threshold_days - 1) * 24
        elif xth_day in [1, 2, 3, 4, 5]:
            return 0

    def main(self):
        try:
            xmrg_files = self.list_required_tp_data()
            existing_xmrg_files = self.list_existing_tp_data()
            inventory = self.tp_data_inventory(xmrg_files, existing_xmrg_files)

            af_inventory = self.download_tp_data(
                inventory, ct.TG_FTP_URL, ct.TG_FTP_CWD
            )
            checked_inventory = self.check_tp_data(af_inventory)

            self.delete_tp_data(checked_inventory)

            hours = self.days_to_process_tp_data(checked_inventory)

            if hours > 0:
                subprocess.call(self.tp_proc_sh, shell=True)
            else:
                missing = missing_tp_file_names(checked_inventory)
                if missing:
                    raise MissingTPGRBsError(
                        "XMRG file not found on NOAA FTP: " + ", ".join(missing)
                    )
                raise MissingTPGRBsError("Required XMRG files are incomplete.")

        except Exception as e:
            msg = "XMRG processing failed."
            utils.error_process(msg, e)


def missing_tp_file_names(data_inventory, last_day=5):
    """
    Names of required XMRG files that are not in tp/raw, for days 1 through last_day.
    Day 6 is omitted: an incomplete oldest day still allows a 5-day accumulation.
    """
    names = []
    for item in data_inventory:
        if item["day"] > last_day:
            continue
        for ele in item["values"]:
            if not ele["exists"]:
                names.append(ele["tpxmrg_name"])
    return names


if __name__ == "__main__":
    tpxmrg = TPXMRG("FL", 6)
    tpxmrg.main()
