# Two ERF builds side by side

The scripts in this folder build ERF at a pinned commit. Since 2026-12-19 they can also build a second,
newer ERF beside the first one, picked by `ERF_BUILD` (see `versions.sh`). Nothing about the first
build changes: with `ERF_BUILD` unset, every script does what it did before.

| | October build (`ERF_BUILD` unset) | December build (`ERF_BUILD=dec18`) |
|---|---|---|
| ERF commit | 5fa15bd, development of 2026-10-08 | 163ddec, development of 2026-12-18 (934 commits later) |
| Submodules | AMReX, Noah-MP, RRTMGP, EKAT (which brings Kokkos) | AMReX, Noah-MP, RRTMGP, Kokkos 5.1 (EKAT is gone) |
| Source | `$ERF_ROOT/src/ERF` | `$ERF_ROOT/src/ERF-dec18` |
| Build and install | `build-gpu`, `install-gpu` | `build-gpu-dec18`, `install-gpu-dec18` |
| Run-time data (Noah-MP table, RRTMGP files) | `data` | `data-dec18` |
| Where a case runs | `$ERF_CASE/erf` | `$ERF_CASE/erf-dec18`, on the same wrfinput and wrfbdy files (linked from `$ERF_CASE/erf`) |
| Inputs file | `inputs_<setup>` | `inputs_<setup>_dec18`; the run job stops if it is missing |

## Steps on Borah

```bash
cd ~/erf-borah && git pull
# 1. Sources, in a job on the short partition: a clone of ERF at 163ddec and its four submodules (about 1.8 GB
#    on disk). It borrows the history the October clone already has, so it downloads mostly the newer commits.
F=$(ERF_BUILD=dec18 sbatch --parsable -p short -n 1 -c 2 -t 00:30:00 -o erf-fetch-%j.log --export=ALL --wrap "bash build/fetch_sources.sh")
# 2. The GPU build, on a CPU node like the October one; it starts only if the fetch succeeded
ERF_BUILD=dec18 sbatch --dependency=afterok:$F --kill-on-invalid-dep=yes --export=ALL build/build_gpu.slurm
# 3. A run: the same exports and job as for the October build, with ERF_BUILD=dec18 in front
ERF_BUILD=dec18 sbatch -J erf-dec18 -o erf-dec18-%j.log --export=ALL run/erf_gpu.slurm
```

`ERF_BUILD` is given per command, so a later command without it uses the October build as before.

Step 1 needs github.com, and whether Borah's compute nodes reach it was not checked. If its log says the clone
could not connect, run `ERF_BUILD=dec18 bash build/fetch_sources.sh` on the login node instead (git only, a few
minutes; the October sources were fetched that way) and submit step 2 without the dependency. `compile.sh` now
also checks that each source folder is at the commit `versions.sh` names before it builds.

## What changed upstream that matters for these setups

Inputs that no longer work the same (`setup/eastriver/inputs_eastriver_dec18` has these changes and nothing else):

- `erf.interpolation_type = Perturbational`, which the East River nest edge needs in the October build, was refused
  with refinement on 2026-10-11 (ERF PR 4269) and removed on 11-03 (PR 4943); ERF now ignores the key. Its successor,
  `erf.perturbational_interpolation` (PR 5303, 11-19, default true), interpolates the departures of density, density
  times potential temperature and density times water vapour from the base state, and rebuilds each refined level's
  base state in hydrostatic balance.
- `erf.use_wrf_bdy_qc_qi` was removed on 11-12 (PR 5094). Current ERF reads no hydrometeors from `wrfbdy_d01` and sets
  them to zero in the lateral ghost cells, so `setup/wrfbdy_hydrometeors.py` has no effect on this build. The initial
  state still reads QCLOUD, QRAIN, QICE, QSNOW and QGRAUP from `wrfinput_d01` and `wrfinput_d02`.
  `erf.bdy_moist_nudge_type` now takes 0, 1 or 2 (3 stops the run).
- One change needs no new line but can show in a run: this ERF lowers a fixed time step whose Courant number passes
  min(`erf.cfl`, 0.8) (`erf.fixed_dt_cfl_limit`, default true). In the October tests at 6 s the 1 km level's
  advection limit stayed between 13 and 21 s, a Courant number below 0.5, so it should act only if the winds blow
  up. It is left on; `erf.fixed_dt_cfl_limit = false` keeps 6 s whatever happens.

