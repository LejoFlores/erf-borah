#!/bin/bash
# Submit a long ERF run as a chain of jobs: each job runs ERF_SEGMENT_HOURS of model time and stops on a
# checkpoint, and the next one, started only if it succeeded, restarts from that checkpoint. Run it on the login
# node from the repository folder: it only does date arithmetic and calls sbatch.
#   cd ~/erf-borah
#   export ERF_SETUP=setup/eastriver ERF_CASE=/bsuscratch/$USER/erf/cases/<case> ERF_START=YYYY-MM-DD_HH ERF_END=YYYY-MM-DD_HH
#   export ERF_GEOG_DIR=... ERF_WRF_ENV=... ERF_PYTHON=...    # as for run/wps_real.slurm
#   ERF_CHAIN_PREP=1 bash run/erf_chain.sh     # HRRR fetch and WPS + real.exe first, then the ERF jobs
#   bash run/erf_chain.sh                      # the ERF jobs only (wrfinput and wrfbdy already in $ERF_CASE/erf)
# ERF_SEGMENT_HOURS  model hours per ERF job (default 24). ERF writes a checkpoint where each job stops.
# ERF_GPUS           GPUs per ERF job, all on one node (default 4; a gpu-l40 node has 4).
# ERF_SEGMENT_TIME   wall-time limit per ERF job (default 24:00:00; 4 L40S ran about 0.5 h per model hour here).
# ERF_EXCLUDE        nodes to avoid, as for sbatch --exclude (e.g. one with a faulty GPU).
# ERF_RESUME_FROM    YYYY-MM-DD_HH: resume a chain that stopped, from its newest checkpoint, which must be at
#                    that time; jobs are submitted from there to ERF_END (no HRRR or WPS jobs).
# ERF_CHAIN_DRYRUN=1 prints the sbatch commands and submits nothing.
# Each job's ERF_END is the end of its segment, so its stop_datetime is there; ERF_START stays the run's start.
# If a job fails, the ones after it are cancelled (--kill-on-invalid-dep). Fix the cause, then resume with
# ERF_RESUME_FROM set to the time of the newest checkpoint in $ERF_CASE/erf.
set -euo pipefail
: ${ERF_CASE:?set ERF_CASE} ${ERF_START:?set ERF_START} ${ERF_END:?set ERF_END}
[ -f run/erf_gpu.slurm ] || { echo "run this from the erf-borah folder (cd ~/erf-borah)" >&2; exit 1; }
SEG_H=${ERF_SEGMENT_HOURS:-24}
GPUS=${ERF_GPUS:-4}
SEG_TIME=${ERF_SEGMENT_TIME:-24:00:00}
todate () { local d=$1; case "$d" in ????-??-??_??) d="${d:0:10} ${d:11:2}:00:00";; esac; date -u -d "$d" +%s; }
fmt () { date -u -d @$1 +%Y-%m-%d_%H; }
T0=$(todate "$ERF_START"); T1=$(todate "$ERF_END")
[ $T1 -gt $T0 ] || { echo "ERF_END must be after ERF_START" >&2; exit 1; }
[[ $SEG_H =~ ^[1-9][0-9]*$ ]] || { echo "ERF_SEGMENT_HOURS must be a whole number of hours" >&2; exit 1; }
DRY=${ERF_CHAIN_DRYRUN:-}
submit () {   # prints the command, submits it unless dry run, echoes the job id
  echo "+ $*" >&2
  if [ -n "$DRY" ]; then echo "DRY$RANDOM"; else "$@"; fi
}
dep () { [ -n "$1" ] && echo "--dependency=afterok:$1 --kill-on-invalid-dep=yes" || true; }
EXCL=${ERF_EXCLUDE:+--exclude=$ERF_EXCLUDE}
PREV=""
TS=$T0
if [ -n "${ERF_RESUME_FROM:-}" ]; then
  TS=$(todate "$ERF_RESUME_FROM")
  [ $TS -gt $T0 ] && [ $TS -lt $T1 ] || { echo "ERF_RESUME_FROM must lie between ERF_START and ERF_END" >&2; exit 1; }
elif [ -n "${ERF_CHAIN_PREP:-}" ]; then
  mkdir -p $ERF_CASE
  HRRR=$(submit sbatch --parsable -o $ERF_CASE/erf-hrrr-%j.log --export=ALL run/hrrr_fetch.slurm)
  PREV=$(submit sbatch --parsable -o $ERF_CASE/erf-wps-real-%j.log $(dep $HRRR) --export=ALL run/wps_real.slurm)
  echo "HRRR job $HRRR, WPS + real.exe job $PREV"
fi
k=0
while [ $TS -lt $T1 ]; do
  k=$((k + 1))
  TE=$((TS + SEG_H * 3600)); [ $TE -gt $T1 ] && TE=$T1
  RST=""; [ $TS -gt $T0 ] && RST=latest            # every job after the first restarts from the newest checkpoint
  J=$(ERF_END=$(fmt $TE) ERF_RESTART=$RST submit sbatch --parsable -J erf-seg$k -t $SEG_TIME -n $GPUS -c 2 --mem=$((8 * GPUS))G \
        --gres=gpu:$GPUS $EXCL -o $ERF_CASE/erf-seg$k-%j.log $(dep "$PREV") --export=ALL run/erf_gpu.slurm)
  echo "ERF job $k: $J, $(fmt $TS) to $(fmt $TE)${RST:+, restarting from the newest checkpoint}"
  PREV=$J; TS=$TE
done
echo "Logs go to $ERF_CASE; ERF's own output to $ERF_CASE/erf/erf-<job id>.out. squeue -u \$USER shows the chain."
