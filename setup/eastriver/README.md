# East River, Colorado: domains around the ARM SAIL sites

These files run the same chain as Dry Creek (HRRR, WPS, real.exe, ERF) on the grid of Will Rudisill's East River WRF simulations. The grid comes from `user_config/namelists/namelist.wps.COLORADO` in [bsu-wrudisill/WRF-Run](https://github.com/bsu-wrudisill/WRF-Run) (master at commit 380ee33, read on 2026-12-16). The ARM SAIL facilities near Gothic sit close to the middle of the inner domain.

On Borah the chain has run through WPS, real.exe and the boundary fill, and ERF has run with both levels in short tests (40 minutes of model time at most). A complete run is still to come. The sections from "What was checked" on list what was checked and what was not.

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
| ERF time step | 6 s | 2 s |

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
| Time step | Adaptive, 9 to 24 s on d01 and 3 to 8 s on d02 | Fixed, 6 s and 2 s (15 s and 5 s stopped at 80 s: see "First ERF run") |
| Static data | `geog_data_res = 'modis_lakes+modis_fpar+30s'` | `'default'` |

`namelist.input` in this folder is for real.exe only. Its physics options decide which fields real.exe writes and are the Dry Creek ones.

## Steps

Pick dates inside the SAIL deployment (September 2021 to June 2023). Start with a window of a few hours: it shows whether geogrid and real.exe finish, and ERF's log gives the time per step before you commit to a whole storm.

```bash
cd ~/erf-borah
export ERF_SETUP=setup/eastriver
export ERF_CASE=/bsuscratch/$USER/erf/cases/eastriver_test
export ERF_START=YYYY-MM-DD_HH ERF_END=YYYY-MM-DD_HH
export ERF_GEOG_DIR=/path/to/WPS_GEOG          # WPS static geography data; job 2 stops at once without it
export ERF_PYTHON=/path/to/python              # one with netCDF4 and numpy, e.g. the schnaps-forcing env's
# export ERF_WRF_ENV=/path/to/env.sh           # only for your own WRF/WPS build (see run/wps_real.slurm)
# 0. The grid, the SAIL sites, and whether the files in this folder agree (a second or two, any Python 3)
python3 setup/eastriver/domain_check.py
# 1. HRRR, in a job on the short partition: fetched from AWS and cropped to the box in hrrr_bbox, about 60 MB per hour
HRRR=$(sbatch --parsable --export=ALL run/hrrr_fetch.slurm)
# 2. WPS + real.exe, started only if job 1 succeeds
WPS=$(sbatch --parsable --dependency=afterok:$HRRR --kill-on-invalid-dep=yes --export=ALL run/wps_real.slurm)
# 3. ERF on one L40S, started only if job 2 succeeds
sbatch -J erf-eastriver -o erf-eastriver-%j.log --dependency=afterok:$WPS --kill-on-invalid-dep=yes --export=ALL run/erf_gpu.slurm
# 4. Once job 2 is done: compare geogrid's output with the grid above, and see the model terrain at the sites
$ERF_PYTHON setup/eastriver/domain_check.py --geo-em $ERF_CASE/wps
```

Three things that are easy to trip over on Borah:

- **`python3`, not `python`.** The login node has no `python` command unless a conda environment is active. Step 0 needs only the standard library.
- **The three jobs are chained.** Each needs what the one before it writes: the WPS job needs the HRRR files, and `run/erf_gpu.slurm` needs `wrfinput_d01`, `wrfinput_d02` and `wrfbdy_d01`, which `run/wps_real.slurm` writes at its very end. Submitted side by side, a job can start before its inputs exist, and then stops. With `--dependency=afterok` it waits, and `--kill-on-invalid-dep=yes` cancels it if the job before it fails.
- **The download runs in a job, not on the login node.** `run/hrrr_fetch.slurm` asks for 4 cores on `short` and fetches 4 hours at a time. If it is cut short, submit it again: hours already there are skipped. `ERF_HRRR_REFETCH=1` fetches everything again.
- **The HRRR is cropped.** The job crops each hour with wgrib2 to the box in `hrrr_bbox` and stops if wgrib2 is missing, because whole-CONUS records make ungrib write about 4.8 GB per hour instead of 0.29 GB. The box leaves at least 33 HRRR cells (about 100 km) around d01 on every side; `domain_check.py` fails if the grid is moved and the box no longer holds it.
- **One date form.** `ERF_START` and `ERF_END` as `YYYY-MM-DD_HH` serve all three jobs. `"YYYY-MM-DD HH:00:00"` is read too.

## Files

