# ERF on Borah: Dry Creek Dec 2015, compared with SCHNAPS at 50 m

These scripts build ERF (github.com/erf-model/ERF) on Borah and run it on the same storm, forcing and grids as the SCHNAPS 50 m case (schnaps-borah `setup/drycreek/drycreek_50m_setup.yml`).

A second setup covers the East River in Colorado, around the ARM SAIL sites at Gothic, on the grid of Will Rudisill's WRF simulations (3 km with a 1 km nest). It uses the same scripts with `ERF_SETUP=setup/eastriver`; see [setup/eastriver/README.md](setup/eastriver/README.md). On Borah it has run through WPS, real.exe and the boundary fill, and ERF has run on it in short tests; a complete run is still to come.

The chain is:

1. HRRR from AWS
2. WPS
3. real.exe, which writes `wrfinput_d01`, `wrfinput_d02`, `wrfinput_d03` and `wrfbdy_d01`
4. ERF, with a 1 km domain plus 250 m and 50 m static refinement levels

Everything installs under `/bsuscratch/$USER/erf` (override with `ERF_ROOT`).

## Steps

```bash
git clone https://github.com/LejoFlores/erf-borah ~/erf-borah && cd ~/erf-borah
# 1. Login node: sources (ERF at a pinned commit + AMReX, Noah-MP, RRTMGP, EKAT; netcdf-fortran)
bash build/fetch_sources.sh
# 2. Compute node: builds (CPU ~1 h; GPU needs SCHNAPS's NVHPC 24.5 for CUDA 12.4, see env_gpu.sh)
sbatch build/build_cpu.slurm
sbatch build/build_gpu.slurm
# 3. Optional but recommended: SCHNAPS's 30 m terrain for the 250 m and 50 m levels (see below).
#    Needs numpy, netCDF4 and pyproj, e.g. the schnaps-forcing conda env
# 4. The case. One set of exports serves the three jobs below; each job starts only if the one before it succeeds.
export ERF_CASE=/bsuscratch/$USER/erf/cases/drycreek_dec2015
export ERF_START=2015-12-18_18 ERF_END=2015-12-19_06
export ERF_GEOG_DIR=/path/to/WPS_GEOG          # WPS static geography data
export ERF_PYTHON=/path/to/python              # one with netCDF4 and numpy; ERF_WRF_ENV=/path/env.sh uses your own WRF/WPS build
# 5. HRRR for WPS, fetched in a job on the short partition (not on the login node). The same 6 h forecasts as the
#    SCHNAPS forcing, cropped with wgrib2 to the box in setup/hrrr_bbox: a few MB per hour instead of ~420 MB.
HRRR=$(sbatch --parsable --export=ALL run/hrrr_fetch.slurm)
# 6. WPS + real.exe. It stops in its first seconds if ERF_GEOG_DIR or an HRRR hour is missing.
WPS=$(sbatch --parsable --dependency=afterok:$HRRR --kill-on-invalid-dep=yes --export=ALL run/wps_real.slurm)
# 7. ERF on one L40S (it needs the files job 6 writes)
sbatch --dependency=afterok:$WPS --kill-on-invalid-dep=yes --export=ALL run/erf_gpu.slurm
```

The defaults cover the wettest 12 h, the same window as the SCHNAPS d01 smoke test. For the full storm, use `ERF_START=2015-12-18_00 ERF_END=2015-12-23_00`. All three job scripts read dates as `YYYY-MM-DD_HH` or as `"YYYY-MM-DD HH:00:00"`.

## Files

