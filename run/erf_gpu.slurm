#!/bin/bash
#SBATCH -J erf-drycreek-gpu
#SBATCH -p gpu-l40
#SBATCH -N 1
#SBATCH -n 1
#SBATCH -c 8
#SBATCH --gres=gpu:1
#SBATCH -t 48:00:00
#SBATCH -o erf-drycreek-gpu-%j.log
# ERF at Dry Creek on one L40S, from the files run/wps_real.slurm put in $ERF_CASE/erf.
#   ERF_CASE=/bsuscratch/$USER/erf/cases/drycreek_dec2015 ERF_START="2015-12-18 18:00:00" ERF_END="2015-12-19 06:00:00" \
#   sbatch --export=ALL run/erf_gpu.slurm
# V100 instead (faster in double precision; build first with ERF_GPU=v100 build/build_gpu.slurm):
#   ERF_GPU=v100 ... sbatch -p gpu-v100 --export=ALL run/erf_gpu.slurm
# 1 km + 250 m only (no 50 m level, ~15x cheaper): ERF_INPUTS=inputs_drycreek_250m
# East River, Colorado (3 km + 1 km, see setup/eastriver/README.md): ERF_SETUP=setup/eastriver, with the dates
# given (only Dry Creek has defaults). ERF_SETUP is the folder that holds the inputs file and namelist.erf;
# the inputs file defaults to inputs_drycreek in setup and to inputs_<folder name> elsewhere.
#   ERF_SETUP=setup/eastriver ERF_CASE=/bsuscratch/$USER/erf/cases/eastriver_test ERF_START="YYYY-MM-DD HH:00:00" \
#   ERF_END="YYYY-MM-DD HH:00:00" sbatch -J erf-eastriver -o erf-eastriver-%j.log --export=ALL run/erf_gpu.slurm
# This job needs the files run/wps_real.slurm writes. To submit both at once, make this one wait for that one:
#   sbatch --dependency=afterok:<wps_real job id> --kill-on-invalid-dep=yes ... run/erf_gpu.slurm
# Dates in the WPS job's form (YYYY-MM-DD_HH) are read as well, so one pair of exports serves all the jobs.
# CPU instead: ERF_EXE=$ERF_ROOT/install-cpu/... sbatch -p bsudfq --gres=none --exclusive -n 48 ... (same script)
# Restart: ERF_RESTART=chk00123 (a checkpoint directory in $ERF_CASE/erf) sbatch --export=ALL run/erf_gpu.slurm
#   ERF_RESTART=latest takes the newest checkpoint there. ERF_END is where this job stops (stop_datetime), so a
#   long run can be split into jobs that each restart where the one before stopped: run/erf_chain.sh does that.
# Two or four GPUs on one node (a gpu-l40 node has 4; AMReX gives each rank its own GPU; the build has no
# OpenMP, so 2 cores per rank are enough): sbatch -n 4 --gres=gpu:4 -c 2 --mem=32G --export=ALL run/erf_gpu.slurm
# Current ERF (ERF_BUILD=dec18, built beside the October one; build/versions.sh): ERF_BUILD=dec18 ... sbatch ...
#   It runs in $ERF_CASE/erf-dec18 on the same wrfinput and wrfbdy files (linked from $ERF_CASE/erf), so the two
#   builds' output stays apart, and it reads inputs_<setup>_dec18 from the setup folder unless ERF_INPUTS is given.
set -euo pipefail
# Variables are ERF_-prefixed so other models' jobs (SCHNAPS, WRF, ParFlow use CASE, START, ...) can't leak in.
for p in CASE:ERF_CASE SETUP:ERF_SETUP INPUTS:ERF_INPUTS START:ERF_START END:ERF_END EXE:ERF_EXE RESTART:ERF_RESTART; do o=${p%%:*} n=${p#*:}
  [ -n "${!o:-}" ] && [ -z "${!n:-}" ] && echo "note: $o is set but ignored here; this script reads $n"; done
ERF_INPUTS_GIVEN=${ERF_INPUTS:+1}              # an inputs file named by the user is used as it is, whatever ERF_BUILD
REPO=$SLURM_SUBMIT_DIR
source $REPO/build/env_gpu.sh
: ${ERF_CASE:?set ERF_CASE}
ERF_SETUP=${ERF_SETUP:-setup}             # folder in this repository (or an absolute path)
case $ERF_SETUP in /*) SETUP_DIR=$ERF_SETUP;; *) SETUP_DIR=$REPO/$ERF_SETUP;; esac
if [ "$ERF_SETUP" = setup ]; then
  ERF_INPUTS=${ERF_INPUTS:-inputs_drycreek}; ERF_START=${ERF_START:-2015-12-18 18:00:00}; ERF_END=${ERF_END:-2015-12-19 06:00:00}
fi
ERF_INPUTS=${ERF_INPUTS:-inputs_$(basename $SETUP_DIR)}
# Another ERF build reads its own inputs file: keys were removed or renamed between the two, and ERF does not stop on
# a key it no longer reads (inputs_eastriver_dec18 lists the differences at its top)
if [ -n "${ERF_BUILD:-}" ] && [ -z "${ERF_INPUTS_GIVEN:-}" ]; then
  [ -f $SETUP_DIR/${ERF_INPUTS}_$ERF_BUILD ] || { echo "ERF_BUILD=$ERF_BUILD: no ${ERF_INPUTS}_$ERF_BUILD in $SETUP_DIR. Inputs written for the October ERF can name keys this build ignores; write that file (see setup/eastriver/inputs_eastriver_dec18), or set ERF_INPUTS to the file to use" >&2; exit 1; }
  ERF_INPUTS=${ERF_INPUTS}_$ERF_BUILD
fi
[ -f $SETUP_DIR/$ERF_INPUTS ] && [ -f $SETUP_DIR/namelist.erf ] || { echo "ERF_SETUP: no $ERF_INPUTS and namelist.erf in $SETUP_DIR" >&2; exit 1; }
: ${ERF_START:?set ERF_START ("YYYY-MM-DD HH:00:00"); only the Dry Creek setup has default dates}
: ${ERF_END:?set ERF_END ("YYYY-MM-DD HH:00:00")}
case "$ERF_START" in ????-??-??_??) ERF_START="${ERF_START:0:10} ${ERF_START:11:2}:00:00";; esac
case "$ERF_END" in ????-??-??_??) ERF_END="${ERF_END:0:10} ${ERF_END:11:2}:00:00";; esac
G=gpu; [ "${ERF_GPU:-l40s}" != l40s ] && G=gpu-$ERF_GPU
G=$G$ERF_SUFFIX                                 # install-gpu, or install-gpu-dec18 with ERF_BUILD=dec18
ERF_EXE=${ERF_EXE:-$(find $ERF_ROOT/install-$G $ERF_ROOT/build-$G -name 'erf_exec' -type f 2>/dev/null | head -1)}
[ -n "$ERF_EXE" ] || { echo "no erf_exec in $ERF_ROOT/install-$G: build it with ${ERF_BUILD:+ERF_BUILD=$ERF_BUILD }ERF_GPU=${ERF_GPU:-l40s} build/build_gpu.slurm"; exit 1; }
# The initial and boundary files named in the inputs file come from run/wps_real.slurm
for f in $(sed -n 's/^erf\.nc_\(init_file_[0-9]*\|bdy_file\) *= *"\(.*\)".*/\2/p' $SETUP_DIR/$ERF_INPUTS); do
  [ -f $ERF_CASE/erf/$f ] || { echo "no $f in $ERF_CASE/erf: run/wps_real.slurm writes it. Has that job finished? Its log is erf-wps-real-<job id>.log; sbatch --dependency=afterok:<job id> makes this job wait for it." >&2; exit 1; }
done
RUN=$ERF_CASE/erf$ERF_SUFFIX                    # erf, or erf-dec18: each build writes its output in its own folder
if [ "$RUN" != $ERF_CASE/erf ]; then
  mkdir -p $RUN
  for f in $(sed -n 's/^erf\.nc_\(init_file_[0-9]*\|bdy_file\) *= *"\(.*\)".*/\2/p' $SETUP_DIR/$ERF_INPUTS); do
    ln -sfn ../erf/$f $RUN/$f                    # the same real.exe output as the October build
  done
fi
cd $RUN
sed -e "s|__START__|$ERF_START|" -e "s|__END__|$ERF_END|" $SETUP_DIR/$ERF_INPUTS > inputs
if [ "${ERF_RESTART:-}" = latest ]; then        # the newest checkpoint in the run folder (run/erf_chain.sh uses this)
  ERF_RESTART=$(ls -d chk[0-9]* 2>/dev/null | grep -v '\.old' | sort -V | tail -1 || true)
  [ -n "$ERF_RESTART" ] && [ -f $ERF_RESTART/Header ] || { echo "ERF_RESTART=latest: no complete checkpoint (chkNNNNN with a Header) in $RUN" >&2; exit 1; }
  echo "ERF_RESTART=latest: restarting from $ERF_RESTART"
fi
[ -n "${ERF_RESTART:-}" ] && echo "erf.restart = $ERF_RESTART" >> inputs
cp $SETUP_DIR/namelist.erf .
cp $ERF_ROOT/data$ERF_SUFFIX/NoahmpTable.TBL $ERF_ROOT/data$ERF_SUFFIX/rrtmgp-*.nc .
ulimit -s unlimited          # Noah-MP's Fortran driver, as for CLM in ParFlow
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv || echo "nvidia-smi not permitted here; carrying on"   # informational only
echo "exe: $ERF_EXE"
echo "inputs: $SETUP_DIR/$ERF_INPUTS  $ERF_START to $ERF_END  (run folder $RUN)"
echo "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset}  $(ls /dev/nvidia[0-9]* 2>/dev/null | tr '\n' ' ')"
# /bsuscratch is NFS, and on NFS OpenMPI's MPI-IO (ompio) locks the whole file around every write. Noah-MP
# writes its land files collectively (at start-up, with each 3D plotfile, and in checkpoints), so with 2 or 4
# ranks the East River start-up land files took 8 to 20+ minutes (35 s and 89 s on one rank) instead of a few
# seconds. The ranks of a one-node job share one NFS client, so the locks protect nothing there; the land files
# came out byte-identical without them. Do not skip the locks for a job that spans nodes.
if [ "${SLURM_JOB_NUM_NODES:-1}" = 1 ]; then
  export OMPI_MCA_fs_ufs_lock_algorithm=${OMPI_MCA_fs_ufs_lock_algorithm:-1}
fi
echo "ranks: ${SLURM_NTASKS:-1} on ${SLURM_JOB_NUM_NODES:-1} node(s); OMPI_MCA_fs_ufs_lock_algorithm=${OMPI_MCA_fs_ufs_lock_algorithm:-unset (auto)}"
# mpirun, not srun: an srun step on Borah doesn't see the job's GPU (CUDA error 100, "no CUDA-capable
# device"), and Borah's OpenMPI has no Slurm PMI anyway. The SCHNAPS GPU jobs launch the same way.
rc=0
mpirun -np ${SLURM_NTASKS:-1} --bind-to none $ERF_EXE inputs amrex.the_arena_init_size=0 > erf-$SLURM_JOB_ID.out 2>&1 || rc=$?
grep -E "STEP|Writing" erf-$SLURM_JOB_ID.out | tail -20 || true
echo "erf_exec exit code $rc; last lines of $RUN/erf-$SLURM_JOB_ID.out:"
tail -25 erf-$SLURM_JOB_ID.out
exit $rc
