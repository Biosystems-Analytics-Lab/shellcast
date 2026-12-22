"""Florida PQPF analysis: lease rain thresholds minus observed rain, then PQPF."""

import csv
import logging
import math
import os
import sys
from datetime import datetime
from pathlib import Path

import constants as ct
import geopandas as gpd
import pandas as pd
import rasterio
import utils
from state_pqpf_base import StatePQPFBase

logger = logging.getLogger(__name__)

# FL field names
TP_ACCUM = "tp_accum"  # observed accumulation (hours / mapped band)
TP_CALC = "dth_minus_tpa"  # rain threshold minus accumulation
PQPF_TH = "pqpf_threshold"
PQPF_PROC = "pqpf_proc_val"
PQPF_CAT = "prob_1d_perc"

# (upper bound inclusive, PQPF threshold inches); above 8" -> 16
_FL_PQPF_BOUNDS = (
    (0.2, 0.2),
    (0.5, 0.5),
    (1.0, 1),
    (1.5, 1.5),
    (2.0, 2.0),
    (2.5, 2.5),
    (3.0, 3),
    (4.0, 4),
    (5.0, 5),
    (6.0, 6),
    (8.0, 8),
)


def fl_qppf_threshold_generator(tp_accum):
    """Round the rainfall still needed to close a lease up to a PQPF threshold."""
    if tp_accum == 0:
        return 0
    for upper, value in _FL_PQPF_BOUNDS:
        if tp_accum <= upper:
            return value
    return 16


def pqpf_threshold_stringify(num):
    """File name token of a threshold, e.g. 2.0 -> "2p0"."""
    if float(num):
        return str(num).replace(".", "p")


