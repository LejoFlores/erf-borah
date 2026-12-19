# East River, Colorado: domains around the ARM SAIL sites

These files run the same chain as Dry Creek (HRRR, WPS, real.exe, ERF) on the grid of Will Rudisill's East River WRF simulations. The grid comes from `user_config/namelists/namelist.wps.COLORADO` in [bsu-wrudisill/WRF-Run](https://github.com/bsu-wrudisill/WRF-Run) (master at commit 380ee33, read on 2026-12-16). The ARM SAIL facilities near Gothic sit close to the middle of the inner domain.

Nothing here has run on Borah yet. The last section lists what was checked and what was not.

## Grid

| | WPS d01 = ERF level 0 | WPS d02 = ERF level 1 |
| --- | --- | --- |
| Cells | 229 x 235 | 348 x 390 |
| Nominal cell size | 3 km | 1 km |
| True cell size, south to north edge | 3.13 to 2.87 km | 1.03 to 0.98 km |
| Extent | 687 x 705 km | 348 x 390 km |
| Latitude | 35.52 to 41.86 N | 36.81 to 40.32 N |
| Longitude | 110.59 to 102.67 W | 109.10 to 105.09 W |
| Position in the parent | | starts at d01 cell (44, 47), ratio 3 |
| ERF time step | 15 s | 5 s |

The projection is Mercator, true at 38.761 N, with d01 centred on 38.761 N, 106.63 W. Vertically there are 60 levels with the model top at 50 hPa, as at Dry Creek.

The three SAIL facilities whose coordinates were read from ARM files all lie in both domains:

| Facility | Latitude, longitude, altitude | d02 cell | Cells to the nearest d02 edge |
| --- | --- | --- | --- |
| M1 | 38.95616, -106.98785, 2886 m | (184, 237) | 154 (north) |
| S2 | 38.89836, -106.94314, 3137 m | (188, 230) | 160 (north) |
| S3 | 38.94156, -106.97313, 2857 m | (185, 235) | 155 (north) |

M1 and S3 share one 3 km cell of d01, (105, 125). `domain_check.py` prints all of these numbers from the namelist.

## Same as Rudisill's setup, and different

The two grids are his exactly: projection, reference point, cell counts, nest position and the 3:1 ratio. The rest follows this repository's Dry Creek setup, so these differ from his `namelist.wps.COLORADO` and `namelist.input.COLORADO`:

| | His namelists | Here |
| --- | --- | --- |
| Forcing | 3-hourly, two ungrib streams named SFLUX and PLEVS | Hourly HRRR 6 h forecasts from AWS |
| Vertical grid | 50 levels, top at 100 hPa | 61 levels, top at 50 hPa |
| Microphysics | Thompson (`mp_physics = 8`) | Morrison in ERF |
| Boundary layer | MYJ (`bl_pbl_physics = 2`) | YSU in ERF on both levels |
| Radiation | CAM (`ra_lw_physics = ra_sw_physics = 3`) | RRTMGP in ERF |
| Land surface | Noah-MP | Noah-MP |
| Time step | Adaptive, 9 to 24 s on d01 and 3 to 8 s on d02 | Fixed, 15 s and 5 s |
| Static data | `geog_data_res = 'modis_lakes+modis_fpar+30s'` | `'default'` |

`namelist.input` in this folder is for real.exe only. Its physics options decide which fields real.exe writes and are the Dry Creek ones.

## Steps

Pick dates inside the SAIL deployment (September 2021 to June 2023). Start with a window of a few hours: it shows whether geogrid and real.exe finish, and ERF's log gives the time per step before you commit to a whole storm.