| File | What it does |
| --- | --- |
| `build/versions.sh` | Pinned versions: ERF commit 5fa15bd (2026-10-08), or 163ddec (2026-12-18) with `ERF_BUILD=dec18`; netcdf-fortran 4.6.1, CUDA arch 8.9 (L40S) |
| `build/README.md` | The second ERF build (current development) beside the October one: folders, steps, what changed upstream, what was tested |
| `build/env_gcc12.sh`, `build/env_gpu.sh` | Module environment (GCC 12.1, OpenMPI 4.1.3, parallel netcdf-c 4.10, HDF5 1.14.6, CMake 3.25). The GPU build adds CUDA 12.4 from SCHNAPS's NVHPC 24.5 install |
| `build/fetch_sources.sh` | Clones sources (network only; login node, or a `short` job if compute nodes reach github.com) |
| `build/compile.sh`, `build/build_{cpu,gpu}.slurm` | Compute node: builds netcdf-fortran and then ERF (MPI, NetCDF, Noah-MP, RRTMGP). Copies the Noah-MP table and RRTMGP data to `$ERF_ROOT/data` and writes `build-info-*.txt` |
| `run/hrrr_fetch.slurm`, `setup/hrrr_bbox` | Job on the `short` partition that runs `setup/hrrr_wps.py` for the case's dates and crops each hour with wgrib2 to the box in the setup folder's `hrrr_bbox`. Hours already fetched are skipped, so a job that was cut short can be submitted again |
| `setup/hrrr_wps.py` | Fetches only the HRRR GRIB records that ungrib reads (byte ranges, neighbouring records in one request; `--workers` hours at once, `--resume` to carry on). Native levels and surface fields come from wrfnat; soil fields come from wrfprs, because 2015 wrfnat has none. Sea-level pressure is taken under either of its names (PRMSL in 2015, MSLMA in 2021-23), and so are cloud ice (CICE, CIMIXR) and cloud water (CLMR in most hours, CLWMR in others). An hour whose index lacks a field the chain needs stops the fetch |
| `setup/Vtable.hrrr`, `setup/hrrr_vtable.py` | The ungrib Vtable for the 2015 files, and the script that rewrites its sea-level pressure, cloud ice and canopy water lines to the GRIB codes found in a case's HRRR files. `wps_real.slurm` runs it; for 2015 files the result is `Vtable.hrrr` unchanged |
| `setup/namelist.wps`, `setup/namelist.input` | WPS and real.exe templates for the three nests |
| `setup/wrfbdy_hydrometeors.py` | Fills QCLOUD/QRAIN/QICE/QSNOW/QGRAUP in `wrfbdy_d01`, which `real.exe` leaves zero |
| `setup/schnaps_topo_to_wps.py` | Converts the SCHNAPS terrain into a WPS static dataset |
| `setup/inputs_drycreek`, `setup/namelist.erf` | ERF inputs and Noah-MP options |
| `setup/eastriver/` | The East River setup: its own `namelist.wps`, `namelist.input`, `inputs_eastriver`, `namelist.erf`, a grid check script and a README |
| `run/wps_real.slurm` | Runs geogrid, ungrib, metgrid and real.exe. Uses Borah's Intel `wps/4.6.0` and `wrf/4.7.1` modules unless you set `WPS_DIR` and `WRF_DIR` to your own install. `ERF_SETUP` names the folder with the namelists (default `setup`); `ERF_PYTHON` must have netCDF4 and numpy, and the job now checks that before WPS starts. If the setup folder has a `nest_terrain_blend` file, the job blends each nest's terrain into its parent's near the nest edge after geogrid, as WRF does at nest start (`setup/nest_terrain_blend.py`; East River only) |
| `run/erf_gpu.slurm` | Runs ERF on one L40S, or on 2 or 4 of one node's (`-n 4 --gres=gpu:4`). `ERF_RESTART=chkNNNNN` restarts from a checkpoint, `ERF_RESTART=latest` from the newest one, and the job stops at `ERF_END`. `ERF_SETUP` names the folder with the inputs file and `namelist.erf` |
| `run/erf_chain.sh` | Submits a long run as a chain of ERF jobs of `ERF_SEGMENT_HOURS` each (default 24, on 4 GPUs), each started only if the one before succeeded and restarting from its last checkpoint; `ERF_CHAIN_PREP=1` puts the HRRR and WPS jobs in front. Run it on the login node: it only calls `sbatch` |
| `analysis/erf_precip.py` | After a run: surface precipitation (rain/snow/graupel accumulations, lowest-cell height) from every plotfile and level into one small NetCDF, plus the WPS grids' lat/lon. Needs only numpy and netCDF4: `python analysis/erf_precip.py $ERF_CASE/erf erf_precip.nc` |

## Grids

| | SCHNAPS | ERF (this setup) |
| --- | --- | --- |
| Outer | d01: 1 km, 123 x 123, oblique stereographic centred 43.7 N 116.2 W | Level 0: 1 km, 123 x 123, Lambert true at 43.7 N, same centre |
| 250 m | d02: 111 x 112 (27.7 x 28.1 km) | Level 1: 128 x 136 (32 x 34 km); covers the SCHNAPS d02 |
| 50 m | d03: 227 x 268 (11.3 x 13.4 km) | Level 2: 240 x 280 (12 x 14 km); covers the SCHNAPS d03 |
| Vertical | SCHNAPS levels | 60 levels, model top at 50 hPa |

The ERF nests are a little larger than SCHNAPS's. Their sides are snapped to whole parent cells and to multiples of 8 cells, which AMReX requires. ERF's level boxes in `inputs_drycreek` and the WPS d02 and d03 in `namelist.wps` describe the same areas. Change them together.

