"""North Carolina PQPF analysis: lease and CMU probabilities from the PPP rasters."""

import logging
import os
from datetime import datetime

import constants as ct
import geopandas as gpd
import pandas as pd
import rasterio
import utils
from state_pqpf_base import StatePQPFBase

logger = logging.getLogger(__name__)


class NCPQPF(StatePQPFBase):
    def __init__(self, config_dirs):
        super().__init__(config_dirs, "NC")
        self.inputs_dir = config_dirs.inputs_dir
        self.intermediate_dir = config_dirs.intermediate_dir
        self.cmu_shp = os.path.join(self.inputs_dir, self.config[self.state]["CMU_SHP"])
        self.use_cols = [
            self.config[self.state]["LEASE_SHP_COL_LEASE_ID"],
            self.config[self.state]["LEASE_SHP_COL_CMU_NAME"],
            self.config[self.state]["LEASE_SHP_COL_RAIN_IN"],
            "geometry",
        ]
        self.cmu_use_cols = [
            self.config[self.state]["CMU_SHP_COL_CMU_NAME"],
            self.config[self.state]["CMU_SHP_COL_RAIN_IN"],
            "geometry",
        ]

    def ras_values_to_pts(self, pts_shp, what_lyr):
        """
        --- [ NC ] ---
        Assign PQPF raster values to leases.

        Returns (gpd.GeoDataFrame): DataFrame containing each lease's lease_id,
            cmu_name, rain_in, pqpf_24h, pqpf_48h, pqpf_72h columns with values.
        """
        logger.info("[Get PQPF raster value]")
        logger.info(f"{'-' * 5} {what_lyr.upper()} {'-' * 5}")
        try:
            gdf = gpd.read_file(pts_shp)
            result_gdf = gpd.GeoDataFrame()
            if what_lyr == "cmu":
                gdf = gdf[self.cmu_use_cols]
            elif what_lyr == "lease":
                gdf = gdf[self.use_cols]
            tiffs = utils.list_files(self.tiffs_dir, ".tif")

            for tiff in tiffs:
                tiff_fname = os.path.basename(tiff)

                logger.info(f"Process: {tiff_fname}")
                src = rasterio.open(tiff)
                match = utils.regex_find(ct.REG_PATTERN_TIFF_HOURS, tiff_fname)
                if match:
                    hour = f"{match[0]}h"
                    rainfall_str = tiff_fname.split("_")[-1].split(".")[0]
                    rainfall_in = float(rainfall_str.replace("p", "."))
                    # Leases with a threshold that has no PPP band (1.5", 2.5") use the
                    # mapped band, so this TIFF serves every lease mapped to it.
                    band_in = gdf["rain_in"].map(ct.ppp_band).astype(float)
                    gdf_q = gdf[band_in == rainfall_in].copy()
                    coords = utils.point_coords(gdf_q.geometry)
                    gdf_q[f"pqpf_{hour}"] = [x for x in src.sample(coords)]
                    result_gdf = pd.concat([result_gdf, gdf_q])
                    logger.info(f"pqpf_{hour}: {rainfall_in} in ---> Done")
            logger.info(utils.done_str)
            return result_gdf

        except Exception as e:
            msg = "Raster values to points failed."
            utils.error_process(msg, e)

    def cmu_mean(self, df, group_col, what_lyr):
        """
        --- [ NC ] ---
        Calculate each CMU mean value for pqpf_24h, pqpf_48h, and pqpf_72h, categorize
        it (see utils.probability_category), and save the data in CSV.
        Args:
            df (DataFrame): Each lease has cmu_name, rain_in, and probabilities.
            group_col (str): CMU name field (e.g. 'cmu_name')
            what_lyr (str): 'cmu' or 'lease'
        Returns (str): CMU probability CSV file path
        """
        logger.info("[Calculate CMU mean values]")
        logger.info(f"{'-' * 5} {what_lyr.upper()} {'-' * 5}")
        try:
            rename_cols = {
                "pqpf_24h": "prob_1d_perc",
                "pqpf_48h": "prob_2d_perc",
                "pqpf_72h": "prob_3d_perc",
            }
            # Delete previous outputs
            utils.delete_files(self.outputs_dir)
            out_csv_path = os.path.join(
                self.intermediate_dir, f"pqpf_{what_lyr}_{self.outfile_date}.csv"
            )
            # A day with no PPP data has no column, so it gets no forecast
            metric_cols = [c for c in rename_cols if c in df.columns]
            aggs = df.groupby(group_col)[metric_cols].mean()  # Aggregate by CMU
            aggs.to_csv(os.path.join(self.intermediate_dir, "aggs.csv"))

            for key in metric_cols:
                aggs[key] = utils.probability_category(aggs[key])
                aggs = aggs.rename({key: rename_cols[key]}, axis=1)
            aggs.to_csv(out_csv_path)
            logger.info(utils.done_str)
            return out_csv_path

        except Exception as e:
            msg = "CMU mean process failed."
            utils.error_process(msg, e)

    @staticmethod
    def csv_concat(lease_csv_fpath, cmu_csv_fpath, csv_out_fpath):
        """
        --- [ NC ] ---
        Merge lease points' probabilities and the CMU centroid point probabilities
        where the CMUs don't have lease points.
        Args:
            lease_csv_fpath (str): lease probabilities CSV file path
            cmu_csv_fpath (str): CMU probabilities CSV file path
            csv_out_fpath (str): Resulting CSV file path
        """
        logger.info("[Concatenate CSV files]")
        column = "cmu_name"
        df1 = pd.read_csv(lease_csv_fpath)
        df2 = pd.read_csv(cmu_csv_fpath)
        df3 = df2[~df2.cmu_name.isin(df1.cmu_name)]
        df4 = pd.concat([df1, df3])
        df4 = df4.sort_values(by=[column])
        df4.to_csv(csv_out_fpath, index=False)
        logger.info(utils.done_str)

    def main(self) -> None:
        """
        Runs NC PQPF data extraction and save the results in a database.
        """
        start = datetime.now()
        utils.db_connection_test(self.connect_str, self.state)
        lyrs = {
            "lease": [
                self.lease_shp,
                self.config[self.state]["LEASE_SHP_COL_CMU_NAME"],
            ],
            "cmu": [self.cmu_shp, self.config[self.state]["CMU_SHP_COL_CMU_NAME"]],
        }
        csv_fpaths = []

        # Get data
        utils.delete_outdated_grbs(self.grb_raw_dir)
        self.procs.download_pqpf()
        to_db_bool = self.procs.check_grb_files()

        # Save data to DB
        if to_db_bool:
            csv_out_fpath = os.path.join(
                self.outputs_dir, f"pqpf_cmu_probs_{self.outfile_date}.csv"
            )
            # Process data
            self.procs.small_grb()
            thresholds = utils.get_thresholds(self.lease_shp, "rain_in")
            self.procs.grb_to_tiff(thresholds)
            for key, vals in lyrs.items():
                df = self.ras_values_to_pts(vals[0], key)
                csv_path = self.cmu_mean(df, vals[1], key)
                csv_fpaths.append(csv_path)
            self.csv_concat(csv_fpaths[0], csv_fpaths[1], csv_out_fpath)
            if self.save:
                utils.save_to_db(self.connect_str, csv_out_fpath, self.state)
        else:
            logger.info(utils.not_saved_today_msg)

        stop = datetime.now()
        utils.calculate_duration(start, stop)