```bash
cd ~/erf-borah
export ERF_SETUP=setup/eastriver
export ERF_CASE=/bsuscratch/$USER/erf/cases/eastriver_test
export ERF_GEOG_DIR=/path/to/WPS_GEOG          # WPS static geography data; job 2 stops at once without it
export ERF_PYTHON=/path/to/python              # one with netCDF4 and numpy, e.g. the schnaps-forcing env's
# export ERF_WRF_ENV=/path/to/env.sh           # only for your own WRF/WPS build (see run/wps_real.slurm)
# 0. The grid, the SAIL sites, and whether the four files in this folder agree (login node, any Python 3)
python3 setup/eastriver/domain_check.py
# 1. HRRR (login node). An uncropped hour is about 480 MB; with wgrib2 on PATH, --bbox crops it to about 60 MB.
module load wgrib2/3.1.3/gcc/12.1.0
python3 setup/hrrr_wps.py --start YYYY-MM-DDTHH --end YYYY-MM-DDTHH --out $ERF_CASE/hrrr --bbox 34.5 -112.0 43.0 -101.5
# 2. WPS + real.exe
WPS=$(ERF_START=YYYY-MM-DD_HH ERF_END=YYYY-MM-DD_HH sbatch --parsable --export=ALL run/wps_real.slurm)
# 3. ERF on one L40S, started only if job 2 succeeds
ERF_START="YYYY-MM-DD HH:00:00" ERF_END="YYYY-MM-DD HH:00:00" sbatch -J erf-eastriver -o erf-eastriver-%j.log \
  --dependency=afterok:$WPS --kill-on-invalid-dep=yes --export=ALL run/erf_gpu.slurm
# 4. Once job 2 is done: compare geogrid's output with the grid above, and see the model terrain at the sites
$ERF_PYTHON setup/eastriver/domain_check.py --geo-em $ERF_CASE/wps
```

Three things that are easy to trip over on Borah:

- **`python3`, not `python`.** The login node has no `python` command unless a conda environment is active. Steps 0 and 1 need only the standard library.
- **The two jobs are chained.** `run/erf_gpu.slurm` needs `wrfinput_d01`, `wrfinput_d02` and `wrfbdy_d01`, which `run/wps_real.slurm` writes at its very end. Submitted side by side, the ERF job can start before those files exist, and then stops. With `--dependency=afterok` it waits, and `--kill-on-invalid-dep=yes` cancels it if the first job fails.
- **Crop the HRRR.** Without wgrib2 on PATH the fetch keeps whole-CONUS records, and ungrib then writes about 4.8 GB per hour instead of 0.29 GB. The box above leaves at least 33 HRRR cells (about 100 km) around d01 on every side.

## Files

| File | What it does |
| --- | --- |
| `namelist.wps` | Rudisill's two domains as a WPS template, with HRRR as the forcing |
| `namelist.input` | real.exe template for the two domains |
| `inputs_eastriver` | ERF inputs: `inputs_drycreek_250m` with this grid, a 3:1 nest, a 15 s step and CO2 for 2021-23 |
| `namelist.erf` | Noah-MP options, with `wrfinput_d01` and `wrfinput_d02` |
| `domain_check.py` | Prints the grid and where the SAIL sites fall, checks that the four files above describe the same grid, and with `--geo-em` compares geogrid's output with it |

The grid is written in three places: `namelist.wps`, `namelist.input` and `inputs_eastriver`. Change them together and run `domain_check.py`; it fails if they disagree.

## HRRR in 2021-23

ungrib picks GRIB records by code and silently skips a field whose code is not in its Vtable. Between the December 2015 files and the 2021-23 files, HRRR changed three of the fields this chain reads:

| Field | 2015 files | 2021-23 files |
| --- | --- | --- |
| Sea-level pressure | PRMSL | MSLMA |
| Cloud ice | CICE | CIMIXR |
| Canopy water | not in the files | CNWAT |

With the fixed `setup/Vtable.hrrr`, a 2023 hour lost all three. real.exe needs sea-level pressure, and ERF takes cloud ice at its boundaries. Two changes handle this for any date: `setup/hrrr_wps.py` now fetches PRMSL or MSLMA, whichever the file has, and `run/wps_real.slurm` writes the Vtable with `setup/hrrr_vtable.py`, which reads the codes in the HRRR files of the case. For 2015 files the Vtable it writes is `setup/Vtable.hrrr` unchanged.

HRRR fetched for a SAIL date before this change has no sea-level pressure in it. Fetch it again; the job stops with that message if you don't.

## Things to know