## Terrain and land cover

WPS's default terrain is about 1 km, which would make the 50 m level much smoother than SCHNAPS's Copernicus 30 m terrain. `schnaps_topo_to_wps.py` resamples the SCHNAPS domain terrain to a regular lat-lon WPS dataset at 0.0003° (about 30 m). It takes each point from the finest SCHNAPS domain that covers it.

Running it on the domain files gave 1,272 x 968 points from 779 to 2,304 m. To use it:

1. Copy the output into `ERF_GEOG_DIR`.
2. Add the two lines the script prints to the `HGT_M` entry of a copy of `GEOGRID.TBL`.
3. Run WPS with `ERF_GEOGRID_TBL=<that copy> ERF_GEOGRES=schnaps_topo+default`.

Land cover still comes from WPS's MODIS classes. SCHNAPS uses ESA WorldCover, so that remains a known difference.

## Things to know

- **Precipitation at the boundaries.**
  - ERF reads HRRR cloud water, rain, cloud ice, snow and graupel at the lateral boundaries (`use_wrf_bdy_qc_qi`; with Morrison each is nudged separately).
  - WRF's `real.exe` (4.3.3 to 4.7.1) fills only QVAPOR in `wrfbdy_d01`; the hydrometeor boundaries stay zero even when the met_em files have them. The Dec 2015 run of 2026-10-25 had zero hydrometeors at its boundaries for this reason.
  - `setup/wrfbdy_hydrometeors.py` fills them from the files `real.exe` writes with `all_ic_times`: `wrfinput_d01` for the start time and `wrfinput_d01.<date>` for each later hour. It uses `wrfbdy`'s own QVAPOR coupling. `wps_real.slurm` runs it after `real.exe` and prints the largest boundary value of each species. It needs Python with netCDF4 (`ERF_PYTHON`), and about a minute on Borah's scratch for 12 hours.
- **Turbulence.**
  - The draft uses YSU at 1 km and 250 m, and Deardorff LES at 50 m.
  - For a strict match with SCHNAPS (YSU everywhere), set `erf.pbl_type = YSU YSU YSU` and `erf.les_type = None None None`.
- **Precipitation phase.**
  - Noah-MP takes rain, snow and graupel from Morrison (`PCP_PARTITION_OPTION = 4`), as SCHNAPS does.
  - In ERF's Morrison output, `rain_accum` is total precipitation. `snow_accum` and `graup_accum` are parts of it.
- **Cost.**
  - The 50 m level is about 4 million cells at a 0.25 s step.
  - Start with the 12 h window. Check the time per step in the log before committing to the full storm.

## What was checked in the cloud (2026-10-20)

- **HRRR records.** I downloaded and decoded one hour (2015-12-18 18Z, 6 h lead). Every field `Vtable.raphrrr` needs is present, with matching GRIB2 codes. That covers the 50 native levels of height, pressure, temperature, humidity, winds and qc/qr/qi/qs/qg, plus the surface fields and the 9 soil levels. Mean sea-level pressure is the exception: HRRR names it PRMSL rather than MSLMA, which real.exe doesn't need because surface pressure is present. (Later runs showed that real.exe does need it; see the comment in `run/wps_real.slurm`. `setup/Vtable.hrrr` reads PRMSL.)
- **Terrain converter.** It ran on the SCHNAPS domain files.
- **ERF CPU build.** It builds with MPI + NetCDF + Noah-MP + RRTMGP: 16 min on 4 cores, using the same CMake options as `compile.sh`. A 20-step smoke test with Morrison + RRTMGP on the idealized ridge ran on 4 MPI ranks in 27 s. RRTMGP needs `erf.rad_t_sfc` and the gas mixing ratios, which are now in `inputs_drycreek`. ERF also aborts if a key appears twice in the inputs. ERF's NetCDF I/O needs the parallel netcdf-c, and Noah-MP needs netcdf-fortran. Both are handled in `compile.sh`.
- **Not yet run.** Nothing has run on Borah yet: WPS, real.exe, the GPU build and the ERF run itself.

## What was checked in the cloud (2026-12-16)

