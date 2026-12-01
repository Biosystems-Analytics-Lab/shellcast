# 9. Analysis background and data reference

> **Doc 9 of 9** · [← 8. Troubleshooting](08-TROUBLESHOOTING.md) · [Index](README.md)

Background, PQPF/XMRG specifications, and Florida GIS notes. Day-to-day setup and ops live in guides **01–08** ([reading order](README.md#reading-order)).

## Contents

1. [Background](#1-background)
2. [Acronyms](#2-acronyms)
3. [PQPF and XMRG data](#3-pqpf-and-xmrg-data)
4. [Geospatial processing](#4-geospatial-processing)
5. [Updating NC leases](#5-updating-nc-leases)

## 1. Background

Daily analysis: (1) pull NOAA PQPF, (2) geospatial overlay at lease/CMU thresholds, (3) classify probabilities 1–5, (4) write Cloud SQL. Architecture: [root README](../../README.md#3-architecture-overview). States: NC, SC, FL. Schedule: [05-DAILY_OPERATIONS.md](05-DAILY_OPERATIONS.md). Database: [DATABASE.md](../DATABASE.md).

## 2. Acronyms

- NCSU — North Carolina State University
- NCDMF / NCDEQ — NC Division of Marine Fisheries / Dept. of Environmental Quality
- SCDES — SC Dept. of Environmental Services (formerly SCDHEC)
- FDACS — Florida Dept. of Agriculture and Consumer Services
- NOAA / PQPF — National Oceanic and Atmospheric Administration / Probabilistic Quantitative Precipitation Forecast
- GCP — Google Cloud Platform
- CDO — Climate Data Operators
- SHA — Shellfish Harvest Area
- CONUS — Contiguous United States

## 3. PQPF and XMRG data

### 3.1 PQPF (all states)

**Source:** NOAA WPC Probabilistic Precipitation Portal (PPP), CONUS HTTPS:  
`https://ftp-wpc.ncep.noaa.gov/prob_precip_portal/co`  
About: https://www.wpc.ncep.noaa.gov/pqpf/about_pqpf_products.shtml

| Attribute | Value |
|-----------|--------|
| Cycles | Hourly; only the last few stay online |
| Interval | 24-hour windows |
| Format | GRIB2 (JPEG2000-packed) |
| Projection | Lambert Conformal Conic 2SP (~2.5 km) |
| Type | Exceedance probability grids |

**File pattern:**  
`ppp_co_24hr_{YYYYMMDDHH}/ndfd_co_pp24ige{band}_{YYYYMMDDHH}f{HHH}.grib2`  
Example: `ndfd_co_pp24ige1p00_2026113006f030.grib2` — 2026-11-30 06Z cycle, f030, ≥1.00".

**Cycle vs forecast hour**

| Term | Meaning |
|------|---------|
| **Cycle** (`YYYYMMDDHH`, UTC) | NOAA forecast run start |
| **Forecast hour** (`f`) | Hours after cycle when the 24 h window **ends** |

At ~6:40 AM Eastern the code tries the current UTC hour and the previous three (`PPP_CYCLE_COUNT`), newest first. ShellCast **day N** is the 24 h window ending **12Z** on cycle date + N. Forecast hour = window end (hours after 00Z of cycle date) − cycle hour. Cycles ≤10Z stop at hour 72, so day 3 may use the 12 h daytime window (`PPP_DAY3_SHORT_END`). Florida uses **day 1 only**.

Logs: `logs/ppp_used.txt`, `logs/ppp_f_hours.txt`. Overrides: `PPP_CYCLE`, `PPP_TEST_MODE`, `SHELLCAST_DRY_RUN` — [02-CONFIGURATION.md](02-CONFIGURATION.md). Band map: [03-STATE_GUIDES.md](03-STATE_GUIDES.md#rain-threshold--ppp-band).

**Typical thresholds (inches, as of 2024):** NC 1.0–4.0 (lease `rain_in`); SC 4.0; FL duration-based (see state guide).

### 3.2 XMRG observed rain (FL only)

| Attribute | Value |
|-----------|--------|
| Source | NOAA hourly quality-controlled estimates |
| Format | GRIB1 → GRIB2 in pipeline |
| Projection | Polar stereographic (~4.7 km) |
| Files | `xmrg{MMDDYYYYHH}z.grb` |

### 3.3 Spatial inputs

Prepared shapefiles under `data/pqpf/{nc,sc,fl}/inputs/` — [04-DATA_PREP_README.md](04-DATA_PREP_README.md). Sources: NCDEQ, SCDES, FDACS.

## 4. Geospatial processing

Install/run: Docker — [01-GETTING_STARTED.md](01-GETTING_STARTED.md), [05-DAILY_OPERATIONS.md](05-DAILY_OPERATIONS.md). Per-state flows: [03-STATE_GUIDES.md](03-STATE_GUIDES.md).

### 4.1 PQPF crop (all states)

`pqpf_procs.py` crops downloaded GRIB2 with GDAL (`projWin` from `LON_WE` / `LAT_SN`) to GeoTIFF. JPEG2000 PPP files cannot use wgrib2 for decode.

### 4.2 Florida XMRG → cumulative rain

| Step | Tool | Role |
|------|------|------|
| 1 | `tp_xmrg.py` | Download ~6 days of hourly XMRG → `data/tp/raw/` |
| 2 | `cnvgrib` | GRIB1 → GRIB2 |
| 3 | CDO `mergetime` | Stack hours |
| 4 | GDAL `gdalwarp` | Polar stereo → WGS84 |
| 5 | wgrib2 `-small_grib` | Crop to FL bounds |
| 6 | CDO `timcumsum` / `seltimestep` | Running totals → 24…120 h |
| 7 | GDAL | `tp_24h.tif` … `tp_120h.tif` |
| 8 | `fl_pqpf.py` | Sample vs FDACS thresholds; merge with PQPF |

`timcumsum` turns hourly rain into multi-hour totals (hour N grid = sum of hours 1…N).

## 5. Updating NC leases

Until an NCDMF API exists, update leases manually (roughly quarterly):

1. Save NCDMF lease shapefile as `lease_bounds_raw.shp` under the ncdmf lease_bounds_raw outputs folder (see data-prep docs).
2. Run `ncdmf_tidy_lease_data_script.R` to refresh centroids/bounds.
3. The next analysis day, lease DB update scripts pick up new leases if configured.

Questions: [GitHub issues](https://github.com/Biosystems-Analytics-Lab/shellcast/issues).
