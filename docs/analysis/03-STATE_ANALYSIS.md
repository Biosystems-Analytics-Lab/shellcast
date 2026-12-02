# 3. State analysis (NC, SC, FL)

> **Doc 3 of 8** · [← 2. Configuration](02-CONFIGURATION.md) · [Index](README.md) · [Next: 4. Data prep →](04-DATA_PREP_README.md)

How daily forecast analysis works for each state: GIS flows, rain thresholds, and PQPF/XMRG data reference. Each state has its own Cloud SQL database, shapefile inputs, and Python module under `src/{state}_pqpf/`. All three share `pqpf_procs.py` and `utils.py`.

## Contents

1. [Overview](#overview)
2. [North Carolina](#north-carolina--overview-and-diagram)
3. [South Carolina](#south-carolina--overview-and-diagram)
4. [Florida](#florida--overview-and-diagrams)
5. [Rain threshold → PPP band](#rain-threshold--ppp-band)
6. [Probability categories](#probability-categories)
7. [PQPF and XMRG data reference](#pqpf-and-xmrg-data-reference)
8. [Updating NC leases](#updating-nc-leases)
9. [Acronyms](#acronyms)
10. [Code entry points](#code-entry-points)
11. [Projection tradeoff (accuracy note)](#projection-tradeoff-accuracy-note)

---

## Overview

ShellCast answers: **“If this much rain falls, what is the chance of a temporary closure at each lease or growing unit?”**

Daily analysis: (1) pull NOAA PQPF, (2) geospatial overlay at lease/CMU thresholds, (3) classify probabilities 1–5, (4) write Cloud SQL. Architecture: [root README](../../README.md#3-architecture-overview). Schedule: [05-DAILY_OPERATIONS.md](05-DAILY_OPERATIONS.md). Database: [DATABASE.md](../DATABASE.md).

NOAA **PQPF** (Probabilistic Quantitative Precipitation Forecast) is a **grid** over the whole country: each cell is a probability. Growers care about **named places** (leases and CMUs) in the shapefiles. The GIS steps take the value from the grid cell that covers each place (or the average inside a polygon), so the database, web map, and emails show a risk number **for that lease or CMU**, not for a random map cell.

### Shared PQPF pipeline (all states)

| Step | Why |
|------|-----|
| Download GRIB | Get today’s official PQPF from the NOAA WPC Probabilistic Precipitation Portal (PPP) over HTTPS |
| Crop (GDAL) | Keep only the state bounding box — faster and smaller |
| GRIB → GeoTIFF | Write each rain-threshold layer as a GeoTIFF so Python (`rasterio` / `rasterstats`) can read the probability at each lease or CMU. The GRIB is the NOAA download; the GeoTIFF is the working map layer for sampling |
| Overlay shapefiles | Look up that probability at each lease and/or CMU geometry |
| Categories 1–5 | Same labels everywhere (Very Low → Very High) for map, DB, and alerts |

```mermaid
flowchart LR
  subgraph inputs ["Inputs"]
    SHP["Shapefiles\n(data/pqpf/{state}/inputs/)"]
    GRB["NOAA PQPF GRIB\n(data/pqpf/raw/)"]
  end

  subgraph gis ["GIS processing (pqpf_procs + state module)"]
    CROP["Crop to state"]
    TIFF["GRIB → GeoTIFF\n(per rain threshold)"]
    OVER["Sample or zonal stats\non leases / CMUs"]
    CAT["Map to categories 1–5"]
  end

  subgraph outputs ["Outputs"]
    CSV["CSV\n(data/pqpf/{state}/outputs/)"]
    DB[("Cloud SQL\nper state")]
    WEB["Web map +\nforecast emails"]
  end

  SHP --> OVER
  GRB --> CROP --> TIFF --> OVER --> CAT --> CSV --> DB --> WEB
```

**Spatial inputs (prepared offline):** lease points/polygons and (where used) CMU boundaries — see [04-DATA_PREP_README.md](04-DATA_PREP_README.md). Analysis does **not** read raw agency downloads directly. Sources: NCDEQ, SCDES, FDACS.

### Comparison

| | North Carolina | South Carolina | Florida |
|--|----------------|----------------|---------|
| **Main** | `nc_main.py` | `sc_main.py` | `fl_main.py` |
| **Module** | `nc_pqpf/nc_pqpf.py` | `sc_pqpf/sc_pqpf.py` | `fl_pqpf/fl_pqpf.py` |
| **Database** | Per-state Cloud SQL DB (`[NC] DB_NAME`, …) | Same | Same |
| **Forecast days in email** | Today + 2 days | Today + 2 days | Today only |
| **CMU + lease** | Yes (points) | Lease polygons only | Yes (season-aware CMU) |
| **Extra weather data** | PQPF only | PQPF only | PQPF + XMRG accumulation (`tp_xmrg.py`) |
| **Spatial inputs** | Local `data/pqpf/nc/inputs/` | Local `data/pqpf/sc/inputs/` | Local `data/pqpf/fl/inputs/` |
| **PQPF thresholds (inches)** | Lease `rain_in`: 1, 1.5, 2, 2.5, 3, 4 | Single threshold: 4 | Remainder rounded to 0.2…16 (see below) |
| **Web app** | shellcast-web-nc | shellcast-web-sc | shellcast-web-fl |

---

## North Carolina — overview and diagram

**GIS in one line:** sample PQPF at lease/CMU **points** → CMU means → merge → DB.

**Why:** NC has both **lease points** and **CMU polygons**. Sample PQPF at each lease for 24h / 48h / 72h and multiple rain thresholds; average by CMU for areas without leases.

**Flow (`NCPQPF.main`):**

1. Download today's PQPF GRIBs from the NOAA WPC PPP portal
2. Crop/subset/process GRIB → GeoTIFF
3. Sample probabilities at lease points; mean within CMU
4. Map to categories 1–5 (Very Low → Very High)
5. Write CSV → MySQL if `SAVE_TO_DB`
6. User email notification — 3-day lease text in body

**Key config (`[NC]`):** `CMU_SHP`, `LEASE_SHP`, column names, `LON_WE`, `LAT_SN`.

```mermaid
flowchart TD
  IN1["Lease + CMU shapefiles"] --> PTS["Sample raster at\nlease & CMU points"]
  PQPF["PQPF GeoTIFFs\nthresholds × 3 days"] --> PTS
  PTS --> MEAN["Mean by CMU"]
  MEAN --> MERGE["Merge lease + CMU rows"]
  MERGE --> OUT["CSV → Cloud SQL\nprob_1d / 2d / 3d_perc"]
```

---

## South Carolina — overview and diagram

**GIS in one line:** **zonal mean** of PQPF inside each **lease polygon** → DB.

**Why:** SC uses **lease polygons only** (SHA areas ≈ leases). **Zonal statistics** average each raster inside each polygon — no separate CMU layer.

**Flow (`SCPQPF.main`):**

1. PQPF download and TIFF pipeline (shared)
2. **Zonal statistics** on lease polygons (`rasterstats`)
3. Single threshold from `[SC] THRESHOLD` (4 inches)
4. Save to DB; email with 3-day probabilities

**Key config (`[SC]`):** `LEASE_SHP`, `THRESHOLD`, `LON_WE`, `LAT_SN`.

**Note:** SHA boundaries are treated as lease areas (no separate CMU layer like NC).

```mermaid
flowchart TD
  IN1["Lease polygon shapefile"] --> ZS["Zonal stats\n(mean inside polygon)"]
  PQPF["PQPF GeoTIFFs\n1 threshold × 3 days"] --> RES["Resample rasters"] --> ZS
  ZS --> OUT["CSV → Cloud SQL\nprob_1d / 2d / 3d_perc"]
```

---

## Florida — overview and diagrams

**GIS in one line:** Hourly **XMRG** → multi-day accumulation rasters → subtract from FDACS **`rain_in`** rules → sample matching **PQPF** → CMU mean + **season** → DB (today only in email).

**Why Florida is different:** FDACS closure rules use **how much rain has already fallen** over a **multi-day window**, not a single fixed inch threshold like NC/SC. ShellCast must (1) build **observed** multi-day totals from NOAA **XMRG**, (2) compare each lease’s rule to that total, (3) read the matching **PQPF** probability for **today’s** forecast, then (4) apply **harvest season** dates on CMUs.

**Two-part daily run (`fl_main.py`):**

1. **`TPXMRG`** — download ~6 days of hourly XMRG; `xmrg_proc.sh` (cnvgrib, CDO, GDAL, wgrib2) → `tp_24h.tif` … `tp_120h.tif`
2. **`FLPQPF.main`** — PQPF download/crop/GeoTIFF; Process A/B on leases; CMU + season CSVs → DB

**Key config (`[FL]`):** `LEASE_SHP`, lease `days` / `rain_in` columns, `LON_WE` / `LAT_SN`, season fields.

### The 7-day window (observed + today)

| Concept | Detail |
|---------|--------|
| **Maximum lookback** | Up to **6 days of observed hourly rain** + **today’s PQPF forecast** → **7 calendar “ShellCast days”** of rules on leases |
| **ShellCast “day” anchor** | **7:00 AM Eastern** (`TPXMRG(..., hour_from=7)` in `fl_main.py`) — not midnight. A “day” is the 24 hours ending at that morning anchor (see note in `tp_xmrg.py`). |
| **Hourly source** | **XMRG** — NOAA quality-controlled **1-hour** total precipitation (GRIB1, ~4.7 km, polar stereographic). Files: `xmrg{MMDDYYYYHH}z.grb` |
| **Download** | `tp_xmrg.py` → FTP `tgftp.nws.noaa.gov` … `data/rfc/serfc/misc/` → `data/tp/raw/` (~**144 hourly files** = 6 × 24 h when complete) |
| **Lease attributes** | Each point has **`days`** (1–7) and **`rain_in`** (FDACS rainfall threshold for that duration). Day **1** uses PQPF only (`tp_accum = 0`). Days **2–6** map to `tp_24h` … `tp_120h` (24 h steps). |

### XMRG processing (`xmrg_proc.sh`)

Hourly GRIB1 → cumulative GeoTIFFs (`tp_24h.tif` … `tp_120h.tif`). Tools are in the Docker image ([01-GETTING_STARTED.md](01-GETTING_STARTED.md)):

| Step | Tool | Role |
|------|------|------|
| 1 | `tp_xmrg.py` | Download ~6 days of hourly XMRG → `data/tp/raw/` |
| 2 | `cnvgrib` | GRIB1 → GRIB2 (wgrib2 cannot read GRIB1) |
| 3 | CDO `mergetime` | Stack hours |
| 4 | GDAL `gdalwarp` | Polar stereo → WGS84 |
| 5 | wgrib2 `-small_grib` | Crop to FL bounds (keeps timestamps; GDAL GRIB crop loses them) |
| 6 | CDO `timcumsum` / `seltimestep` | Running totals → 24…120 h |
| 7 | GDAL | `tp_24h.tif` … `tp_120h.tif` |
| 8 | `fl_pqpf.py` | Sample vs FDACS thresholds; merge with PQPF |

`timcumsum` turns hourly rain into multi-hour totals (hour N grid = sum of hours 1…N). **wgrib2** is used for the crop because GDAL cropping to GRIB drops the timestamp, which breaks the CDO hourly stack.

### From XMRG GeoTIFFs to closure risk (Python)

```mermaid
flowchart TD
  subgraph xmrg ["Step 1 — XMRG (tp_xmrg.py + xmrg_proc.sh)"]
    DL["Download hourly XMRG"] --> PROC["→ tp_24h … tp_120h.tif"]
  end

  subgraph pqpf ["Step 2 — PQPF (shared pqpf_procs)"]
    PDL["Download PQPF GRIB2"] --> PCROP["GDAL crop FL"]
    PCROP --> PTIF["GRIB → GeoTIFF\n(day 1 = 24 h ending 12Z)"]
  end

  subgraph flgis ["Step 3 — fl_pqpf.py"]
    A["Process A:\ntp_accum at lease\nrain_in − tp_accum\n→ pick PQPF band"]
    B["Process B:\nsample PQPF raster\n→ closure probability"]
    CAT["Categories 1–5"]
    SEA["CMU mean +\nseason filter"]
  end

  PROC --> A
  IN1["Lease shapefile\n(days, rain_in, season)"] --> A
  PTIF --> B
  A --> B --> CAT --> SEA --> OUT["CSV → Cloud SQL\n+ email today only"]
```

| Step | What | Why |
|------|------|-----|
| **Process A** | For each lease, read **`tp_{(days−1)×24}h.tif`** (day 1 → no XMRG; use 0). Compute **`rain_in − observed_accum`** → round **up** to a discrete PQPF threshold (0.2, 0.5, 1, … 16), then map to a PPP band. | Tells you **which PQPF layer** matches the FDACS rule after observed rain. |
| **Process B** | Sample that PQPF GeoTIFF at the lease point. If `rain_in − accum` is already negative, probability = **1** (closure essentially certain). | Turns the correct forecast band into a numeric closure probability. |
| **CMU + season** | Mean lease probs by CMU; drop or neutralize CMUs **outside harvest season** (`get_season_now`). | Map and DB match FDACS seasonal harvest areas. |

**Rounding in Process A (always up, never down):** After `rain_in − observed`, pick the **first** discrete step whose upper bound is **≥ the remainder**. Bounds are inclusive on the right. It does **not** round to nearest or round down.

| If remainder is … | Discrete threshold | Examples |
|-------------------|--------------------|----------|
| **&lt; 0** (already met) | *(no PQPF — probability = 1)* | −0.1 |
| **0** | 0 (day-1 / no need) | 0 |
| **&gt; 0 and ≤ 0.2** | **0.2** | 0.1 → 0.2; **0.2 → 0.2** |
| **&gt; 0.2 and ≤ 0.5** | **0.5** | **0.3 → 0.5**; 0.4 → 0.5; 0.5 → 0.5 |
| **&gt; 0.5 and ≤ 1** | **1** | 0.9 → 1; 1 → 1 |
| **&gt; 1 and ≤ 1.5** | **1.5** | 1.1 → 1.5; 1.5 → 1.5 |
| **&gt; 1.5 and ≤ 2** | **2** | 1.6 → 2; 2 → 2 |
| **&gt; 2 and ≤ 2.5** | **2.5** | 2.1 → 2.5; 2.5 → 2.5 |
| **&gt; 2.5 and ≤ 3** | **3** | 2.6 → 3; 3 → 3 |
| **&gt; 3 and ≤ 4** | **4** | 3.1 → 4; 4 → 4 |
| **&gt; 4 and ≤ 5** | **5** | 4.1 → 5; 5 → 5 |
| **&gt; 5 and ≤ 6** | **6** | 5.1 → 6; 6 → 6 |
| **&gt; 6 and ≤ 8** | **8** | 6.1 → 8; 8 → 8 |
| **&gt; 8** | **16** | 8.1 → 16 |

So **0.1 and 0.2 both become 0.2**; **0.3 becomes 0.5** (not 0.2). Ceiling is **conservative for risk**: the band asked for is at least as large as the rain still needed. Then that discrete threshold is mapped to a PPP band ([below](#rain-threshold--ppp-band)).

### XMRG vs PQPF — two different data sources

Florida uses **two weather products on the same run day**. They answer different questions:

| | **XMRG** (Step 1) | **PQPF** (Step 2) |
|--|-------------------|-------------------|
| **Question** | How much rain **already fell**? | What is the **forecast chance** more rain will push us over the limit? |
| **Type** | **Observed** hourly rain (past) | **Probabilistic forecast** (today / near future) |
| **Time** | ~6 days of **past** hours (aligned to 7 AM Eastern) | **Today’s** forecast period only (FL emails one day) |
| **Format** | Hourly GRIB1 → `tp_24h.tif` … `tp_120h.tif` | Daily PQPF GRIB2 → probability rasters per inch band |
| **Role in code** | **Process A** — `rain_in − observed` → pick PQPF inch band | **Process B** — read closure **probability** from that band |

**Why both?** FDACS rules look like: “If **this much** rain falls over **N days**, closure risk applies.” XMRG supplies the **N-day observed total** so far. PQPF supplies the **chance today’s forecast adds enough** to hit the rule’s inch threshold.

**Example (simplified):**

1. Lease FDACS rule: `rain_in = 3.0 in`, `days = 3` → use XMRG `tp_48h` for rain already fallen (2 prior days), then today’s PQPF for the rest.
2. **Process A — subtract:** XMRG at the lease shows **2.1 in** observed. Remaining need = `3.0 − 2.1 = 0.9 in`.
3. **Process A — round up:** 0.9 falls in “> 0.5 and ≤ 1” → discrete threshold **1**. Same table for small remainders: **0.1 → 0.2**, **0.2 → 0.2**, **0.3 → 0.5**.
4. **Process A — PPP band:** 1.0 maps to today’s PPP **1"** GeoTIFF (0.5 would map to the **0.50"** band).
5. **Process B — today’s PQPF:** Sample that 1" raster at the lease → e.g. **0.65** (65% chance of ≥1" in today’s forecast window).
6. **Category:** apply the 1–5 cutoffs (`≥0.5` → **3 Moderate**). That category is what the map, DB, and email show.

### PQPF side (same morning, after XMRG)

`FLPQPF` uses the same PPP download and cropping code as NC/SC, but Florida asks for **day 1 only**:

| State | ShellCast days downloaded | GeoTIFFs |
|-------|---------------------------|----------|
| NC / SC | Day 1, 2, 3 (today, +1 day, +2 days) | All three → 3-day emails |
| **FL** | **Day 1 only** (`download_pqpf(days=(1,))`) | **Today’s** forecast |

**What is day 1?** The 24-hour window ending **12Z (7 AM EST)** on the date of the PPP cycle plus one day. Cycle and forecast-hour details: [PQPF data reference](#pqpf-all-states) below. Many inch bands are available per window, and Process B picks **one** raster based on Process A.

**Season filter:** CMUs outside their open season get a placeholder value (no active harvest risk).

So: **XMRG = backward-looking totals; PQPF = forward-looking probabilities.** They meet in Process A → Process B.

---

## Rain threshold → PPP band

PPP publishes only these exceedance bands (inches):

0.01, 0.10, 0.25, 0.50, 1, 2, 3, 4, 6, 8, 12

A lease rain threshold is matched to a band as follows:

| Rain threshold | Band read |
|----------------|-----------|
| Equal to a PPP band (0.5, 1, 2, 3, 4, 6, 8, 12) | The same band |
| 0.2 | 0.25 |
| 1.5 | 1 |
| 2.5 | 2 |
| 5 | 4 |
| 16 | 12 |

All mappings but 0.2 use the next lower band, so the probability is the same or higher (conservative). 0.2 → 0.25 is higher than the threshold, so the probability can be lower.

Per state, the rain thresholds fed into that mapping are:

| State | How thresholds are chosen | Values (inches) |
|-------|---------------------------|-----------------|
| **NC** | Distinct `rain_in` values in the lease shapefile | 1, 1.5, 2, 2.5, 3, 4 (plus 0 on some leases) |
| **SC** | Single configured threshold (`[SC] THRESHOLD`) | 4 |
| **FL** | `rain_in − observed rain`, rounded **up** to one of these discrete steps, then mapped as above | 0.2, 0.5, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 16 |

For FL, a negative remainder (observed rain already at or above the FDACS `rain_in` rule) means probability 1.

---

## Probability categories

All states map numeric model output to categories **1–5** for display and email:

| Value | Label |
|-------|--------|
| 1 | Very Low |
| 2 | Low |
| 3 | Moderate |
| 4 | High |
| 5 | Very High |

User `prob_pref` in the database is a minimum category (1–5). Analysis includes a user when today's (and for NC/SC, tomorrow's or day+2) forecast **meets or exceeds** that preference.

---

## PQPF and XMRG data reference

### PQPF (all states)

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

Logs: `logs/ppp_used.txt`, `logs/ppp_f_hours.txt`. Overrides: `PPP_CYCLE`, `PPP_TEST_MODE`, `SHELLCAST_DRY_RUN` — [02-CONFIGURATION.md](02-CONFIGURATION.md). Band map: [Rain threshold → PPP band](#rain-threshold--ppp-band).

**PQPF crop (all states):** `pqpf_procs.py` crops downloaded GRIB2 with GDAL (`projWin` from `LON_WE` / `LAT_SN`) to GeoTIFF. JPEG2000 PPP files cannot use wgrib2 for decode.

### XMRG observed rain (FL only)

| Attribute | Value |
|-----------|--------|
| Source | NOAA hourly quality-controlled estimates |
| Format | GRIB1 → GRIB2 in pipeline |
| Projection | Polar stereographic (~4.7 km) |
| Files | `xmrg{MMDDYYYYHH}z.grb` |

Processing steps: [XMRG processing](#xmrg-processing-xmrg_procsh) above.

### Spatial inputs

Prepared shapefiles under `data/pqpf/{nc,sc,fl}/inputs/` — [04-DATA_PREP_README.md](04-DATA_PREP_README.md). Sources: NCDEQ, SCDES, FDACS.

---

## Updating NC leases

Until an NCDMF API exists, update leases manually (roughly quarterly):

1. Save NCDMF lease shapefile as `lease_bounds_raw.shp` under the ncdmf lease_bounds_raw outputs folder (see data-prep docs).
2. Run `ncdmf_tidy_lease_data_script.R` to refresh centroids/bounds.
3. The next analysis day, lease DB update scripts pick up new leases if configured.

---

## Acronyms

- NCSU — North Carolina State University
- NCDMF / NCDEQ — NC Division of Marine Fisheries / Dept. of Environmental Quality
- SCDES — SC Dept. of Environmental Services (formerly SCDHEC)
- FDACS — Florida Dept. of Agriculture and Consumer Services
- NOAA / PQPF — National Oceanic and Atmospheric Administration / Probabilistic Quantitative Precipitation Forecast
- GCP — Google Cloud Platform
- CDO — Climate Data Operators
- SHA — Shellfish Harvest Area
- CONUS — Contiguous United States
- XMRG — NOAA hourly quality-controlled precipitation estimates (used for FL observed rain)

---

## Code entry points

```text
docker/run-analysis-job.sh
  → nc_main.py  → DirectoryConfig("NC") → NCPQPF → EmailNotification
  → sc_main.py  → DirectoryConfig("SC") → SCPQPF → EmailNotification
  → fl_main.py  → TPXMRG → FLPQPF → EmailNotification
  → check_saved.py
```

## Projection tradeoff (accuracy note)

NOAA rain grids and lease files often use different coordinate systems. To read rain at a lease, both must share the **same** coordinates.

You can either:
1. **Reproject the rain grid** into the lease coordinates, or  
2. **Reproject the lease points** into the rain grid’s coordinates.

Option 1 is easier to wire up, but it resamples every cell and can blur values a little. Option 2 leaves NOAA’s grid untouched — usually more accurate.

| Product | NOAA coordinates | What ShellCast does today |
|---------|------------------|---------------------------|
| **PQPF** (all states) | Lambert conformal (~2.5 km cells) | **NC/SC:** keep PQPF as-is; lease/CMU files were converted into those same coordinates because reprojecting PQPF caused problems. **FL:** reproject PQPF to lon/lat (EPSG:4326) to match FL leases. |
| **XMRG** (FL) | Polar stereographic (~4.7 km cells) | Reproject to lon/lat in `xmrg_proc.sh` (FL leases are lon/lat). |

**If improving accuracy later (FL):** leave the PQPF and XMRG grids in NOAA’s coordinates. Convert each FL lease’s lon/lat into those coordinates, then sample. That is what NC/SC already do for PQPF (leases were prepared in Lambert; the rain grid was not stretched).

## Related

- Input shapefiles — [04-DATA_PREP_README.md](04-DATA_PREP_README.md); full inventory locally: [INPUT_DATA_INTERNAL.md](INPUT_DATA_INTERNAL.md) (gitignored)
- [06-NOTIFICATIONS_ANALYSIS.md](06-NOTIFICATIONS_ANALYSIS.md)
- Install/run: [01-GETTING_STARTED.md](01-GETTING_STARTED.md), [05-DAILY_OPERATIONS.md](05-DAILY_OPERATIONS.md)
- Questions: [GitHub issues](https://github.com/Biosystems-Analytics-Lab/shellcast/issues)
