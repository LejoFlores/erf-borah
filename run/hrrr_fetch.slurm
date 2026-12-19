#!/bin/bash
#SBATCH -J erf-hrrr
#SBATCH -p short
#SBATCH -N 1
#SBATCH -n 1
#SBATCH -c 4
#SBATCH -t 04:00:00
#SBATCH -o erf-hrrr-%j.log
# HRRR for WPS, fetched from the AWS archive by setup/hrrr_wps.py on a compute node, so that the login node is
# left alone. Same variables as run/wps_real.slurm; chain that job to this one:
#   export ERF_CASE=/bsuscratch/$USER/erf/cases/drycreek_dec2015 ERF_START=2015-12-18_18 ERF_END=2015-12-19_06
#   HRRR=$(sbatch --parsable --export=ALL run/hrrr_fetch.slurm)
#   WPS=$(sbatch --parsable --dependency=afterok:$HRRR --kill-on-invalid-dep=yes --export=ALL run/wps_real.slurm)
# The files go to $ERF_CASE/hrrr, one per hour, cropped with wgrib2 to the box in <ERF_SETUP>/hrrr_bbox
# (lat0 lon0 lat1 lon1). ERF_HRRR_BBOX="lat0 lon0 lat1 lon1" gives another box, ERF_HRRR_BBOX=none keeps
# whole-CONUS records (about 0.5 GB per hour, and ungrib then writes about 4.8 GB per hour).
# An hour that already has its file is skipped, so a job that was cut short can simply be submitted again.
# ERF_HRRR_REFETCH=1 fetches every hour again: use it after changing the box.
# ERF_HRRR_WORKERS hours are fetched at once (default: the job's cores). ERF_WGRIB2_MODULE names the wgrib2 module.
# About 110 requests and 0.5 GB of download per hour. In a cloud test on 4 cores, 13 hours of January 2023 took
# 6.5 minutes, most of it wgrib2's cropping, and came to 0.8 GB.
set -euo pipefail
for p in CASE:ERF_CASE SETUP:ERF_SETUP START:ERF_START END:ERF_END BBOX:ERF_HRRR_BBOX; do o=${p%%:*} n=${p#*:}
  [ -n "${!o:-}" ] && [ -z "${!n:-}" ] && echo "note: $o is set but ignored here; this script reads $n"; done
REPO=$SLURM_SUBMIT_DIR
: ${ERF_CASE:?set ERF_CASE}
ERF_SETUP=${ERF_SETUP:-setup}             # folder in this repository (or an absolute path), as for run/wps_real.slurm
case $ERF_SETUP in /*) SETUP_DIR=$ERF_SETUP;; *) SETUP_DIR=$REPO/$ERF_SETUP;; esac
[ -d $SETUP_DIR ] || { echo "ERF_SETUP: no folder $SETUP_DIR" >&2; exit 1; }
if [ "$ERF_SETUP" = setup ]; then ERF_START=${ERF_START:-2015-12-18_18}; ERF_END=${ERF_END:-2015-12-19_06}; fi
: ${ERF_START:?set ERF_START (YYYY-MM-DD_HH); only the Dry Creek setup has default dates}
: ${ERF_END:?set ERF_END (YYYY-MM-DD_HH)}
S=${ERF_START:0:10}T${ERF_START:11:2}; E=${ERF_END:0:10}T${ERF_END:11:2}   # also reads "YYYY-MM-DD HH:00:00"
BBOX=${ERF_HRRR_BBOX:-$(grep -v '^ *#' $SETUP_DIR/hrrr_bbox 2>/dev/null | head -1 || true)}
[ -n "$BBOX" ] || { echo "no box: $SETUP_DIR/hrrr_bbox is missing or empty. Set ERF_HRRR_BBOX=\"lat0 lon0 lat1 lon1\", or ERF_HRRR_BBOX=none for whole-CONUS records" >&2; exit 1; }

PY=${ERF_PYTHON:-python3}                 # setup/hrrr_wps.py needs only the standard library (Python 3.7 or later)
$PY -c "import sys; sys.exit(sys.version_info < (3, 7))" || { echo "ERF_PYTHON ($PY) is not Python 3.7 or later" >&2; exit 1; }
CROP=
if [ "$BBOX" != none ]; then
  [ $(echo $BBOX | wc -w) -eq 4 ] || { echo "the box needs four numbers (lat0 lon0 lat1 lon1), got: $BBOX" >&2; exit 1; }
  if ! command -v wgrib2 >/dev/null 2>&1 && command -v module >/dev/null 2>&1; then
    module purge
    module load slurm borah-base borah-libraries
    module load ${ERF_WGRIB2_MODULE:-wgrib2/3.1.3/gcc/12.1.0}
  fi
  # Without wgrib2 the fetch would quietly keep whole-CONUS records; for a storm that is hundreds of GB after ungrib
  command -v wgrib2 >/dev/null 2>&1 || { echo "wgrib2 not found (module ${ERF_WGRIB2_MODULE:-wgrib2/3.1.3/gcc/12.1.0}). Set ERF_WGRIB2_MODULE, or ERF_HRRR_BBOX=none to keep whole-CONUS records" >&2; exit 1; }
  CROP="--bbox $BBOX"
fi
RESUME=--resume; [ -n "${ERF_HRRR_REFETCH:-}" ] && RESUME=
echo "HRRR $S to $E -> $ERF_CASE/hrrr  box: $BBOX  workers: ${ERF_HRRR_WORKERS:-${SLURM_CPUS_PER_TASK:-1}}  on $(hostname)"
$PY $REPO/setup/hrrr_wps.py --start $S --end $E --out $ERF_CASE/hrrr $CROP $RESUME \
    --workers ${ERF_HRRR_WORKERS:-${SLURM_CPUS_PER_TASK:-1}} || {
  echo "HRRR fetch failed (see above). A network error here means this node could not reach noaa-hrrr-bdp-pds.s3.amazonaws.com;" >&2
  echo "submit the job again: hours already fetched are kept." >&2; exit 1; }
n=$(ls $ERF_CASE/hrrr/hrrr.*.grib2 | wc -l)
echo "$n files, $(du -sh $ERF_CASE/hrrr | cut -f1) in $ERF_CASE/hrrr. Next: sbatch --export=ALL run/wps_real.slurm (with the same ERF_ variables)"