| File | What it does |
| --- | --- |
| `namelist.wps` | Rudisill's two domains as a WPS template, with HRRR as the forcing |
| `namelist.input` | real.exe template for the two domains |
| `inputs_eastriver` | ERF inputs: `inputs_drycreek_250m` with this grid, a 3:1 nest whose edge is filled from the parent as departures from the reference state, a 6 s step, ERF's checks for invalid values switched on, and CO2 for 2021-23 |
| `namelist.erf` | Noah-MP options, with `wrfinput_d01` and `wrfinput_d02` |
| `inputs_eastriver_dec18` | The same inputs for the December ERF build (`ERF_BUILD=dec18`, see `build/README.md`): the nest edge set with that build's `erf.perturbational_interpolation`, no hydrometeor boundary setting, and `erf.bdy_moist_nudge_type = 1`. Every other line is the same as in `inputs_eastriver`; keep them in step |
| `hrrr_bbox` | The latitude-longitude box HRRR is cropped to for this grid (read by `run/hrrr_fetch.slurm`) |
| `nest_terrain_blend` | `5 5`: the WPS job blends d02's terrain into d01's over the nest's outer 10 rows before metgrid, with WRF's default widths (`setup/nest_terrain_blend.py`; see the last section) |
| `domain_check.py` | Prints the grid and where the SAIL sites fall, checks that the namelists and the ERF inputs describe the same grid and that the box in `hrrr_bbox` holds d01, and with `--geo-em` compares geogrid's output with it |

The grid is written in three places: `namelist.wps`, `namelist.input` and `inputs_eastriver`. Change them together and run `domain_check.py`; it fails if they disagree, or if d01 comes within half a degree of the edge of the box in `hrrr_bbox`.

## HRRR in 2021-23

ungrib picks GRIB records by code and silently skips a field whose code is not in its Vtable. Between the December 2015 files and the 2021-23 files, HRRR changed three of the fields this chain reads:

| Field | 2015 files | 2021-23 files |
| --- | --- | --- |
| Sea-level pressure | PRMSL | MSLMA |
| Cloud ice | CICE | CIMIXR |
| Canopy water | not in the files | CNWAT |

With the fixed `setup/Vtable.hrrr`, a 2023 hour lost all three. real.exe needs sea-level pressure, and ERF takes cloud ice at its boundaries. Two changes handle this for any date: `setup/hrrr_wps.py` now fetches PRMSL or MSLMA, whichever the file has, and `run/wps_real.slurm` writes the Vtable with `setup/hrrr_vtable.py`, which reads the codes in the HRRR files of the case. For 2015 files the Vtable it writes is `setup/Vtable.hrrr` unchanged.

HRRR fetched for a SAIL date before this change has no sea-level pressure in it. Fetch it again; the job stops with that message if you don't.

### Cloud water has two names in the index (added 2026-12-19)

`hrrr_wps.py` picks records by their name in HRRR's `.idx` files, and those files name cloud water CLMR in most hours and CLWMR in others. The GRIB record is the same one (codes 0, 1, 22 on hybrid levels; wgrib2 3.8.0 lists both as CLMR), so only the index text differs. Counted in the index files of the forecasts the script uses (6 h lead, or the next longer lead for the 7 hours of 2015 where the archive has no 6 h forecast):

| Valid hours | Hours | Index says CLWMR |
| --- | --- | --- |
| 18 to 23 December 2015 | 121 | 0 |
| 23 December 2021 to 1 January 2022 | 241 | 14 |
| 14 to 18 January 2023 | 85 | 0 |

Until this change the script knew only CLMR. In a CLWMR hour it wrote the file without cloud water (531 records instead of 581), and ungrib finished normally on it with no QC field, so nothing later in the chain would have said so. Two changes close this:

- `hrrr_wps.py` takes both names, and before it writes an hour it checks that hour's index for every field it needs. If one is missing it stops, names the field, and lists the names the index does use, so a future renaming is a one-line fix and not a silent gap.
- `hrrr_vtable.py`, which the WPS job runs on every HRRR file of the case, stops the job if a file has no cloud water, rain, snow or graupel on the hybrid levels. This catches a file left on disk by the earlier script, which `--resume` would keep. Delete that file and run the fetch job again.

The same naming was found and fixed in erftools (pull request 125 of github.com/erf-model/erftools), which is where this was noticed. HRRR fetched before this change for the December 2015 or January 2023 windows above is complete.

## Things to know

