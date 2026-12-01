"""South Carolina PQPF analysis: lease probabilities from the PPP rasters."""

import functools as ft
import logging
import os
from datetime import datetime

import constants as ct
import geopandas as gpd
import pandas as pd
import utils
from rasterstats import zonal_stats
from state_pqpf_base import StatePQPFBase

logger = logging.getLogger(__name__)


class SCPQPF(StatePQPFBase):
    def __init__(self, config_dirs):
        super().__init__(config_dirs, "SC")
        self.data_root = config_dirs.data_root

    def tiff_resample(self) -> None:
        """
        --- [ SC ] ---
        Resample TIFF file (approximately 25 meters).
        """
        logger.info("[Resample TIFF files]")
        try:
            resample_dir = os.path.join(self.data_root, "intermediate/resample")
            utils.create_directory(resample_dir, delete=True)
            tiffs = utils.list_files(self.tiffs_dir, ".tif")
            for tiff in tiffs:
                out_fpath = os.path.join(resample_dir, f"rs_{os.path.basename(tiff)}")
                xres = ct.GRB_RES_X / 100
                yres = ct.GRB_RES_Y / 100
                utils.run_gdal_resample(tiff, out_fpath, xres, yres, "-999")
            logger.info(utils.done_str)
        except Exception as e:
            msg = "Resampling failed."
            utils.error_process(msg, e)

    def zonal_statis_to_df(self, shp, tiff):
        """
        --- [ SC ] ---
        Mean raster value inside each lease polygon.
        Args:
            shp (str): Polygon shapefile path
            tiff (str): TIFF raster file path

        Returns (gpd.GeoDataFrame): Lease ID and "mean" columns.
        """
        logger.info("[Zonal Stats]")
        try:
            stats = zonal_stats(shp, tiff, geojson_out=True, all_touched=True)
            df = gpd.GeoDataFrame.from_features(stats)
            df = df[[self.config[self.state]["LEASE_SHP_COL_LEASE_ID"], "mean"]]
            return df
        except Exception as e:
            msg = "Zonal Statistics to DataFrame failed."
            utils.error_process(msg, e)

    def zonal_stats_to_csv(self):
        """
        --- [ SC ] ---
        Save calculated zonal statistics to CSV file. The mean values of zonal
        statistics are categorized (see utils.probability_category).
        Returns (str): Output CSV file path
        """
        logger.info("[Zonal Statistics to CSV]")
        try:
            resample_dir = os.path.join(self.data_root, "intermediate/resample")
            tiffs = utils.list_files(resample_dir, ".tif")
            columns = {"24": "prob_1d_perc", "48": "prob_2d_perc", "72": "prob_3d_perc"}
            out_csv_path = os.path.join(
                self.outputs_dir, f"pqpf_cmu_probs_{self.outfile_date}.csv"
            )
            lease_id_field = self.config[self.state]["LEASE_SHP_COL_LEASE_ID"]
            rename_field = self.config[self.state]["LEASE_SHP_COL_CMU_NAME"]
            dfs = []

            for tiff in tiffs:
                fname = os.path.basename(tiff).split(".")[0]
                match = utils.regex_find(ct.REG_PATTERN_TIFF_HOURS, fname)
                if match:
                    hour = match[0]  # e.g. ['24']
                    probs = columns[hour]
                    logger.info(f"{'-' * 10} {hour}-hours {'-' * 10}")
                    df = self.zonal_statis_to_df(self.lease_shp, tiff)
                    df["mean"] = utils.probability_category(df["mean"])
                    df = df.rename(columns={"mean": probs})
                    dfs.append(df)

            if len(dfs) > 0:
                df_merge = ft.reduce(
                    lambda left, right: pd.merge(left, right, on=lease_id_field), dfs
                )
                df_merge = df_merge.rename(columns={lease_id_field: rename_field})
                df_merge = df_merge.sort_values(rename_field, ascending=True)
                df_merge.to_csv(out_csv_path, index=False)
                logger.info(utils.done_str)
                return out_csv_path
        except Exception as e:
            msg = "Zonal Statistics to CSV failed."
            utils.error_process(msg, e)

    def main(self) -> None:
        """
        Runs SC PQPF data extraction and save the results in a database.
        """
        start = datetime.now()
        utils.db_connection_test(self.connect_str, self.state)
        # Get thresholds
        thresholds = [float(self.config[self.state]["THRESHOLD"])]

        # Get data
        utils.delete_outdated_grbs(self.grb_raw_dir)
        self.procs.download_pqpf(bands=thresholds)
        to_db_bool = self.procs.check_grb_files()

        if to_db_bool:
            # Process data
            self.procs.small_grb()
            self.procs.grb_to_tiff(thresholds)
            self.tiff_resample()
            csv_path = self.zonal_stats_to_csv()
            if self.save:
                utils.save_to_db(self.connect_str, csv_path, self.state)
        else:
            logger.info(utils.not_saved_today_msg)
        stop = datetime.now()
        utils.calculate_duration(start, stop)