- **Map factors.** On a Mercator grid the true cell size changes with latitude. A d01 cell is 4.4% wider than 3 km at the south edge and 4.5% narrower at the north edge; d02 cells stay within 2.7% of 1 km. ERF reads the map factors from each wrfinput file, so the model accounts for this. Dry Creek's Lambert grid stays within 0.1% of its nominal size, so this would be the first run here where the map factors matter.
- **Cost, estimated and not measured.** Level 0 has 3.2 million cells and level 1 has 8.1 million. Per simulated hour that is 6.6 billion cell steps: 1.8 times the Dry Creek 1 km + 250 m setup, and about 9 times fewer than the Dry Creek setup with the 50 m level. The 11.4 million cells held in memory are 1.9 times the three-level Dry Creek case. Whether that fits on one L40S is not known until it runs.
- **Terrain.** WPS's default terrain is used for both domains. No finer level around Gothic is set up yet.
- **Boundary hydrometeors, precipitation phase, output.** As at Dry Creek: see the top-level README.

## What was checked on 2026-12-16, and what was not

Checked in a cloud container, with real files:

- **Grid.** `domain_check.py` computes the footprints from `namelist.wps` with its own Mercator formulas. An independent calculation with pyproj gave the same corners, true cell sizes and site cells to every digit shown above. geogrid 4.6.0's source confirms the two conventions used: the reference point is the centre of d01, and corner attributes 13 to 16 of `geo_em` files are the outer corners.
- **SAIL sites.** The coordinates are the lat, lon and alt variables of ARM files from 2023-01-15 (`gucmetM1.b1`, `gucaosmetS2.a1`, `gucsebsS3.b1`).
- **HRRR and ungrib.** `hrrr_wps.py` fetched one hour of December 2015 and two hours of January 2023. WPS 4.6.0's ungrib, built with gfortran, ran on them with the Vtable from `hrrr_vtable.py`. The 2023 intermediate files hold sea-level pressure, cloud ice on 50 levels, canopy water and 9 soil levels. With the fixed `setup/Vtable.hrrr` the same 2023 hour had no sea-level pressure, cloud ice or canopy water. For the 2015 hour the written Vtable is byte-identical to `setup/Vtable.hrrr`, and the output holds sea-level pressure and cloud ice as before. The record inventories (`.idx`) of one hour each in December 2021 and February 2022 list the same three names as January 2023.
- **HRRR crop (added 2026-12-19).** One January 2023 hour cropped with `wgrib2 -small_grib` to the box in the steps (wgrib2 3.8.0; Borah's module is 3.1.3): 484 MB became 59 MB on a 333 x 343 grid, ungrib read it with the same Vtable and wrote the same 39 fields and level counts as for the uncropped hour, and its output shrank from 4.8 GB to 0.29 GB. At the M1 site and at two corners of d01, the nearest grid point has the same coordinates in both files, with the same sea-level pressure and 2 m temperature and a surface height within 0.04 m. The margin around d01 was computed from the cropped grid's own Lambert parameters.
- **Job scripts.** `run/wps_real.slurm` and `run/erf_gpu.slurm` ran from start to finish for this setup and for the Dry Creek defaults, with the real ungrib and with stand-ins for geogrid, metgrid, real.exe and ERF that only create placeholder files. This tests the scripts' logic (setup folder, number of domains, dates, Vtable, files copied), not the programs. For Dry Creek the ERF inputs written are the same as before the change.
- **ERF source, by reading (commit 5fa15bd).** A refinement ratio of 3 is accepted, the nest box in `inputs_eastriver` lands on whole parent cells without snapping, and map factors are read per level for Mercator grids.

Not checked:

- **geogrid, metgrid, real.exe and ERF have not run on this grid.** The host of the WPS static data was not reachable from the container, and the runs belong on Borah. Untested, then: `geog_data_res = 'default'` against Borah's WPS_GEOG, real.exe on this terrain, ERF with a 3:1 nest and these map factors, whether 15 s and 5 s are stable, and GPU memory.
- **`domain_check.py --geo-em`** has not seen real geogrid output.
- **The papers that used this grid.** The publisher pages could not be opened from the container, so the grid is matched to the namelist in Rudisill's repository and no paper is cited here for it.

Not here yet: a `namelist.input` and job for running WRF itself on this grid, a finer ERF level around Gothic, and a SCHNAPS setup for the same area.
