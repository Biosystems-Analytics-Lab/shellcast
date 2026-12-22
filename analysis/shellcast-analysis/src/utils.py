"""Shared helpers: files, GDAL, HTTP download, database, and developer email."""

import logging
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from email.message import EmailMessage
from typing import List
from urllib.parse import quote_plus

import constants as ct
import geopandas as gpd
import numpy as np
import pandas as pd
from osgeo import gdal
from sqlalchemy import create_engine, text

gdal.UseExceptions()

done_str = f"{'*' * 10} Done {'*' * 10}\n"
not_saved_today_msg = (
    f"Raw GRB files date is not today. {'!' * 5} DATA NOT SAVED IN DATABASE {'!' * 5}"
)
logger = logging.getLogger(__name__)
# Set by run_state_analysis so a failure can be written for check_saved.py.
_run_state = None


def error_log(err):
    """
    Log an exception with the file, line, and message of where it was raised.
    Args:
        err (Exception): Exception object
    """
    trace = []
    tb = err.__traceback__
    while tb is not None:
        path = os.path.normpath(tb.tb_frame.f_code.co_filename)
        path_last_two_level = "/".join(path.split(os.sep)[-2:])
        trace.append(
            {
                "filename": path_last_two_level,
                "name": tb.tb_frame.f_code.co_name,
                "line": tb.tb_lineno,
            }
        )
        tb = tb.tb_next
    last_trace = trace[-1]
    msg = (
        f"{type(err).__name__}\t{last_trace['filename']}: "
        f"{last_trace['line']}\n\t{str(err)}"
    )
    logger.error(msg)


def error_process(message: str, error):
    """
    Log an error and stop the run.
    Args:
        message: Error message for log
        error: Exception object
    """
    logger.error(message)
    error_log(error)
    detail = str(error).strip()
    record_run_problem(f"{message} {detail}".strip() if detail else message)
    sys.exit(1)


def problem_path(state):
    """Path of the file that stores why a state's analysis did not save today."""
    return os.path.join(ct.ROOT_DIR, "logs", f"{state.lower()}_problem.txt")


def set_run_state(state):
    """Remember which state is running, and clear yesterday's failure note."""
    global _run_state
    _run_state = state.upper() if state else None
    if _run_state:
        try:
            os.remove(problem_path(_run_state))
        except FileNotFoundError:
            pass


def record_run_problem(message, state=None):
    """
    Write why this state's analysis did not save, for the check_saved.py email.
    Args:
        message (str): Reason to include in the developer alert
        state (str | None): State abbreviation; default is the state now running
    """
    state = (state or _run_state or "").upper()
    if not state or not message:
        return
    path = problem_path(state)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"{today}\n{message.strip()}\n")


