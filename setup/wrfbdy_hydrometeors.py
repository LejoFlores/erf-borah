#!/usr/bin/env python3
"""Put HRRR's cloud water, rain, ice, snow and graupel into wrfbdy_d01's lateral boundaries.

    python setup/wrfbdy_hydrometeors.py wrfbdy_d01 wrfinput_d01 'wrfinput_d01.*'

WRF's real.exe (checked 4.3.3 to 4.7.1) fills only QVAPOR in wrfbdy: QCLOUD, QRAIN, QICE, QSNOW and
QGRAUP are written but stay zero, even with have_bcs_moist and hydrometeors in the met_em files. ERF reads
them (erf.use_wrf_bdy_qc_qi), so without this step no cloud or precipitation enters through the boundaries.

real.exe with all_ic_times = .true. writes the hydrometeors on the model grid at every boundary time: the
start time in wrfinput_d01, with no date in its name, and each later time in wrfinput_d01.<date>
(main/real_em.F, 4.3.3 and 4.7.1). Both kinds are needed. A file is matched to a boundary time by the time
it holds, not by its name.

real.exe couples moisture as q * (c1h * (mu + mub) + c2h) for QVAPOR; the same factor applies to every
moisture species, so it is taken from wrfbdy's own QVAPOR values (coupled QV / qv at each boundary point).
Tendencies (_BT*) are the coupled change from a record's time to its next boundary time, over the seconds
between the two as wrfbdy gives them, as real.exe computes them for QVAPOR. A record's value plus its tendency
over that time is then the next record's value, to rounding.

wrfbdy is changed in place, and only once a wrfinput file has been found for every time it needs. A copy of
the original is kept as <wrfbdy>.qv_only. Running it again on a filled wrfbdy gives the same values.
"""
import datetime, glob, os, shutil, sys
import numpy as np
import netCDF4

SPECIES = ["QCLOUD", "QRAIN", "QICE", "QSNOW", "QGRAUP"]
SIDES = ("BXS", "BXE", "BYS", "BYE")


def edges(a, w):
    """Boundary strips of a (k, j, i) field, in wrfbdy's (bdy_width, k, along-edge) layout."""
    ny, nx = a.shape[1:]
    return {"BXS": np.stack([a[:, :, i] for i in range(w)]),
            "BXE": np.stack([a[:, :, nx - 1 - i] for i in range(w)]),
            "BYS": np.stack([a[:, j, :] for j in range(w)]),
            "BYE": np.stack([a[:, ny - 1 - j, :] for j in range(w)])}


def opened(path, mode="r"):
    d = netCDF4.Dataset(path, mode)
    d.set_auto_mask(False)                       # plain arrays: WRF files have no missing values
    return d


def chars(row):
    return b"".join(row).decode()


def seconds(a, b):
    f = "%Y-%m-%d_%H:%M:%S"
    return (datetime.datetime.strptime(b, f) - datetime.datetime.strptime(a, f)).total_seconds()