class FLPQPF(StatePQPFBase):
    def __init__(self, config_dirs):
        super().__init__(config_dirs, "FL")
        self.fl_config = self.config[self.state]
        self.intermediate_dir = config_dirs.intermediate_dir

        # Total precipitation accumulation directories
        self.tp_data_dir = os.path.join(ct.TP_DATA_DIR, self.state.lower())
        self.tp_raw_dir = os.path.join(ct.TP_DATA_DIR, "raw")
        self.tp_intermediate_dir = utils.create_directory(
            os.path.join(self.tp_data_dir, "intermediate"),
            delete=True,
        )
        self.convert_to_grib2_dir = utils.create_directory(
            os.path.join(self.tp_intermediate_dir, "cnvgrib2"), delete=True
        )
        self.tp_procs_dir = utils.create_directory(
            os.path.join(self.tp_intermediate_dir, "procs"), delete=True
        )
        self.tp_outputs_dir = utils.create_directory(
            os.path.join(self.tp_data_dir, "outputs")
        )
        logger.info(
            "TP dirs: data=%s raw=%s intermediate=%s outputs=%s",
            self.tp_data_dir,
            self.tp_raw_dir,
            self.tp_intermediate_dir,
            self.tp_outputs_dir,
        )

    def tp_accum_ras_values_to_pts(self):
        """
        Steps:
        1. Get TP accumulation value from tp_{hours}h.tif.
        2. Calculate SHA rainfall thresholds minus Step 1.
        3. Get a PQPF threshold based on Step 2.

        Returns (gpd.GeoDataFrame): Leases with the TP_ACCUM, TP_CALC, and PQPF_TH
            columns.
        """
        logger.info("[Process A]")
        gdf = gpd.read_file(self.lease_shp)
        gdf["days"] = gdf["days"].astype("int")  # Convert to int
        gdf["rain_in"] = gdf["rain_in"].astype("float")  # Convert to float
        uni_days = sorted(gdf["days"].unique())  # List[int]
        # [path to tp_24h.tif, path to tp_48h.tif, ...]
        tp_tiffs = utils.list_files(self.tp_outputs_dir, "tif")

        result_gdf = gpd.GeoDataFrame()
        for day in uni_days:
            gdf_q = gdf.query(f"days == {day}").copy()
            coords = utils.point_coords(gdf_q.geometry)

            if day == 1:  # Day 1 means we need only pqpf forecasting value
                gdf_q[TP_ACCUM] = 0
            if 1 < day < 8:
                # Subtract one for pqpf forecasting value to obtain later
                hours = (day - 1) * 24
                logger.info(f"{day} - {hours}")
                for tp_tiff in tp_tiffs:
                    if tp_tiff.endswith(f"_{hours}h.tif"):
                        tp_tiff_fname = os.path.basename(tp_tiff)
                        src = rasterio.open(tp_tiff)
                        gdf_q[TP_ACCUM] = [x[0] for x in src.sample(coords)]
                        logger.info(f"{tp_tiff_fname} --- raster values to points")

            result_gdf = pd.concat([result_gdf, gdf_q])
        result_gdf[TP_CALC] = (
            result_gdf[self.fl_config["LEASE_SHP_COL_RAIN_IN"]].astype("float")
            - result_gdf[TP_ACCUM]
        )
        logger.info("[rain_in - raster value at point] --- calculated")
        # Thresholds with no PPP band (0.2", 1.5", 2.5", 5", 16") map to an available
        # band
        result_gdf[PQPF_TH] = result_gdf[TP_CALC].apply(
            lambda x: ct.ppp_band(fl_qppf_threshold_generator(x))
        )
        logger.info("PQPF threshold --- assigned")
        logger.info(utils.done_str)
        return result_gdf

    def pqpf_ras_values_to_pts(self, df):
        """
        Steps:
        1. Set PQPF value to 1 where Process A's TP_CALC is negative.
        2. Get the rest of PQPF values of Process A's PQPF_TH
        Args:
            df (DataFrame): DataFrame from Process A

        Returns (gpd.GeoDataFrame | None): Leases with the PQPF_PROC column.
        """
        logger.info("[Process B]")
        thresholds = sorted(list(df[PQPF_TH].drop_duplicates()))
        pqpf_tiffs = utils.list_files(self.tiffs_dir, "tif")
        df_to_concat = []

        # Step 1
        df.loc[df[TP_CALC] < 0, PQPF_PROC] = 1
        dfq = df.query(f"{TP_CALC} < 0").copy()
        if len(dfq.index) > 0:
            df_to_concat.append(dfq)
        logger.info(f"{len(dfq.index)} has negative value --- set to 1")

        # Step 2
        for threshold in thresholds:
            if not math.isnan(threshold):
                str_num = pqpf_threshold_stringify(threshold)
                for pqpf_tiff in pqpf_tiffs:
                    # "_" keeps 2.0 ("_2p0.tif") from also matching 12.0 ("_12p0.tif")
                    if pqpf_tiff.endswith(f"_{str_num}.tif"):
                        src = rasterio.open(pqpf_tiff)
                        gdf_q = df.query(f"{PQPF_TH} == {threshold}").copy()
                        coords = utils.point_coords(gdf_q.geometry)
                        gdf_q[PQPF_PROC] = [x[0] for x in src.sample(coords)]
                        if len(gdf_q.index) > 0:
                            df_to_concat.append(gdf_q)
                            logger.info(
                                f"{len(gdf_q.index)} rows from "
                                f"{os.path.basename(pqpf_tiff)}({threshold})"
                            )
        if len(df_to_concat) > 0:
            result_gdf = gpd.GeoDataFrame(pd.concat(df_to_concat, ignore_index=True))
            logger.info(utils.done_str)
            return result_gdf

    @staticmethod
    def pqpf_probability_into_category(df, out_csv_path):
        """
        Categorize each lease's PQPF value (see utils.probability_category) and save
        the leases to CSV.
        """
        logger.info("[Categorize PQPF value group by lease]")
        del df["geometry"]
        df[PQPF_CAT] = utils.probability_category(df[PQPF_PROC])
        df.to_csv(out_csv_path, index=False)
        logger.info(f"{os.path.basename(out_csv_path)} --- created")
        logger.info(utils.done_str)

    def cmu_mean(self, df, csv_out_fpath):
        """Mean PQPF value of each CMU's leases, categorized, with the CMU's season."""
        logger.info("[Categorize PQPF value group by CMU]")
        df = df.rename(columns={self.fl_config["LEASE_SHP_COL_CMU_NAME"]: "cmu_id"})
        s_arr = df.groupby(["cmu_id"])[PQPF_PROC].mean()
        new_df = pd.DataFrame(s_arr).reset_index()
        new_df[PQPF_CAT] = utils.probability_category(new_df[PQPF_PROC])
        new_df = new_df.drop([PQPF_PROC], axis=1)
        season_df = df[["cmu_id", "season"]].drop_duplicates()
        joined_df = new_df.join(season_df.set_index("cmu_id"), on="cmu_id")
        joined_df.to_csv(csv_out_fpath, index=False)

    def check_tp_outputs(self):
        """Stop the run when the total precipitation GeoTIFFs are missing."""
        logger.info(f"Checking TP outputs in: {self.tp_outputs_dir}")
        if os.path.exists(self.tp_outputs_dir):
            logger.info(f"Contents of directory: {os.listdir(self.tp_outputs_dir)}")
        tiffs = list(map(str, Path(self.tp_outputs_dir).glob("*.tif")))
        logger.info(f"Found TIFF files: {len(tiffs)}")
        if len(tiffs) == 0:
            logger.error("No TP outputs found")
            utils.record_run_problem("No TP outputs found")
            sys.exit(1)

    def get_season_now(self, in_csv_fpath, out_csv_fpath):
        """
        Create CSV file that contains cmu_id and prob_1d_perc columns based on the
        season.
        Args:
            in_csv_fpath (str): Input CSV file path (all)
            out_csv_fpath (str): Output CSV file path (only in season)-this is the
                final output file, and this data will be saved to the database.

        """
        columns = ["cmu_id", "prob_1d_perc"]
        with open(in_csv_fpath, "r") as rf:
            reader = csv.reader(rf)
            next(reader)
            with open(out_csv_fpath, "w", newline="") as wf:
                writer = csv.writer(wf)
                writer.writerow(columns)
                for row in reader:
                    flag = False
                    # e.g 1/1-12/31 or multiple like 4/1-6/30, 9/1-11/30
                    dt_str_lst = row[2].strip("[]").split(", ")
                    if dt_str_lst and len(dt_str_lst) > 0:
                        for dt_str in dt_str_lst:
                            dates = utils.convert_date_string(dt_str)
                            if utils.is_season(
                                self.date_today, dates["start"], dates["end"]
                            ):
                                flag = True
                                break
                    # cmu_id, prob_1d_perc, if not in season, assign 100
                    writer.writerow([row[0], row[1]] if flag else [row[0], 100])

    def main(self):
        """Run the FL analysis: rain accumulation, PQPF, CMU probabilities, DB save."""
        start = datetime.now()
        self.check_tp_outputs()
        utils.db_connection_test(self.connect_str, self.state)
        self.procs.get_input_files()
        utils.delete_outdated_grbs(self.grb_raw_dir)
        # Florida uses day 1 only
        self.procs.download_pqpf(days=(1,))
        to_db_bool = self.procs.check_grb_files()

        if to_db_bool:
            date_str = self.date_today.strftime("%Y-%m-%d")
            csv_lease_fpath = os.path.join(
                self.outputs_dir, f"pqpf_lease_probs_season{date_str}.csv"
            )
            csv_cmu_tmp_fpath = os.path.join(
                self.outputs_dir, f"pqpf_cmu_probs_tmp_{date_str}.csv"
            )
            csv_cmu_fpath = os.path.join(
                self.outputs_dir, f"pqpf_cmu_probs_{date_str}.csv"
            )

            # Process data
            self.procs.small_grb()
            self.procs.grb_to_tiff()
            accum_df = self.tp_accum_ras_values_to_pts()
            pqpf_df = self.pqpf_ras_values_to_pts(accum_df)
            self.pqpf_probability_into_category(pqpf_df, csv_lease_fpath)
            self.cmu_mean(pqpf_df, csv_cmu_tmp_fpath)
            self.get_season_now(csv_cmu_tmp_fpath, csv_cmu_fpath)
            if self.save:
                utils.save_to_db(self.connect_str, csv_cmu_fpath, self.state)

        stop = datetime.now()
        utils.calculate_duration(start, stop)
