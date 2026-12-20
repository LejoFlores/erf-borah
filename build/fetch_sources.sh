#!/bin/bash
# Run on the Borah LOGIN node (network, no compiling): ERF at the pinned commit (ERF_BUILD picks which, see versions.sh) with the
# submodules the Dry Creek setup needs (AMReX, Noah-MP, RRTMGP + EKAT/Kokkos), and netcdf-fortran.
# Then compile on a compute node: sbatch build/build_cpu.slurm  (and/or build/build_gpu.slurm)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ERF_NO_MODULES=1 source $HERE/versions.sh
ERF_ROOT=${ERF_ROOT:-/bsuscratch/$USER/erf}; ERF_SRC=$ERF_ROOT/src
SRC=ERF$ERF_SUFFIX                                   # ERF, or ERF-dec18 with ERF_BUILD=dec18 (build/versions.sh)
mkdir -p $ERF_SRC && cd $ERF_SRC
if [ ! -d $SRC ]; then
  if [ $SRC != ERF ] && [ -d $ERF_SRC/ERF/.git ]; then
    # A second build borrows the history the October clone already has (read only) and downloads only the newer
    # commits, instead of all ~1 GB again. Then it copies the borrowed objects in and drops the link, so the two
    # clones stay independent. Written with options old enough for the compute nodes' git (newer git: --dissociate).
    git clone --reference $ERF_SRC/ERF https://github.com/erf-model/ERF.git $SRC
    (cd $SRC && git repack -a -d -q && rm -f .git/objects/info/alternates)
  else
    git clone https://github.com/erf-model/ERF.git $SRC
  fi
fi
cd $SRC
git fetch origin && git checkout $ERF_COMMIT
for m in $ERF_SUBMODULES; do
  if [ $m = ekat ]; then git submodule update --init --recursive Submodules/$m   # EKAT brings Kokkos as its own submodule
  else git submodule update --init Submodules/$m; fi
done
cd $ERF_SRC
if [ ! -d netcdf-fortran-$NETCDF_F_VER ]; then
  curl -fsSL https://github.com/Unidata/netcdf-fortran/archive/refs/tags/v$NETCDF_F_VER.tar.gz | tar xz
fi
# CMake from PyPI (manylinux2014 wheel, runs on the compute nodes' older glibc)
if [ ! -x $ERF_ROOT/cmake-venv/bin/cmake ]; then
  python3 -m venv $ERF_ROOT/cmake-venv
  $ERF_ROOT/cmake-venv/bin/pip install -q "cmake==$CMAKE_VER"
fi
echo "CMake: $($ERF_ROOT/cmake-venv/bin/cmake --version | head -1)"
echo "Sources in $ERF_SRC/$SRC (ERF $(cd $SRC && git rev-parse --short HEAD))."
echo "Next: ${ERF_BUILD:+ERF_BUILD=$ERF_BUILD }sbatch --export=ALL $HERE/build_cpu.slurm   and/or   ${ERF_BUILD:+ERF_BUILD=$ERF_BUILD }sbatch --export=ALL $HERE/build_gpu.slurm"
