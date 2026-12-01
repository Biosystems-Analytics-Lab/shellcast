# 3. State guides (NC, SC, FL)

> **Doc 3 of 9** · [← 2. Configuration](02-CONFIGURATION.md) · [Index](README.md) · [Next: 4. Data prep →](04-DATA_PREP_README.md)

Each state has its own Cloud SQL database, shapefile inputs, and Python module under `src/{state}_pqpf/`. All three share `pqpf_procs.py` and `utils.py`.

## GIS analysis — quick overview

ShellCast answers: **“If this much rain falls, what is the chance of a temporary closure at each lease or growing unit?”**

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

**Spatial inputs (prepared offline):** lease points/polygons and (where used) CMU boundaries — see [04-DATA_PREP_README.md](04-DATA_PREP_README.md). Analysis does **not** read raw agency downloads directly.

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
| **PQPF thresholds (inches)** | Distinct lease `rain_in` values | `[SC] THRESHOLD` (zonal) | Duration-based via rainfall rules |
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
3. Single threshold from `[SC] THRESHOLD`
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

Hourly GRIB1 → cumulative GeoTIFFs (`tp_24h.tif` … `tp_120h.tif`) via cnvgrib, CDO (`mergetime` / `timcumsum`), GDAL, and wgrib2. Tool-by-tool detail: [09-ANALYSIS.md](09-ANALYSIS.md) §4.2. Tools are in the Docker image ([01-GETTING_STARTED.md](01-GETTING_STARTED.md)).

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
| **Process A** | For each lease, read **`tp_{(days−1)×24}h.tif`** (day 1 → no XMRG; use 0). Compute **`rain_in − observed_accum`** → maps to a **PQPF inch threshold** via `fl_qppf_threshold_generator`. | Tells you **which PQPF layer** (0.2", 0.5", 1", … 16") matches the FDACS rule after observed rain. |
| **Process B** | Sample that PQPF GeoTIFF at the lease point. If `rain_in − accum` is already negative, probability = **1** (closure essentially certain). | Turns the correct forecast band into a numeric closure probability. |
| **CMU + season** | Mean lease probs by CMU; drop or neutralize CMUs **outside harvest season** (`get_season_now`). | Map and DB match FDACS seasonal harvest areas. |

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

**Example (simplified):** A lease has a 2-day rule: `rain_in = 3.0 in`, `days = 3`. XMRG `tp_48h` might show **2.1 in already observed**. Process A computes `3.0 − 2.1 = 0.9 in` still “allowed” → maps to a **PQPF layer** near 1 inch. Process B reads that layer’s **probability** at the lease (e.g. 0.65 → Moderate).

### PQPF side (same morning, after XMRG)

`FLPQPF` uses the same PPP download and cropping code as NC/SC, but Florida asks for **day 1 only**:

| State | ShellCast days downloaded | GeoTIFFs |
|-------|---------------------------|----------|
| NC / SC | Day 1, 2, 3 (today, +1 day, +2 days) | All three → 3-day emails |
| **FL** | **Day 1 only** (`download_pqpf(days=(1,))`) | **Today’s** forecast |

**What is day 1?** The 24-hour window ending **12Z (7 AM EST)** on the date of the PPP cycle plus one day. The PPP cycle is picked from the time of the run, and the PPP file name carries the window end as its forecast hour (`f036` for a 00Z cycle, and so on). Many inch bands are available per window, and Process B picks **one** raster based on Process A. Full walkthrough: [09-ANALYSIS.md §3.1](09-ANALYSIS.md#31-pqpf-data).

### Rain threshold → PPP band

PPP publishes only these exceedance bands (inches): 0.01, 0.10, 0.25, 0.50, 1, 2, 3, 4, 6, 8, 12. A lease rain threshold is matched to a band like this (`ppp_band()` in `constants.py`):

| Rain threshold | Band read |
|----------------|-----------|
| Equal to a PPP band (0.5, 1, 2, 3, 4, 6, 8, 12) | The same band |
| 0.2 | 0.25 |
| 1.5 | 1 |
| 2.5 | 2 |
| 5 | 4 |
| 16 | 12 |
| Anything else (for example 2.1) | **No band: no GeoTIFF is made and the lease gets no forecast.** Add the value to `PPP_THRESHOLD_BAND_MAP` |

All mappings but 0.2 use the next lower band, so the probability is the same or higher (conservative). 0.2 → 0.25 is higher than the threshold, so the probability can be lower.

**NC:** thresholds are the distinct `rain_in` values in the lease shapefile. **SC:** the single `[SC] THRESHOLD`. **FL:** `rain_in − observed rain` is rounded **up** to 0.2, 0.5, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8 or 16 (`fl_qppf_threshold_generator`) and then mapped as above; a negative remainder means probability 1.

So: **XMRG = backward-looking totals; PQPF = forward-looking probabilities.** They meet in Process A → Process B.

**Season filter:** CMUs outside their open season get a placeholder value (no active harvest risk).

**Further reading:** [09-ANALYSIS.md](09-ANALYSIS.md) §3.2, §4 · spatial inputs — [04-DATA_PREP_README.md](04-DATA_PREP_README.md) · Docker setup — [01-GETTING_STARTED.md](01-GETTING_STARTED.md)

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

## Code entry points

```text
docker/run-analysis-job.sh
  → nc_main.py  → DirectoryConfig("NC") → NCPQPF → EmailNotification
  → sc_main.py  → DirectoryConfig("SC") → SCPQPF → EmailNotification
  → fl_main.py  → TPXMRG → FLPQPF → EmailNotification
  → check_saved.py
```

## Related

- [09-ANALYSIS.md](09-ANALYSIS.md) — PQPF and XMRG data specifications
- Input shapefiles — [04-DATA_PREP_README.md](04-DATA_PREP_README.md); full inventory locally: [INPUT_DATA_INTERNAL.md](INPUT_DATA_INTERNAL.md) (gitignored)
- [06-NOTIFICATIONS_ANALYSIS.md](06-NOTIFICATIONS_ANALYSIS.md)
