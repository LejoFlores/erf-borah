# Pinned versions for the ERF build (sourced by the other scripts).
# Which ERF. Two builds can sit side by side under $ERF_ROOT, chosen by ERF_BUILD in every build and run script:
#   ERF_BUILD unset: ERF development of 2026-10-08, in src/ERF, build-gpu, install-gpu and data (the folders
#                    already on Borah; nothing about this build changes).
#   ERF_BUILD=dec18: ERF development of 2026-12-18, in src/ERF-dec18, build-gpu-dec18, install-gpu-dec18 and
#                    data-dec18. It needs its own inputs file where keys changed (inputs_<setup>_dec18).
# The submodules ERF needs for Noah-MP and RRTMGP changed between the two: the RRTMGP library's Kokkos came
# through EKAT in October and is its own submodule (Kokkos 5.1) in December.
case ${ERF_BUILD:-} in
  "")    ERF_COMMIT=5fa15bdc5e7feecd00a6a0e0b775ebce0b690e81   # built and tested in the cloud, then on Borah
         ERF_SUBMODULES="AMReX Noah-MP RRTMGP ekat" ;;
  dec18) ERF_COMMIT=163ddecbd1b81e073c880b1a7e9f65aac32b1b9b   # CPU build and part of the CUDA build tested in the cloud (build/README.md)
         ERF_SUBMODULES="AMReX Noah-MP RRTMGP kokkos" ;;
  *) echo "ERF_BUILD=$ERF_BUILD: leave it unset (October build) or use dec18" >&2; return 1 2>/dev/null || exit 1 ;;
esac
ERF_SUFFIX=${ERF_BUILD:+-$ERF_BUILD}                # "" or -dec18: ends the src/ERF, build-*, install-* and data folder names
NETCDF_F_VER=4.6.1                                   # Noah-MP needs NetCDF-Fortran; no GCC-12 module matches netcdf-c 4.10
# GPU architecture, by ERF_GPU (build/build_gpu.slurm, run/erf_gpu.slurm): l40s (default), v100, a30.
# The L40S is slow in double precision (~1.4 TFLOPS FP64); V100 ~7.8 and A30 ~5.2.
case ${ERF_GPU:-l40s} in
  l40s) AMREX_CUDA_ARCH=8.9; KOKKOS_ARCH=ADA89 ;;       # gpu-l40 partition (L40S / L40)
  a30)  AMREX_CUDA_ARCH=8.0; KOKKOS_ARCH=AMPERE80 ;;    # shortgpu-a30 partition
  v100) AMREX_CUDA_ARCH=7.0; KOKKOS_ARCH=VOLTA70 ;;     # gpu-v100 partition
  *) echo "ERF_GPU=$ERF_GPU: use l40s, v100 or a30" >&2; return 1 2>/dev/null || exit 1 ;;
esac
CMAKE_VER=3.31.6                                     # pip-installed: Borah's CMake 3.25 lacks CUDA C++20
NVHPC_VER=24.5                                       # only for its bundled CUDA 12.4 (matches the L40S driver 550)
CUDA_VER=12.4