def main(bdyfile, patterns):
    inputs = []
    for p in patterns:
        found = sorted(glob.glob(p))
        if p.endswith(".*") and os.path.isfile(p[:-2]):
            found.insert(0, p[:-2])              # wrfinput_d01 itself: the start time's file has no date
        inputs += [f for f in found if f not in inputs]
    if not inputs:
        sys.exit(f"no files match {' '.join(patterns)}: run real.exe with all_ic_times = .true.")
    byname, grid = {}, {}
    for f in inputs:
        with opened(f) as d:
            byname.setdefault(chars(d["Times"][0]), f)
            grid[f] = d["QVAPOR"].shape[1:]
    have = sorted(byname)

    # wrfbdy record n holds the values at times[n] and the tendency from there to nexts[n]
    with opened(bdyfile) as bdy:
        times = [chars(t) for t in bdy["Times"][:]]
        if not times:
            sys.exit(f"{bdyfile} holds no boundary times: did real.exe get at least two times?")
        nextvar = [v for v in bdy.variables if v.startswith("md___nextbdytime")]
        if nextvar:
            nexts = [chars(t) for t in bdy[nextvar[0]][:]]
        else:                                    # no next-time record: the following record, then the first later file
            nexts = times[1:] + ([t for t in have if t > times[-1]] or ["the time after " + times[-1]])[:1]
        shape = tuple(bdy.dimensions[k].size for k in ("bottom_top", "south_north", "west_east"))
    missing = [t for t in sorted(set(times + nexts)) if t not in byname]
    if missing:
        sys.exit(f"{bdyfile} holds {len(times)} boundary times, {times[0]} to {times[-1]}. Each needs a wrfinput "
                 f"file at its own time and at its next boundary time, and none of the {len(inputs)} files read "
                 f"({have[0]} to {have[-1]}) holds {', '.join(missing)}. real.exe writes the start time to "
                 f"wrfinput_d01, with no date in its name, and later times to wrfinput_d01.<date>: give both. "
                 f"{bdyfile} was not changed.")
    other = [f"{byname[t]} {grid[byname[t]]}" for t in sorted(set(times + nexts)) if grid[byname[t]] != shape]
    if other:
        sys.exit(f"{bdyfile} is on a {shape} grid (levels, south-north, west-east) but {', '.join(other[:3])} "
                 f"{'is' if len(other) == 1 else 'are'} not: left from another run? {bdyfile} was not changed.")
    dts = [seconds(t, tn) for t, tn in zip(times, nexts)]
    if min(dts) <= 0:
        n = dts.index(min(dts))
        sys.exit(f"{bdyfile}: the next boundary time of {times[n]} is {nexts[n]}, which is not later. Not changed.")

    if not os.path.exists(bdyfile + ".qv_only"):
        shutil.copy2(bdyfile, bdyfile + ".qv_only")
    bdy = opened(bdyfile, "r+")
    w = bdy.dimensions["bdy_width"].size
    for n, (t, tnext, dt) in enumerate(zip(times, nexts, dts)):
        coupled = {}
        for when, f in (("now", byname[t]), ("next", byname[tnext])):
            with opened(f) as d:
                qv = edges(d["QVAPOR"][0].astype("f8"), w)
                for s in SPECIES:
                    if s in d.variables:
                        q = edges(d[s][0].astype("f8"), w)
                        coupled[when, s] = {}
                        for side in q:
                            # coupling factor from wrfbdy's coupled QVAPOR at that time: this record's value, the
                            # next record's value, or after the last record this one's value plus its tendency
                            if when == "now":
                                qvc = bdy[f"QVAPOR_{side}"][n].astype("f8")
                            elif n + 1 < len(times) and times[n + 1] == tnext:
                                qvc = bdy[f"QVAPOR_{side}"][n + 1].astype("f8")
                            else:
                                qvc = bdy[f"QVAPOR_{side}"][n].astype("f8") + dt * bdy[f"QVAPOR_BT{side[1:]}"][n].astype("f8")
                            out = qvc / np.maximum(qv[side], 1e-12) * q[side]
                            if not np.isfinite(out).all():
                                sys.exit(f"{f}: {s} along {side} at {t if when == 'now' else tnext} is not finite")
                            coupled[when, s][side] = out
        for s in SPECIES:
            if ("now", s) not in coupled or ("next", s) not in coupled:
                continue
            for side in SIDES:
                if f"{s}_{side}" not in bdy.variables:
                    continue
                bdy[f"{s}_{side}"][n] = coupled["now", s][side]
                bdy[f"{s}_BT{side[1:]}"][n] = (coupled["next", s][side] - coupled["now", s][side]) / dt
    for s in SPECIES:
        if f"{s}_BXS" in bdy.variables:
            print(f"{s}: max coupled boundary value {max(float(bdy[f'{s}_{x}'][:].max()) for x in SIDES):.3g}")
    bdy.close()
    print(f"filled {len(times)} boundary times, {times[0]} to {times[-1]}, in {bdyfile} from "
          f"{len(set(times + nexts))} wrfinput files (start time from {byname[times[0]]})")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:])