Fixes in two-level WRF-input runs that the October build does not have, among others:

- Initial and boundary winds and the map factor (PR 5360, 11-23). The October build divides the wrfinput U, V and W
  by the map factor, and its boundary winds carry the same factor, so its winds are the physical ones divided by
  the map factor. On the Mercator East River grid that factor runs from 0.958 to 1.047 on the 3 km level and from
  0.974 to 1.023 on the 1 km level (read from the real.exe output), so winds are up to about 4% too strong along the
  south edge and 4.5% too weak along the north edge, and close to right near the true latitude, 38.76 N. The same PR
  fixes boundary heights for WRF's hybrid coordinate, which our setups do not use (`hybrid_opt = 0`).
- Base state and coarse-to-fine filling over terrain: PRs 5390, 5406 and 5424 (the refined level's base state in
  balance, ghost cells included), 5397 (scalars interpolated as rho S / rho), 5392 (map factors on the fine level),
  5575 and 5600 (momentum on coarse/fine faces, momentum reflux removed).
- WRF nests and Noah-MP: PRs 4992 and 5044 (nest placement and its checks), 5468 (sibling nests, multilevel restarts),
  5691 (Noah-MP timing for nests that start late), 5527 (Noah-MP's land setup file taken from
  `erf.nc_init_file_<lev>` when `namelist.erf` names none; ours names them, which still works).
- The boundary potential temperature fix (PR 5268) does not change our runs: our real.exe files carry
  `USE_THETA_M = 1`, which the October build already assumed.

ERF's own input checker (`Exec/Tools/check_erf_inputs.py`, current ERF only) flags `erf.use_gravity` and
`erf.latitude` on these decks. Both are false alarms here: a WRFInput run forces gravity on, and
`erf.variable_coriolis` takes each column's latitude from the wrfinput file.

## What was tested, and where (2026-12-19)

In the cloud container, with this repository's own `fetch_sources.sh` and `compile.sh`, under a GCC 12.4,
OpenMPI 4.1.6, parallel netCDF 4.9.2 stack from conda-forge (Borah: GCC 12.1, OpenMPI 4.1.3, netcdf-c 4.10.0):

- `fetch_sources.sh` with `ERF_BUILD=dec18`: clones ERF at 163ddec with AMReX 099ec1d, Noah-MP abb2a34, RRTMGP 71693e7
  and Kokkos 3ec81ab (5.1.0), and leaves the October clone untouched. Tested once from scratch and once borrowing
  from a stand-in October clone (a copy of ERF's history up to 5fa15bd). The container's proxy refuses GitHub
  archive downloads, so netcdf-fortran was cloned with git there; on Borah it is already in place.
  After the first fetch job on Borah stopped at once (its compute node's git is older and lacks
  `--reference-if-able` and `--dissociate`), the clone step was rewritten with options old git has, and tested
  again with git 1.8.3.1: same commit and submodules, no link left to the October clone (the new clone works
  with the October one moved away), and the October clone unchanged.
- CPU build (`compile.sh cpu`): completed in 32 minutes on 4 cores and installed `erf_exec`, the RRTMGP and
  Noah-MP data in `data-dec18` and `build-info-cpu-dec18.txt`, with no compile errors.
- CUDA 12.4 build for the L40S (`compile.sh gpu`, sm_89, nvcc 12.4.131 with GCC 12.4 as host compiler): the
  configure step passes (Kokkos reports `ADA89`, AMReX architecture 89). Built: Kokkos core and containers, the
  RRTMGP library, Noah-MP, 105 of AMReX's 152 files, and 15 of ERF's 300, chosen as those that use Kokkos
  (radiation) or that our setups run through (WRF input, nest filling, the acoustic substep and slow terms,
  Morrison, Noah-MP, YSU, the surface layer). All compiled, at about a minute each on one core. The rest of ERF
  and the CUDA link were not built here, so Borah's build job is the first full CUDA build. The container's MPI
  headers are not on the compiler's search path, so the test set `CPATH` to them, as Borah's `openmpi` module
  does (that is how nvcc's host compiler finds `mpi.h` there).
- `inputs_eastriver_dec18` through ERF's checker: only the expected errors (the wrf files are not in the container)
  and the two false alarms above.

Not tested: any run of the December build, the build on Borah, and whether its results differ from the October
build's. The first East River run with it is the comparison.