- **HRRR for other years.** The 2021-23 HRRR files name sea-level pressure MSLMA and cloud ice CIMIXR, with GRIB codes that `setup/Vtable.hrrr` does not list, so ungrib dropped both on a January 2023 hour. `hrrr_wps.py` and `wps_real.slurm` now handle both eras (see `setup/hrrr_vtable.py`). WPS 4.6.0's ungrib, built in the container, ran on real hours of December 2015 and January 2023: both now keep sea-level pressure and cloud ice, and for 2015 the Vtable is byte-identical to the one used before. The index also names cloud water two ways (CLMR or CLWMR, hour by hour); `hrrr_wps.py` takes both since 2026-12-19, tested on real hours of December 2021 (see `setup/eastriver/README.md`).
- **Job scripts.** With `ERF_SETUP` unset they write the same namelists and ERF inputs as before. This was run with the real ungrib and with stand-ins for geogrid, metgrid, real.exe and ERF.
- **East River.** See [setup/eastriver/README.md](setup/eastriver/README.md). geogrid, metgrid, real.exe and ERF had not run on that grid then (they have since: see the sections below and that README).

## What was checked in the cloud (2026-12-19)

- **Fetch job.** `run/hrrr_fetch.slurm` ran as a script for both setups with real HRRR hours. For Dry Creek, the cropped December 2015 hour is byte-identical to a wgrib2 crop of the hour fetched on 2026-12-16, ungrib 4.6.0 read it (89 x 88 points, 38 fields), and the cropped grid leaves at least 18 HRRR cells around d01. With `ERF_HRRR_BBOX=none` the file is byte-identical to the 2026-12-16 one, so joining neighbouring records into one request changes nothing in the data. East River: see `setup/eastriver/README.md`.
- **Dates.** `run/wps_real.slurm` and `run/erf_gpu.slurm` gave the same namelists and ERF inputs with `YYYY-MM-DD_HH` as with `"YYYY-MM-DD HH:00:00"`, and the same as before this change.
- **Not checked:** the job on Borah itself (the wgrib2 module inside a job, wgrib2 3.1.3, downloads from a compute node), and metgrid on cropped HRRR.

## First East River run on Borah, and the boundary fill (2026-12-19)

- **What ran on Borah.** The three chained jobs were submitted for a 12-hour window in January 2023. The fetch job ran on a `short` compute node in 5 minutes, with the wgrib2 3.1.3 module loaded inside the job; six hours cropped on Borah with that wgrib2 are byte-identical to the cloud's (3.8.0). geogrid, ungrib, metgrid (on cropped HRRR) and real.exe (WRF 4.3.3) then completed on the East River grid for the first time, in 11 minutes. `setup/eastriver/domain_check.py --geo-em` passes on that geogrid output.
- **Where it stopped.** In the boundary fill, on its first run after a real `real.exe`: `real.exe` writes the start time to `wrfinput_d01`, with no date in its name, and only later times to `wrfinput_d01.<date>`. The job gave the fill only the dated files, so it found none for the first boundary time. `wrfbdy_d01` was left as `real.exe` wrote it. The job and the script now read both.
- **Checked on that run's files, reading only.** At the first boundary time `wrfbdy_d01`'s QVAPOR equals q (c1h (mu + mub) + c2h) from `wrfinput_d01` on all four sides to 6 parts in 100 million, and its value plus 3600 s of tendency equals the same from the next hour's file to 3 in 10 million, so the edge layout and the coupling the fill relies on hold. A dry run of the fixed script on those files, with `wrfbdy_d01` opened read-only and the results kept in memory, gave values and tendencies for all 12 boundary times, five species and four sides that match an independent calculation (from MU, MUB, C1H and C2H) to 1 part in 10 million of the largest value. Snow is the largest species at these boundaries. `wrfbdy_d01` has no `INTERVAL_SECONDS` attribute, which the script had looked for (falling back to 3600 s, right here only because HRRR is hourly); the seconds now come from the file's own times.
- **Checked in the cloud.** The script and `run/wps_real.slurm` ran on stand-in files with the names, dimensions and variables `real.exe` wrote on Borah and made-up numbers with a known coupling: the layout above, a rerun on a filled file (same values), 3-hourly boundaries, a start file with a date, a window across a month end, Borah's grid size, and a missing hour, a file from another grid and no files (each stops before `wrfbdy_d01` is changed). The job script ran to the end for East River and Dry Creek with the real ungrib and stand-ins for the other programs, including `ERF_REAL_ONLY=1` on a case folder left as the failed job left it. The script as it was reproduces the job's message on these files.
- **Since then.** Rerun with real.exe and the fill only (`ERF_REAL_ONLY=1`), the job wrote `wrfbdy_d01` on Borah with the same largest values as the dry run, and ERF started on the East River grid with those boundaries. It stopped 80 s into the run, and at 222 s with a smaller time step. Short tests traced that to how the nest's edge is filled from the parent where the two levels' terrain differs, and one setting (`erf.interpolation_type = Perturbational`) removed it in those tests: `setup/eastriver/README.md`, "First ERF run" and "Second ERF run and the nest edge". Not checked yet: a complete ERF run on that grid.