- **Map factors.** On a Mercator grid the true cell size changes with latitude. A d01 cell is 4.4% wider than 3 km at the south edge and 4.5% narrower at the north edge; d02 cells stay within 2.7% of 1 km. ERF reads the map factors from each wrfinput file, so the model accounts for this. Dry Creek's Lambert grid stays within 0.1% of its nominal size, so this would be the first run here where the map factors matter.
- **Cost.** Level 0 has 3.2 million cells and level 1 has 8.1 million, and both fit on one L40S (46 GB). With 6 s and 2 s, a level-0 step with its three level-1 steps took 4.1 s of wall time, 6.5 s when Noah-MP ran (every 30 s of model time), 21 s when radiation ran on the 1 km level (every 100 of its steps, 200 s) and 27 s when it ran on both: 5.14 s on average over the 400 steps of a 40-minute test. A simulated hour is 600 level-0 steps, so about 51 minutes of wall time, and a 12-hour run about 10.3 hours plus its output: about 2 minutes per plotfile ("Output cost" under "Second ERF run") and about 5 minutes per restart file (the first, 4.1 GB, took 284 s). The 3 km level alone takes 0.43 s per step. The first run's 15 s step took 3.9 s, and 6.4 s with Noah-MP.
- **Terrain.** WPS's default terrain is used for both domains. No finer level around Gothic is set up yet.
- **Boundary hydrometeors, precipitation phase, output.** As at Dry Creek: see the top-level README.

## What was checked on 2026-12-16, and what was not

Checked in a cloud container, with real files:

