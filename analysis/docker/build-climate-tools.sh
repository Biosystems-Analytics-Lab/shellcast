#!/bin/bash
# Compile wgrib2 and cnvgrib into /usr/local.
#
# There is no maintained Docker image for this pair. NOAA does not publish
# images. NCEPLIBS-grib_util is deprecated upstream (utilities moved into
# NCEPLIBS-g2); v1.5.0 is the last release that still ships cnvgrib.
#
# Ubuntu 26.04 does not ship Jasper. NCEPLIBS needs Jasper >= 2.0.25, so
# JasPer 4.2.9 is built from source first.
# Dependency tags are the combination NCEPLIBS-grib_util v1.5.0 was tested
# with: bacio 2.4.1, sp 2.4.0, w3emc 2.11.0, ip 4.4.0, g2 3.5.1.
# wgrib2 is the minimal build used by setup-florida-dev.sh (no NetCDF, no
# ipolates, no g2c). -small_grib does not need those options.

set -euo pipefail

PREFIX=/usr/local
SRC=/tmp/ncep-src
JOBS="${BUILD_JOBS:-4}"

export FC=gfortran
export CC=gcc
export CMAKE_PREFIX_PATH="${PREFIX}"

mkdir -p "${SRC}"
cd "${SRC}"

BLAS_LIB="$(find /usr/lib -name 'libopenblas.so' | head -n 1)"
if [[ -z "${BLAS_LIB}" ]]; then
  echo "OpenBLAS shared library not found" >&2
  exit 1
fi

echo "==> jasper version-4.2.9"
rm -rf jasper jasper-build
git clone --depth 1 --branch version-4.2.9 https://github.com/jasper-software/jasper.git jasper
# JasPer rejects a build directory inside the source tree.
cmake -S jasper -B jasper-build \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="${PREFIX}" \
  -DJAS_ENABLE_DOC=OFF \
  -DJAS_ENABLE_PROGRAMS=OFF \
  -DJAS_ENABLE_SHARED=ON \
  -DBUILD_TESTING=OFF
cmake --build jasper-build -j "${JOBS}"
cmake --install jasper-build

build_lib() {
  local name="$1"
  local url="$2"
  local tag="$3"
  shift 3

  local build_target="all"
  local cmake_args=()
  while [[ $# -gt 0 ]]; do
    if [[ "$1" == "--target" ]]; then
      build_target="$2"
      shift 2
    else
      cmake_args+=("$1")
      shift
    fi
  done

  echo "==> ${name} ${tag}"
  rm -rf "${name}"
  git clone --depth 1 --branch "${tag}" "${url}" "${name}"
  cmake -S "${name}" -B "${name}/build" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="${PREFIX}" \
    -DCMAKE_PREFIX_PATH="${PREFIX}" \
    -DBUILD_TESTING=OFF \
    -DENABLE_DOCS=OFF \
    -DBLAS_LIBRARIES="${BLAS_LIB}" \
    -DLAPACK_LIBRARIES="${BLAS_LIB}" \
    "${cmake_args[@]}"
  cmake --build "${name}/build" -j "${JOBS}" --target "${build_target}"
  if [[ "${build_target}" == "all" ]]; then
    cmake --install "${name}/build"
    return
  fi
  local built
  built="$(find "${name}/build" -type f -name "${build_target}" | head -n 1)"
  if [[ -z "${built}" ]]; then
    echo "Built target ${build_target} was not found under ${name}/build" >&2
    exit 1
  fi
  install -m 755 "${built}" "${PREFIX}/bin/${build_target}"
}

build_lib bacio \
  https://github.com/NOAA-EMC/NCEPLIBS-bacio.git v2.4.1

build_lib sp \
  https://github.com/NOAA-EMC/NCEPLIBS-sp.git v2.4.0

build_lib w3emc \
  https://github.com/NOAA-EMC/NCEPLIBS-w3emc.git v2.11.0 \
  -DBUILD_WITH_BUFR=OFF

build_lib ip \
  https://github.com/NOAA-EMC/NCEPLIBS-ip.git v4.4.0

build_lib g2 \
  https://github.com/NOAA-EMC/NCEPLIBS-g2.git v3.5.1 \
  -DBUILD_WITH_W3EMC=ON

# copygb in this release does not match the ip 4.4 ipolates interface under
# gfortran 15. ShellCast only calls cnvgrib.
build_lib grib_util \
  https://github.com/NOAA-EMC/NCEPLIBS-grib_util.git v1.5.0 \
  --target cnvgrib

echo "==> wgrib2 v3.8.0"
rm -rf wgrib2
git clone --depth 1 --branch v3.8.0 https://github.com/NOAA-EMC/wgrib2.git wgrib2
cmake -S wgrib2 -B wgrib2/build \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="${PREFIX}" \
  -DUSE_NETCDF=OFF \
  -DUSE_IPOLATES=OFF \
  -DUSE_G2CLIB_LOW=OFF \
  -DUSE_G2CLIB_HIGH=OFF \
  -DBUILD_TESTING=OFF \
  -DENABLE_DOCS=OFF
cmake --build wgrib2/build -j "${JOBS}"
cmake --install wgrib2/build

cd /
rm -rf "${SRC}"
ldconfig

test -x "${PREFIX}/bin/wgrib2"
test -x "${PREFIX}/bin/cnvgrib"
echo "Installed: ${PREFIX}/bin/wgrib2"
echo "Installed: ${PREFIX}/bin/cnvgrib"