def read_run_problem(state, today=None):
    """
    Reason recorded for this state today, or None.
    Args:
        state (str): State abbreviation
        today (str | None): Date stamp YYYY-MM-DD; default is today
    """
    today = today or datetime.now().strftime("%Y-%m-%d")
    try:
        with open(problem_path(state), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    if not lines or lines[0] != today:
        return None
    text = "\n".join(lines[1:]).strip()
    return text or None


def get_connection_string(config_db, db_name):
    """Build the MySQL (PyMySQL) connection URL from a config section."""
    return "mysql+pymysql://{}:{}@{}:{}/{}".format(
        quote_plus(config_db["DB_USER"]),
        quote_plus(config_db["DB_PASS"]),
        config_db["HOST"],
        config_db["PORT"],
        db_name,
    )


def create_directory(directory: str, delete=False) -> str:
    """
    Create a directory, or empty it when it exists and delete is True.
    Returns (str): The directory path.
    """
    exists = os.path.exists(directory)
    if exists and delete:
        delete_files(directory)
    elif not exists:
        os.makedirs(directory)
    return directory


def delete_files(directory: str) -> None:
    """Delete everything (files and sub-directories) inside a directory."""
    for fname in os.listdir(directory):
        fpath = os.path.join(directory, fname)
        try:
            shutil.rmtree(fpath)
        except OSError:
            os.remove(fpath)


def execute_stored_procedure(connection_string, procedure_name, *args):
    """
    Execute a stored procedure using SQLAlchemy

    Args:
        connection_string: Database connection URL
        procedure_name: Name of the stored procedure
        *args: Variable arguments to pass to the stored procedure

    Returns:
        Result of the stored procedure
    """
    try:
        engine = create_engine(connection_string)
        with engine.connect() as conn:
            if args:
                params = ",".join(["%s" for _ in args])
                query = text(f"CALL {procedure_name}({params})")
                result = conn.execute(query, args)
            else:
                query = text(f"CALL {procedure_name}()")
                result = conn.execute(query)

            # Fetch all results if any
            if result:
                column_names = result.keys()
                fetched_data = [
                    dict(zip(column_names, row)) for row in result.fetchall()
                ]
                return fetched_data
        engine.dispose()
        return

    except Exception as e:
        error_log(e)
        raise


def regex_find(regex: str, string: str):
    """
    Perform regex pattern search "findall".
    Args:
        regex (str): Regex pattern
        string (str): Text

    Returns (List[str]): List of matched strings when there are matches, otherwise
    returns None.
    """
    match = re.compile(regex).findall(string)
    if len(match) > 0:
        return match


def list_grbs_not_today(file_dir: str) -> List[str]:
    """
    Finds dated GRB and other than GRB files.
    Args:
        file_dir (str): File directory
    """
    files = []
    for f in os.listdir(file_dir):
        if f.endswith(ct.GRB_EXTENSIONS):
            match = regex_find(ct.TODAY, f)
            if match is None:  # GRB not today's data
                files.append(f)
        else:  # File not GRB
            files.append(f)
    return files


def delete_outdated_grbs(file_dir: str) -> None:
    """
    Deletes outdated GRB and other than GRB files.
    Args:
        file_dir (str): Directory for raw GRB files.
    """
    logger.info("[Delete GRB files other than today's data]")
    files = list_grbs_not_today(file_dir)
    if len(files) > 0:
        for f in files:
            fpath = os.path.join(file_dir, f)
            if os.path.isdir(fpath):
                shutil.rmtree(fpath)
                logger.info(f"{f} directory deleted.")
            elif os.path.isfile(fpath):
                os.remove(fpath)
                logger.info(f"{f} deleted.")
    else:
        logger.info("No data to delete.")
    logger.info(done_str)


def list_files(f_dir, ext):
    """
    List the files in a directory whose names end with an extension.
    Args:
        f_dir (str): Directory
        ext (str | tuple[str]): Extension(s), e.g. ".tif" or ct.GRB_EXTENSIONS
    Returns (List[str]): File paths.
    """
    return [os.path.join(f_dir, f) for f in os.listdir(f_dir) if f.endswith(ext)]


def send_email(message, state=None):
    """
    Email the developers (Gmail API). Does nothing in a dry run.
    Args:
        message (str): Email text
        state (str): State abbreviation, for the subject
    """
    if ct.dry_run():
        logger.warning(f"DRY RUN: developer email NOT sent: {message}")
        return
    try:
        # Same Gmail API sender and developer list ([Developer] EMAIL_RECEIVER) as
        # the FL developer email. Imported here because notifications imports utils.
        from management import NotificationConfig
        from notifications import GmailServices, send_gmail_message

        notif = NotificationConfig(state)
        service = GmailServices(notif).get_authenticated_gmail_service()
        for receiver in notif.dev_email_receivers.split(","):
            em = EmailMessage()
            em["From"] = notif.sender
            em["To"] = receiver.strip()
            em["Subject"] = f"{state or ''} ShellCast analysis alert".strip()
            em.set_content(message)
            send_gmail_message(service, em)
        logger.info("Developer email sent.")
    except Exception as e:
        error_log(e)
        exit(1)


def calculate_duration(start, stop):
    """Log the start time, end time, and duration of a run."""
    elapsed = stop - start
    logger.info(f"Start:\t{start}")
    logger.info(f"End:\t\t{stop}")
    logger.info(f"Duration: {elapsed}")


def run_gdal_to_tiff(in_fpath, out_fpath, band, tsrs=None):
    """
    Convert raster bands to a GeoTIFF, optionally reprojected.
    Args:
        in_fpath (str): Input raster path
        out_fpath (str): GeoTIFF path
        band (List[int]): Source bands
        tsrs (str): Target spatial reference system (e.g. "EPSG:4326"), or None
    """
    try:
        in_fname = os.path.basename(in_fpath).split(".")[0]

        if tsrs:
            warp_options = gdal.WarpOptions(format="GTiff", srcBands=band, dstSRS=tsrs)
        else:
            warp_options = gdal.WarpOptions(format="GTiff", srcBands=band)

        with gdal.Open(in_fpath) as input_obj:
            gdal.Warp(out_fpath, input_obj, options=warp_options)
            logger.info(f"{in_fname} --- converted")
    except Exception as e:
        error_log(e)


def run_gdal_resample(in_fpath, out_fpath, xres, yres, nodata):
    """Resample a raster to the given cell size with bilinear interpolation."""
    try:
        in_fname = os.path.basename(in_fpath)
        out_fname = os.path.basename(out_fpath)
        warp_options = gdal.WarpOptions(
            xRes=xres, yRes=yres, resampleAlg="bilinear", dstNodata=nodata
        )
        with gdal.Open(in_fpath) as input_obj:
            gdal.Warp(out_fpath, input_obj, options=warp_options)
            logger.info(f"{in_fname} to {out_fname} ---> completed")
    except Exception as e:
        error_log(e)


def http_get_text(url, timeout=60):
    """
    Fetch a text/HTML page.
    Returns (str): Page text. Raises urllib.error.HTTPError (e.g. 404) and URLError.
    """
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def http_download(url, dest_path, retries=3, timeout=120):
    """
    Download a GRIB file over HTTP(S) with retries. The file is written to a temporary
    ".part" file, checked for the GRIB magic bytes, and then moved into place, so a
    partial or error-page download never ends up as a ".grib2" file.
    Args:
        url (str): File URL
        dest_path (str): Local file path
        retries (int): Attempts before giving up
        timeout (int): Seconds per request
    """
    tmp_path = f"{dest_path}.part"
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            with (
                urllib.request.urlopen(url, timeout=timeout) as resp,
                open(tmp_path, "wb") as out,
            ):
                shutil.copyfileobj(resp, out)
            with open(tmp_path, "rb") as chk:
                if chk.read(4) != b"GRIB":
                    raise ValueError(f"Not a GRIB file: {url}")
            os.replace(tmp_path, dest_path)
            return
        except Exception as e:  # network errors, HTTP errors, bad content
            last_err = e
            logger.warning(f"Download attempt {attempt}/{retries} failed: {url} ({e})")
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            if attempt < retries:
                time.sleep(2 * attempt)
    raise last_err


def crop_grib_to_geotiff(in_fpath, out_fpath, lon_we, lat_sn):
    """
    Crop a PQPF GRIB2 file to a longitude/latitude box and save it as GeoTIFF (band 1).

    PPP files use JPEG2000 packing (GRIB2 template 5.40), which the wgrib2 builds used
    here cannot decode, so cropping is done with GDAL instead of "wgrib2 -small_grib".
    The result keeps the source Lambert grid (exact pixel window, no resampling).

    Args:
        in_fpath (str): GRIB2 file path
        out_fpath (str): GeoTIFF file path
        lon_we (str): Longitude range "west:east" (e.g. "-79:-75")
        lat_sn (str): Latitude range "south:north" (e.g. "33:37")
    """
    west, east = (float(v) for v in lon_we.split(":"))
    south, north = (float(v) for v in lat_sn.split(":"))
    ds = gdal.Open(in_fpath)
    try:
        cropped = gdal.Translate(
            out_fpath,
            ds,
            format="GTiff",
            bandList=[1],
            projWin=[west, north, east, south],
            projWinSRS="EPSG:4326",
        )
        cropped.FlushCache()
        cropped = None  # close the dataset so the file is complete on disk
    finally:
        ds = None


def parse_pqpf_filename(fname):
    """
    Read the NOAA forecast hour and exceedance band from a local PQPF file name, e.g.
    "ndfd_co_pp24ige1p00_2026112410f030.grib2" or the cropped
    "sbs_ndfd_co_pp24ige1p00_2026112410f030.tif".
    The hour is the real one on the NOAA file.
    Returns (tuple[str, float] | None): (forecast hour such as "f030", band in inches)
    or None.
    """
    match = re.search(r"ige(\d+p\d+)_\d{10}(f\d{3})", fname)
    if not match:
        return None
    return match.group(2), float(match.group(1).replace("p", "."))


def pqpf_day_tags(fnames):
    """
    Map the real forecast hours in a set of local PQPF file names to ShellCast days
    (1-3). Files keep their NOAA forecast hour, so the day comes from the window end:
    cycle hour + forecast hour (see ct.ppp_day_ends). Hours that are not a ShellCast
    day are left out. In test mode the windows are not the real days: the earliest hour
    is day 1, the next day 2, the next day 3.
    Args:
        fnames (Iterable[str]): PQPF file names (raw GRIB2 or cropped subsets)
    Returns (dict[str, int]): Forecast hour -> day, e.g. {"f026": 1, "f062": 3}.
    """
    cycle_hours = {}
    for f in fnames:
        match = re.search(r"ige\d+p\d+_\d{8}(\d{2})(f\d{3})", os.path.basename(f))
        if match:
            cycle_hours[match.group(2)] = int(match.group(1))
    if ct.ppp_test_mode():
        return dict(zip(sorted(cycle_hours), (1, 2, 3)))
    days = {}
    for hour_tag, cycle_hour in cycle_hours.items():
        end = cycle_hour + int(hour_tag[1:])
        day = next((d for d in (1, 2, 3) if end in ct.ppp_day_ends(d)), None)
        if day:
            days[hour_tag] = day
    return days


def get_thresholds(lease_shp, thresholds_col_name):
    """
    Get unique rain threshold (inches) values.

    Args
        lease_shp (str): The lease shp name
        thresholds_col_name (str): Threshold column name
    Returns (List[float]): A list of unique rainfall thresholds
    """
    logger.info("[Get unique rainfall thresholds]")
    try:
        gdf = gpd.read_file(lease_shp)
        thresholds = sorted(float(t) for t in gdf[thresholds_col_name].unique())
        if not thresholds:
            raise ValueError(f"No rainfall thresholds in {lease_shp}")
        logger.info(f"Thresholds: {', '.join(str(t) for t in thresholds)}")
        logger.info(done_str)
        return thresholds
    except Exception as e:
        msg = "Failed to get rainfall thresholds."
        error_process(msg, e)


def point_coords(geometry):
    """
    List the (x, y) coordinates of point geometries, for sampling a raster.
    Args:
        geometry (Iterable[shapely.geometry.Point]): e.g. a GeoDataFrame's geometry
    """
    return [(pt.x, pt.y) for pt in geometry]


def probability_category(values):
    """
    Categorize mean probabilities (0-1) with ct.CATEGORY_LABELS:
        >= 0.9   Very High  5
        >= 0.75  High       4
        >= 0.5   Moderate   3
        >= 0.25  Low        2
        < 0.25   Very Low   1
    Args:
        values (pd.Series): Probabilities
    Returns (np.ndarray): Category for each value.
    """
    conditions = [
        values >= 0.9,
        values >= 0.75,
        values >= 0.5,
        values >= 0.25,
        values < 0.25,
    ]
    return np.select(conditions, ct.CATEGORY_LABELS)


def db_connection_test(connect_str, state=None):
    """Open and close a database connection; email the developers if it fails."""
    logger.info("[DB connection test]")
    try:
        engine = create_engine(connect_str)
        conn = engine.connect()
        conn.close()
        engine.dispose()
        logger.info(f"{'*' * 10} Connected {'*' * 10}\n")
    except Exception as e:
        msg = "DB connection failed."
        send_email(f"{state} analysis ran but cannot save: {msg} {e}", state)
        error_process(msg, e)


def save_to_db(connect_str, csv_path, state=None) -> None:
    """
    Saves the data to DB. The developers are emailed when nothing is saved: no CSV, an
    empty CSV, the save failed, or the rows in the database afterwards do not match the
    CSV.
    Args:
        connect_str (str): DB connection string
        csv_path (str): CMU probabilities CSV file path
        state (str): State abbreviation, for the email
    """
    logger.info("[Save to DB]")
    if ct.dry_run():
        logger.warning("DRY RUN: results are NOT saved to the database.")
        return
    problem = None
    try:
        engine = create_engine(connect_str)
        if not os.path.exists(csv_path):
            problem = f"CSV file not found: {csv_path}"
        else:
            df = pd.read_csv(csv_path, index_col=False)
            if len(df.index) == 0:
                problem = f"CSV file has no rows: {csv_path}"
            else:
                with engine.begin() as conn:
                    conn.execute(text("CALL DeleteCmuProbsToday()"))
                    df.to_sql(
                        "cmu_probabilities", con=conn, if_exists="append", index=False
                    )
                    saved = conn.execute(
                        text(
                            "SELECT COUNT(*) FROM cmu_probabilities "
                            "WHERE DATE(created) = CURDATE()"
                        )
                    ).scalar()
                if saved == len(df.index):
                    logger.info(f"{saved} rows added to DB.")
                else:
                    problem = (
                        f"{saved} rows in the database for today, but the CSV has "
                        f"{len(df.index)}"
                    )
        logger.info(done_str)
    except Exception as e:
        msg = "Save to DB failed."
        send_email(f"{state} analysis ran but the data was NOT saved: {msg} {e}", state)
        error_process(msg, e)
    if problem:
        logger.error(f"Data not saved correctly: {problem}")
        record_run_problem(problem, state)
        send_email(f"{state} analysis ran but the data was NOT saved: {problem}", state)


def convert_date_string(date_str):
    """
    Convert a date range string (e.g., "11/1-2/28") to datetime objects with correct
    years based on date today.

    Args:
        date_str: String in format "MM/DD-MM/DD"

    Returns:
        dict: Dictionary with 'start' and 'end' datetime objects
    """
    today = datetime.today()
    date_lst = date_str.split("-")
    dates = {"start": None, "end": None}

    if len(date_lst) == 2:
        start_str, end_str = date_lst
        start_month, start_day = map(int, start_str.split("/"))
        end_month, end_day = map(int, end_str.split("/"))

        # Determine years based on a month sequence
        if end_month < start_month:  # Date range crosses year boundary
            if today.month >= start_month:
                years = (today.year, today.year + 1)
            elif today.month <= end_month:
                years = (today.year - 1, today.year)
            else:
                years = (today.year, today.year + 1)
        else:
            years = (today.year, today.year)

        # Create datetime objects
        dates["start"] = datetime(years[0], start_month, start_day)
        dates["end"] = datetime(years[1], end_month, end_day)

    return dates


def is_season(date_today, start, end):
    """True when date_today is within start and end (dates or datetimes), inclusive."""
    # Convert datetime objects to date objects for comparison
    if hasattr(date_today, "date"):
        date_today = date_today.date()
    if hasattr(start, "date"):
        start = start.date()
    if hasattr(end, "date"):
        end = end.date()

    return start <= date_today <= end