- **Grid.** `domain_check.py` computes the footprints from `namelist.wps` with its own Mercator formulas. An independent calculation with pyproj gave the same corners, true cell sizes and site cells to every digit shown above. geogrid 4.6.0's source confirms the two conventions used: the reference point is the centre of d01, and corner attributes 13 to 16 of `geo_em` files are the outer corners.
- **SAIL sites.** The coordinates are the lat, lon and alt variables of ARM files from 2023-01-15 (`gucmetM1.b1`, `gucaosmetS2.a1`, `gucsebsS3.b1`).
- **HRRR and ungrib.** `hrrr_wps.py` fetched one hour of December 2015 and two hours of January 2023. WPS 4.6.0's ungrib, built with gfortran, ran on them with the Vtable from `hrrr_vtable.py`. The 2023 intermediate files hold sea-level pressure, cloud ice on 50 levels, canopy water and 9 soil levels. With the fixed `setup/Vtable.hrrr` the same 2023 hour had no sea-level pressure, cloud ice or canopy water. For the 2015 hour the written Vtable is byte-identical to `setup/Vtable.hrrr`, and the output holds sea-level pressure and cloud ice as before. The record inventories (`.idx`) of one hour each in December 2021 and February 2022 list the same three names as January 2023.
- **Cloud-water names (added 2026-12-19).** Two real hours of 23 December 2021 were fetched and cropped, 09 UTC (index name CLMR) and 10 UTC (CLWMR). The script before this change wrote the 10 UTC hour with 531 records, and ungrib 4.6.0 read that file without error into an output with no QC. The script after it writes 581 records for both hours, with cloud water on 50 levels in each (maximum 1.4 and 1.1 g/kg), and `hrrr_vtable.py` stops on the old 10 UTC file with a message that names it. Run over the index files of the three windows in the table above, the new check passes all 447 hours and the record count is 581 (580 in 2015, which has no canopy water) in every hour; with CLWMR taken out of its name list, the check stops on exactly the 14 hours. A January 2023 hour fetched with the new script is byte-identical to the copy the earlier script made. Not run: the fetch job on Borah with this version.
- **HRRR crop (added 2026-12-19).** One January 2023 hour cropped with `wgrib2 -small_grib` to the box in the steps (wgrib2 3.8.0; Borah's module is 3.1.3): 484 MB became 59 MB on a 333 x 343 grid, ungrib read it with the same Vtable and wrote the same 39 fields and level counts as for the uncropped hour, and its output shrank from 4.8 GB to 0.29 GB. At the M1 site and at two corners of d01, the nearest grid point has the same coordinates in both files, with the same sea-level pressure and 2 m temperature and a surface height within 0.04 m. The margin around d01 was computed from the cropped grid's own Lambert parameters.
- **Fetch job (added 2026-12-19).** `run/hrrr_fetch.slurm`, run as a script on 4 cores, fetched and cropped 13 hours of January 2023 in 6.5 minutes (0.8 GB). One of the files is byte-identical to a wgrib2 crop of the same hour fetched by the earlier, one-request-per-record version of `hrrr_wps.py`. ungrib 4.6.0 read all 13 hours; the first and last hold the same 39 fields, including sea-level pressure, cloud ice and canopy water. Submitted again, the job skipped all 13; with one file removed it fetched that hour only.
- **Job scripts.** `run/wps_real.slurm` and `run/erf_gpu.slurm` ran from start to finish for this setup and for the Dry Creek defaults, with the real ungrib and with stand-ins for geogrid, metgrid, real.exe and ERF that only create placeholder files. This tests the scripts' logic (setup folder, number of domains, dates, Vtable, files copied), not the programs. For Dry Creek the ERF inputs written are the same as before the change.
- **ERF source, by reading (commit 5fa15bd).** A refinement ratio of 3 is accepted, the nest box in `inputs_eastriver` lands on whole parent cells without snapping, and map factors are read per level for Mercator grids.

Not checked:

- **ERF has not run on this grid.** Untested, then: ERF with a 3:1 nest and these map factors, whether 15 s and 5 s are stable, and GPU memory. (geogrid, metgrid and real.exe had not run either on 2026-12-16; they have since, and ERF has run in short tests: see below.)
- **The papers that used this grid.** The publisher pages could not be opened from the container, so the grid is matched to the namelist in Rudisill's repository and no paper is cited here for it.

Not here yet: a `namelist.input` and job for running WRF itself on this grid, a finer ERF level around Gothic, and a SCHNAPS setup for the same area.

## First run on Borah (2026-12-19)

- **The fetch job ran on Borah**, on a `short` compute node in 5 minutes: the wgrib2 3.1.3 module loads inside the job and downloads from a compute node work. Six hours cropped on Borah with that wgrib2 are byte-identical to the cloud's (3.8.0).
- **geogrid, ungrib, metgrid and real.exe ran on this grid**, for a 12-hour window in January 2023, with `geog_data_res = 'default'` against Borah's WPS_GEOG, HRRR cropped to `hrrr_bbox`, and WRF 4.3.3's real.exe.
- **`domain_check.py --geo-em` passes on that geogrid output.** The corners of both domains match the intended ones to 0.00001 degrees, and the map factors run from 0.9582 to 1.0468 on d01 and from 0.9739 to 1.0227 on d02, as computed. Terrain spans 1060 to 4022 m on d01 and 1329 to 4140 m on d02. At the sites the 1 km terrain is 75 to 81 m above the site elevation (M1 2961 m for 2886 m, S2 3217 m for 3137 m, S3 2938 m for 2857 m); on the 3 km grid M1's cell is at 3121 m.
- **The job then stopped in the boundary fill**, which had not run on real `real.exe` output before. The cause, the fix and what was checked are in the top-level README. ERF started later the same day: next section.

## First ERF run (2026-12-19)

- **What ran.** With the boundary fill fixed, real.exe and the fill were rerun from the existing metgrid files (`ERF_REAL_ONLY=1`, 3.5 minutes); the fill wrote `wrfbdy_d01` inside the job, with the same largest values as the read-only dry run. ERF then started on one L40S. Both levels were set up, which took about 7 minutes, 284 s of it for the first checkpoint. Five level-0 steps of 15 s followed, each with three level-1 steps of 5 s.
- **Where it stopped.** At 80 s, at the start of the 17th level-1 step, with ERF's message `SurfaceLayer fill_qsurf_with_qsat: failed to convert the authoritative surface potential temperature to absolute temperature`. In the source (commit 5fa15bd) that check runs over water cells only. It fails when density, potential temperature or water vapour in the lowest model cell above one is not a finite number, or when the surface temperature cannot be converted at the pressure computed from them. The 1 km grid has 352 lake cells, and their surface temperatures in `wrfinput_d02` are finite (273.15 to 281.0 K). The likeliest reading is that the model state above a lake cell had become invalid during the step before. The log names neither the cell nor the variable, and does not show when the first bad value appeared.
- **What ERF's own numbers say about the time step.** At every step ERF prints the largest fixed step its stability estimates allow ("Based on cfl of one"):

  | Limit | 3 km | 1 km |
  | --- | --- | --- |
  | Sound waves, with the terrain | 4.3 s | 1.6 s |
  | Sound waves, without the terrain | 20.3 s | 6.9 s |
  | Advection, first step | 11.1 s | 4.5 s |
  | Advection, steps 2 to 6 | 39 to 53 s | 19 to 22 s |

  With 15 s and 5 s and 6 acoustic substeps, a substep was 0.58 and 0.53 of the first row. ERF's own rule for choosing the number of substeps keeps that at 1/3 or less, and it printed `smallest even ratio is: 10` at every step. The first step was 1.35 and 1.11 times the advection limit of the initial state. The Dry Creek run that completed 12 hours stayed well inside both: its substeps were 0.42, 0.22 and 0.14 of the limits of its 1 km, 250 m and 50 m levels, and its steps were never above 0.24 of the advection limit. At Dry Creek the first step's advection limit was also close to the one computed without the terrain (21.1 against 23.6 s at 1 km). Here it was about a fifth of it (11.1 against 58.6 s, and 4.5 against 21.4 s) and rose fourfold after one step, which suggests strong motion along the terrain-following levels in the initial state. ERF's own 3 km example with real data (`Exec/CanonicalTests/Hurricanes`, Katrina) uses 4 s.
- **What changed.** `inputs_eastriver` now sets 6 s and 2 s: a substep is 0.23 and 0.21 of the sound-wave limit and the first step 0.54 and 0.44 of the advection limit. It also sets `erf.check_for_nans = 2`, so that ERF stops at the first value that is not a number and prints its variable and cell, and `erf.substepping_diag = true`, which prints the acoustic and vertical-advection CFL numbers at every step.
- **Not known.** Whether the time step was the cause. Nothing in the log rules out the nest edge, the terrain rebuilt from the WRF heights (ERF reported node heights up to 427 m and 239 m away from direct interpolation on the two levels, and first layers as thin as 27 m and 20 m) or the physics. The new settings have not run yet. (They ran later the same day and stopped at 222 s: the time step was not the cause. See the next section.)

## Second ERF run and the nest edge (2026-12-19)

- **What ran.** The run was repeated with 6 s and 2 s. It went 37 level-0 steps (222 s of model time, against 80 s before), and ERF's check then stopped it at 226 s: `NaN found in component 0` (density) at a 1 km cell 12 cells inside the nest's east edge, in the fourth level. Through 216 s the limits ERF prints for the 1 km level were steady (sound waves 1.57 s, advection 21 s). In the 38th step both fell to 0.71 s, which means wind of several hundred m/s. So the time step was not the cause: a smaller one only delayed the stop.
- **Short tests.** Each was a job on one L40S from the same `wrfinput` and `wrfbdy` files, with only the named settings of `inputs_eastriver` changed, apart from a step limit, the output times, a shorter list of output fields and no restart files:

  | Test | Model time | Result |
  | --- | --- | --- |
  | 3 km level alone (`amr.max_level = 0`) | 2 h | Completed, 0.43 s of wall time per step. Horizontal wind extremes stay steady. The largest vertical wind grows from 0.7 m/s to 9.7 m/s in 10 minutes and 14.1 m/s at 1 h, then eases to 11.0 m/s at 2 h, always in one column (see "Not known") |
  | Both levels, unchanged, fields written every 36 s | 222 s | Stopped at the same step as the run, with the first invalid value 9 cells inside the east edge, three cells south of the run's |
  | Both levels, `erf.interpolation_type = Perturbational` | 8 min | Completed. The 1 km limits stay at 1.57 s and 21 to 22 s |
  | The same | 40 min | Completed. At 40 min u runs from -14 to 49 m/s, v from -16 to 36 m/s and w from -16 to 19 m/s. Below the tenth level the rms vertical wind is 0.95 m/s in the nest's outermost row and 0.97 m/s in its interior. The 1 km sound-wave limit stays at 1.57 s; the advection limit with terrain goes from 21 s to 13 s as the vertical wind grows |
  | The same, with 10 s and 3.33 s and 8 substeps | 40 min | Completed, but not usable. In the 3 km level one column in the Sawatch Range (38.76 N, 106.25 W) develops a meridional wind that changes sign from one level to the next: 84 m/s at 20 min and 159 m/s at 40 min, in the second to fourth levels. The 1 km extremes are within 0.1 m/s of the 6 s test's, and the limits ERF prints look ordinary throughout |

- **Where it starts.** In the unchanged test the 1 km fields are ordinary at 216 s: u from -12 to 47 m/s, v from -14 to 37 m/s, w from -11 to 12 m/s. At 222 s the outermost row of 1 km cells on the east edge holds speeds up to 504 m/s and the second row up to 283 m/s, while the third row has 35 m/s, like the rest of the level. The cells are at 37.62 N (three cells along the edge), in the second to fifth levels. No other part of the level is disturbed.
- **Why there.** The nest keeps its own 1 km terrain right up to its edge. With `erf.amr_terrain_refinement = transform`, ERF builds the 1 km mesh as the parent's mesh interpolated, plus the difference between the 1 km terrain and the interpolated 3 km terrain, fading linearly to the top (`init_fine_terrain_grid` in `Source/Utils/ERF_TerrainMetrics.cpp`, commit 5fa15bd). Nothing blends that difference away towards the edge. In the run's first plotfile, cell heights in the nest's outermost row differ from the parent's by 55 m rms at the lowest level, from 195 m below to 267 m above, and by 62 m rms ten rows in. At the failing cells the nest is 250 m above the parent. The cells just outside the nest are filled from the parent at the same level index, by default with its full density and potential temperature (`erf.interpolation_type = FullState`). At that spot, at the start of the run, the parent's values interpolated to the first cell outside the nest are 3.3 to 3.6% denser and 0.9 to 2.7 K lower in potential temperature than the nest's edge cell at the same level, and belong to air 300 to 330 m lower, over the lowest six levels. With `Perturbational`, ERF subtracts each level's reference state, which follows that level's own heights, before it interpolates, and adds the nest's reference state back. The height difference then no longer arrives as a jump in density.
- **WRF handles this differently.** At nest start WRF replaces the nest's terrain with the interpolated parent terrain in its outer `spec_bdy_width` rows and blends to the fine terrain over the next `blend_width` rows (`blend_terrain` in `dyn_em/nest_init_utils.F`, WRF 4.3.3, when `save_topo_from_real` is set). ERF at this commit has no such step, so a nest edge over steep terrain needs one of the two: the perturbational fill, or terrain blended before real.exe.
- **What changed.** One line in `inputs_eastriver`: `erf.interpolation_type = Perturbational`.
- **Not known.**
  - Anything past 40 minutes of model time with both levels. The option is documented (`Docs/sphinx_doc/Inputs.rst`), but no example in ERF's `Exec` folder uses it.
  - Whether the edge is good enough for precipitation work. The terrain mismatch is still there; only its effect on the fill is removed. If the edge misbehaves in a longer run, the next step is to blend d02's terrain into d01's over its outer rows before real.exe, as WRF does. (It did, after 8.4 hours: see the last section.)
  - The updraft in the first test. It sits near 40.31 N, 105.56 W in the lee of the Front Range, in the 3 km level with or without the nest. That is where the nest's north edge runs: on the 1 km level it lies in the outermost four rows, at 15 m/s after 20 minutes and 19 m/s after 40 minutes, still strengthening when the test ended. The initial state has a westerly wind of 30 m/s at the lowest level there, so a lee wave is plausible, but whether it is that, the cold start or the edge was not examined. A longer run will show whether it settles as it did at 3 km.
  - How far the time step can be raised. Not to 10 s (last row of the table), and nothing between 6 s and 10 s was tried. The 3 km level at 6 s showed no such column in 2 hours. With 6 s ERF prints `smallest even ratio is: 4` for the acoustic substeps against the 6 that are set, so fewer substeps may be possible; that was not tried either.
- **Output cost.** Every plotfile also writes Noah-MP's land state (`lnd<step>/Level_N.nc`): about 35 s for the 3 km level and 95 s for the 1 km level in these tests, with no switch for it at this commit. Hourly output adds about 2 minutes per hour of model time; output every few steps is not practical.

## 12-hour run and the nest's terrain (2026-12-20)

- **What ran.** The whole 12-hour window, with both levels and the settings above. It stopped after 8.4 hours of model time (30254 s, 10 h 43 min of wall time on one L40S), with ERF's check reporting a density that was not a number in a 1 km cell at the lowest level, 6 rows inside the nest's north edge (40.27 N, 106.20 W). The hourly fields up to 8 h look ordinary (1 km vertical wind within 12 m/s) and the limits ERF prints were steady to the last step.
- **Reruns from the 6-hour checkpoint**, each on one L40S with only output and check settings changed:
  - 6 h to 8 h: the fields at 6, 7 and 8 h match the run's to the last digit (per box, every field, both levels). Restarts are exact with this setup, so the failure can be replayed from a checkpoint.
  - 8 h onwards, with fields every 3 minutes and surface fields every step: it stopped at the same step and cell as the run. Around that cell nothing was growing: up to 12 s before the stop the vertical wind within 3 cells stayed under 1.8 m/s, and temperature, density and surface fluxes changed smoothly from step to step.
  - The last three steps with the check switched off (`erf.check_for_nans = 0`) and every field written each step: the first two are clean on both levels. In the third, values that are not numbers fill a wedge of the 1 km level through its full depth. It is 101 cells wide on the nest's north edge, centred near 40.32 N, 106.12 W, and narrows to a point 50 rows inside; the 3 km level stays clean. The cell ERF reported lies inside the wedge (ERF reports one of the bad cells, not necessarily the first).
  - The same three steps with `erf.interpolation_type = FullState`: ERF stops in the second level-1 step after the checkpoint, 10 s of model time before the run did, in a cell 5 rows inside the nest's north edge and one column from the wedge's centre.
- **The terrain there.** At the wedge's centre on the edge, the nest's terrain is 3337 m and the parent's 3 km terrain interpolated to that cell is 3113 m; the nest is 256 to 282 m above the parent cell it lies in. Over the outer three rows of all four edges the nest differs from the parent cell by 65 m rms, from 302 m below to 375 m above, and about a dozen spots differ by 250 m or more. This one ranks seventh: the larger gaps (the largest on the south edge near 36.81 N, 105.51 W) have not failed. So the gap looks necessary for a failure and the weather decides where one starts first. That fits everything above but is not proven.
- **What changed.** `setup/nest_terrain_blend.py` does what WRF does at nest start (`blend_terrain` in `dyn_em/nest_init_utils.F`, called from `med_nest_initial` in `share/mediation_integrate.F`, current master): the outer `spec_bdy_width` rows and columns take the parent's terrain interpolated to the nest, the next `blend_width` rows ramp to the nest's own (its share is 1/6, 2/6, ... 5/6), and the interior keeps the nest's own. Both widths default to 5 in WRF's Registry, and `nest_terrain_blend` here sets 5 and 5. The parent's terrain is interpolated bilinearly from its cell centres. `run/wps_real.slurm` runs the script after geogrid, so metgrid and real.exe build d02 on the blended terrain; it keeps geogrid's file as `geo_em.d02.geogrid.nc` and gives the same result when run again. With `ERF_REAL_ONLY=1` the job now also reruns metgrid if a nest's `met_em` terrain differs from its `geo_em` file, so files made before the blend are not reused.
- **Checked on Borah, on copies of this case's geogrid files.** The parent's latitude and longitude interpolated with the same weights land within 0.00002 degrees of the nest's own, so the interpolation is placed right. The outer 5 rows equal the interpolated parent terrain to 0.0001 m, the interior is unchanged to the last digit (14,360 of 135,720 cells change, by up to 344 m), and a second run writes the same bytes. Node heights (the mean of the four cells around each node) on the nest's outermost ring differ from the parent's node heights interpolated there by 60 m rms and up to 346 m before the blend, and by 20 m rms and up to 85 m after it; the rest is the difference between interpolating cell centres and nodes. At the wedge's centre the edge cell goes from 3337 m to 3113 m. The 1 km terrain at the SAIL sites is unchanged: they lie far inside the blended band.
- **Result (2026-12-20).** The 12-hour window was rerun from WPS on, in a new case folder with the same HRRR files. The WPS job applied the blend (14,360 cells, by up to 344 m) in 5.5 minutes; `wrfinput_d02` holds 3113 m instead of 3337 m at the old failure spot and equals the earlier file from 10 rows in. ERF then ran all 12 hours on one L40S with no invalid values: 10 h 56 min of wall time, about 55 minutes per model hour, with hourly plotfiles and 6-hourly checkpoints.
  - The 3 km level's strongest vertical wind is 7 to 10 m/s from 4 h on.
  - On the 1 km level, below the tenth level, the rms vertical wind is 0.9 to 1.3 m/s from 8 h on in every band of rows from the edge. The outermost row is a little above the interior: 1.22 against 1.04 m/s at 9 h, 1.34 against 1.05 m/s at 10 h.
  - At 9 and 10 h the 1 km level's strongest vertical winds are downdrafts of 16 to 17 m/s in the lowest ten levels at its north edge near 40.32 N, 105.50 W, in the lee of the Front Range under westerlies of 14 to 21 m/s; at 11 h the strongest there is 15 m/s, 7 rows in. A mountain wave is plausible there, but it sits on the nest's edge, so it is worth watching in longer runs.
- **Not known.** Anything past 12 hours, and how the edge behaves in other weather. At about 55 minutes per model hour a whole 84-hour storm needs about 77 hours on one L40S, more than the 48-hour limit of `gpu-l40`: run it as chained jobs from a checkpoint (restarts are exact with this setup) or on 4 GPUs, which has not been tried.

## More GPUs (2026-12-21)

- **What ran.** The same 20 model minutes (200 level-0 steps, 6:00 to 6:20 of the 12-hour window on blended terrain) from the 6-hour checkpoint, on 1, 2 and 4 L40S GPUs of one node, with identical inputs (a 3D plotfile at the end, no checkpoint). The checkpoint was written by the one-GPU run; the 2- and 4-GPU runs read it without trouble.
- **Speed.** Wall time per level-0 step, mean over the 200 steps, and the medians of the three kinds of step:

  | GPUs | Mean | Plain step | Noah-MP step (every 5th) | Radiation step (3 of 200) | Speed-up | Efficiency |
  |---|---|---|---|---|---|---|
  | 1 | 4.91 s | 4.23 s | 6.24 s | 14.6 s | 1.00 | 100 % |
  | 2 | 3.53 s | 3.13 s | 4.37 s | 9.47 s | 1.39 | 69 % |
  | 4 | 2.82 s | 2.61 s | 3.22 s | 5.93 s | 1.74 | 44 % |

  Radiation and Noah-MP gain most from more GPUs; the dynamics step least. A whole 84-hour storm on 4 GPUs would take 40 to 44 hours: 40 at this stretch's pace, 44 at the 12-hour run's average pace scaled by this speed-up. That is under the 48-hour limit, but close, so a long storm is safer as chained restart jobs. On 2 GPUs it would take 50 to 55 hours.
- **Same answer.** At the end of the 20 minutes every field of both levels in the 2- and 4-GPU plotfiles is bit-identical to the one-GPU run's, and so are Noah-MP's land files.
- **Noah-MP's land files and NFS.** The first 2- and 4-GPU tries never reached the first step: writing the start-up land files took 8 minutes for the 3 km level and over 20 for the 1 km level, against 35 s and 89 s on one GPU. Noah-MP writes these files with collective parallel NetCDF, `/bsuscratch` is NFS, and OpenMPI's MPI-IO (`ompio`) locks the whole file around every write on NFS. `run/erf_gpu.slurm` now sets `OMPI_MCA_fs_ufs_lock_algorithm=1` (no locks) for one-node jobs, whose ranks share one NFS client. With it both land files took about a second on 2 and 4 GPUs and came out byte-identical. The same write happens at every 3D plotfile and in every checkpoint, so the 12-hour run on one GPU also spent about 2 minutes per hourly plotfile on it.
- **Restarts on 4 GPUs.** A 4-GPU run from 6:00 wrote checkpoints at 6:03 and 6:06; a second 4-GPU job restarted from the 6:03 one and reached 6:06 with every field of both levels bit-identical, and the same Noah-MP land files.
- **Not known.** Why the speed-up is no better. A guess, not tested: each GPU's share of 11.4 million cells is small, and the halo exchange between GPUs goes through host memory because GPU-aware MPI is off.

## The whole storm (84 hours) as chained jobs

`run/erf_chain.sh` splits a long run into ERF jobs of `ERF_SEGMENT_HOURS` model hours (default 24) on `ERF_GPUS` GPUs (default 4). Each job stops at the end of its segment (`ERF_END` becomes its `stop_datetime`), where ERF writes a checkpoint, and the next job, started only if that one succeeded, restarts from the newest checkpoint (`ERF_RESTART=latest`). For the January 2023 storm, 3 hours before the first SAIL precipitation hour to 3 hours after the last:

```bash
cd ~/erf-borah && git pull
export ERF_SETUP=setup/eastriver
export ERF_CASE=/bsuscratch/$USER/erf/cases/eastriver_ev203_84h
export ERF_START=2023-01-14_18 ERF_END=2023-01-18_06
export ERF_GEOG_DIR=/path/to/WPS_GEOG ERF_WRF_ENV=/path/to/env.sh ERF_PYTHON=/path/to/python
ERF_CHAIN_PREP=1 ERF_EXCLUDE=<node with a faulty GPU, if any> bash run/erf_chain.sh
```

That is an HRRR job (85 hours), a WPS + real.exe job, and four ERF jobs of 24, 24, 24 and 12 model hours, each with a 24-hour wall limit (about 12 to 13 hours expected for 24 model hours on 4 L40S). `ERF_CHAIN_DRYRUN=1` prints the `sbatch` commands without submitting them.

- **If a job fails or runs out of time**, the jobs after it are cancelled. Fix the cause, then resume from the newest checkpoint in `$ERF_CASE/erf` (written every 6 model hours and where each job stopped): `ERF_RESUME_FROM=YYYY-MM-DD_HH bash run/erf_chain.sh`, with that checkpoint's time.
- **Output.** Hourly plotfiles of both levels (about 2.2 GB each), Noah-MP land files (53 MB an hour) and a checkpoint every 6 hours (4.4 GB): about 250 GB for 84 hours, plus about 40 GB of WPS files.
