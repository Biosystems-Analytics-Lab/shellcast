# shellcast-analysis
#
# Tools the analysis pipeline calls:
#   GDAL, CDO              Ubuntu 26.04 packages (gdalwarp, cdo)
#   wgrib2 v3.8.0          compiled (no current NOAA image; public images are wgrib2 2.0.x)
#   cnvgrib                compiled from NCEPLIBS-grib_util v1.5.0
#   Python                 Ubuntu 26.04 default (3.14, >= 3.11)
#
# C-extension Python packages (GDAL, rasterio, pygrib, eccodes, numpy, ...)
# come from apt so they share one libgdal and one libeccodes. The rest of
# analysis/requirements.txt is installed with pip, without replacing those.
#
# Build (from analysis/):
#   docker compose build
# Shell:
#   docker compose run --rm analysis
# One state (config and data must be present; see the reply for mounts):
#   docker compose run --rm analysis python nc_main.py

FROM ubuntu:26.04

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg \
    BUILD_JOBS=4

RUN apt-get update && apt-get install -y --no-install-recommends \
        bash \
        ca-certificates \
        cmake \
        g++ \
        gcc \
        gfortran \
        git \
        make \
        pkg-config \
        libjpeg-dev \
        libopenblas-dev \
        libpng-dev \
        zlib1g-dev \
        cdo \
        gdal-bin \
        libgdal-dev \
        libeccodes-dev \
        libeccodes-tools \
        python3 \
        python3-dev \
        python3-eccodes \
        python3-gdal \
        python3-geopandas \
        python3-grib \
        python3-matplotlib \
        python3-numpy \
        python3-pandas \
        python3-pip \
        python3-pymysql \
        python3-pyproj \
        python3-rasterio \
        python3-shapely \
        python3-sqlalchemy \
        python3-venv \
        python3-yaml \
    && rm -rf /var/lib/apt/lists/*

COPY docker/build-climate-tools.sh /tmp/build-climate-tools.sh
RUN chmod +x /tmp/build-climate-tools.sh \
    && /tmp/build-climate-tools.sh \
    && rm -f /tmp/build-climate-tools.sh

COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv --system-site-packages /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

# Keep apt builds of GDAL, pygrib, rasterio, eccodes, and numpy. Replacing
# them from PyPI breaks the ABI match with libgdal / libeccodes.
RUN python - <<'PY'
import importlib.metadata as meta

wanted = [
    "GDAL",
    "gdal",
    "pygrib",
    "rasterio",
    "eccodes",
    "numpy",
    "pandas",
    "matplotlib",
    "shapely",
    "geopandas",
    "SQLAlchemy",
    "sqlalchemy",
    "PyMySQL",
    "pymysql",
    "pyproj",
]
seen = set()
lines = []
for name in wanted:
    try:
        dist = meta.distribution(name)
    except meta.PackageNotFoundError:
        continue
    key = dist.metadata["Name"].lower()
    if key in seen:
        continue
    seen.add(key)
    lines.append(f"{dist.metadata['Name']}=={dist.version}")
if not lines:
    raise SystemExit("No apt Python packages were visible inside the venv")
text = "\n".join(lines) + "\n"
open("/tmp/constraints.txt", "w", encoding="utf-8").write(text)
print(text)
PY

RUN pip install --upgrade pip \
    && pip install --constraint /tmp/constraints.txt -r /tmp/requirements.txt \
    && rm -f /tmp/requirements.txt /tmp/constraints.txt

COPY docker/entrypoint.sh /usr/local/bin/shellcast-entrypoint
RUN chmod +x /usr/local/bin/shellcast-entrypoint

COPY shellcast-analysis /opt/shellcast/shellcast-analysis
WORKDIR /opt/shellcast/shellcast-analysis

RUN python - <<'PY'
import importlib
import sys

if sys.version_info < (3, 11):
    raise SystemExit(f"Python {sys.version} is older than 3.11")

modules = [
    "osgeo.gdal",
    "pygrib",
    "rasterio",
    "eccodes",
    "geopandas",
    "numpy",
    "pandas",
    "shapely",
    "rasterstats",
    "matplotlib",
    "pytz",
    "sqlalchemy",
    "pymysql",
    "googleapiclient",
    "google_auth_oauthlib",
    "itsdangerous",
]
for name in modules:
    importlib.import_module(name)
    print("ok", name)

import importlib.metadata as meta

from osgeo import gdal

print("python", sys.version.split()[0])
for dist in ("GDAL", "numpy", "pandas", "pygrib", "rasterio", "eccodes", "geopandas"):
    print(dist, meta.version(dist))
print("gdal-lib", gdal.__version__)
PY

# wgrib2 -config and cnvgrib -h print their text and then exit non-zero.
RUN set -eux; \
    command -v wgrib2; \
    command -v cnvgrib; \
    command -v cdo; \
    command -v gdalwarp; \
    cdo -V; \
    gdalwarp --version; \
    wgrib2 -config > /tmp/wgrib2-config.txt 2>&1 || true; \
    grep -q "wgrib2 3" /tmp/wgrib2-config.txt; \
    cnvgrib -h > /tmp/cnvgrib-help.txt 2>&1 || true; \
    if grep -q "error while loading shared libraries" /tmp/cnvgrib-help.txt; then \
      cat /tmp/cnvgrib-help.txt; \
      exit 1; \
    fi; \
    grep -q -i "grib" /tmp/cnvgrib-help.txt

# cron for the compose "scheduler" service (docker/crontab). Kept as the last layer so
# adding or changing it does not rebuild the climate tools above.
RUN apt-get update && apt-get install -y --no-install-recommends cron \
    && rm -rf /var/lib/apt/lists/*

ENTRYPOINT ["/usr/local/bin/shellcast-entrypoint"]
CMD ["bash"]
