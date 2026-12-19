#!/usr/bin/env python3
"""Check the East River grids: where they are, whether they hold the ARM SAIL sites, and whether the
WPS, real.exe, ERF and Noah-MP files in this folder still describe the same grids.

    python3 setup/eastriver/domain_check.py                          # the three checks below
    python3 setup/eastriver/domain_check.py --point NAME LAT LON     # one more point (may be repeated)
    python3 setup/eastriver/domain_check.py --geo-em $ERF_CASE/wps   # also compare with geogrid's output

1. Grids. The footprint of every domain in namelist.wps, worked out as WPS does for a Mercator grid on
   WRF's sphere (radius 6,370 km): the reference point is the centre of d01, and a nest starts at the
   south-west corner of parent cell (i_parent_start, j_parent_start). A Mercator grid's true cell size is
   dx * cos(latitude) / cos(truelat1), so the script prints it at the south and north edges.
2. Points. The cell that holds each ARM SAIL facility (and any --point), and its distance from the edges.
   The coordinates are the lat, lon and alt variables of ARM files from 2023-01-15 (gucmetM1.b1,
   gucaosmetS2.a1, gucsebsS3.b1).
3. Files. The grid numbers that must agree across namelist.wps, namelist.input, inputs_eastriver and
   namelist.erf. Change the grid in one file and this says which of the others no longer match. Also the box
   in hrrr_bbox, which HRRR is cropped to: it must hold d01 with at least half a degree to spare.

--geo-em DIR compares the corners and map factors in geo_em.d0N.nc with the numbers from step 1 and prints
the model terrain height at each point. It needs netCDF4 and numpy; the rest needs only the standard library.
Exit status 1 if any check fails.
"""
import math
import os
import re
import sys

R = 6370000.0   # WRF's sphere, m
HERE = os.path.dirname(os.path.abspath(__file__))
SAIL = [("M1", 38.95616, -106.98785, 2886.0), ("S2", 38.89836, -106.94314, 3137.0),
        ("S3", 38.94156, -106.97313, 2857.0)]
fails = []


def check(ok, text):
    print("  %s  %s" % ("ok  " if ok else "FAIL", text))
    if not ok:
        fails.append(text)


def namelist(path):
    """key -> list of values, for the simple 'key = v1, v2,' lines these templates use."""
    out = {}
    for line in open(path):
        line = line.split("!")[0]
        for key, val in re.findall(r"(\w+(?:\(\d+\))?)\s*=\s*([^=]*?)(?=\s+\w+(?:\(\d+\))?\s*=|\s*$)", line):
            vals = []
            for v in val.replace("'", " ").replace('"', " ").replace(",", " ").split():
                try:
                    vals.append(float(v))
                except ValueError:
                    vals.append(v)
            out[key.lower()] = vals
    return out


def erf_inputs(path):
    out = {}
    for line in open(path):
        line = line.split("#")[0]
        if "=" in line:
            key, val = line.split("=", 1)
            out[key.strip()] = val.replace('"', " ").split()
    return out


class Mercator:
    def __init__(self, truelat, lon0):
        self.k = R * math.cos(math.radians(truelat))
        self.lon0 = lon0

    def xy(self, lat, lon):
        return (self.k * math.radians(lon - self.lon0),
                self.k * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))

    def latlon(self, x, y):
        return (math.degrees(2 * math.atan(math.exp(y / self.k)) - math.pi / 2),
                self.lon0 + math.degrees(x / self.k))

    def mapfac(self, lat):
        return self.k / (R * math.cos(math.radians(lat)))


def domains(wps):
    """One dict per domain: cells, cell size, and the projected coordinates of its south-west corner."""
    if wps["map_proj"][0] != "mercator":
        raise SystemExit("this script handles map_proj = 'mercator' only (found %s)" % wps["map_proj"][0])
    proj = Mercator(wps["truelat1"][0], wps["stand_lon"][0])
    n = int(wps["max_dom"][0])
    doms = []
    for d in range(n):
        nx, ny = int(wps["e_we"][d]) - 1, int(wps["e_sn"][d]) - 1
        if d == 0:
            dx = wps["dx"][0]
            xr, yr = proj.xy(wps["ref_lat"][0], wps["ref_lon"][0])
            x0, y0, parent = xr - nx * dx / 2.0, yr - ny * wps["dy"][0] / 2.0, None
        else:
            parent = doms[int(wps["parent_id"][d]) - 1]
            ratio = int(wps["parent_grid_ratio"][d])
            dx = parent["dx"] / ratio
            x0 = parent["x0"] + (wps["i_parent_start"][d] - 1) * parent["dx"]
            y0 = parent["y0"] + (wps["j_parent_start"][d] - 1) * parent["dx"]
        doms.append(dict(name="d%02d" % (d + 1), nx=nx, ny=ny, dx=dx, x0=x0, y0=y0, parent=parent,
                         ratio=1 if d == 0 else ratio))
    return proj, doms


def report_grids(proj, doms):
    print("1. Grids (Mercator, true at %.3f N)" % math.degrees(math.acos(proj.k / R)))
    for d in doms:
        x1, y1 = d["x0"] + d["nx"] * d["dx"], d["y0"] + d["ny"] * d["dx"]
        lat_s, lon_w = proj.latlon(d["x0"], d["y0"])
        lat_n, lon_e = proj.latlon(x1, y1)
        lat_c, lon_c = proj.latlon((d["x0"] + x1) / 2, (d["y0"] + y1) / 2)
        d.update(lat_s=lat_s, lat_n=lat_n, lon_w=lon_w, lon_e=lon_e)
        print("  %s  %d x %d cells of %g m (%g x %g km)" % (d["name"], d["nx"], d["ny"], d["dx"],
              d["nx"] * d["dx"] / 1000, d["ny"] * d["dx"] / 1000))
        print("       latitude %.4f to %.4f, longitude %.4f to %.4f, centre %.4f, %.4f"
              % (lat_s, lat_n, lon_w, lon_e, lat_c, lon_c))
        print("       true cell size %.1f m at the south edge, %.1f m at the north edge (map factor %.4f to %.4f)"
              % (d["dx"] / proj.mapfac(lat_s), d["dx"] / proj.mapfac(lat_n), proj.mapfac(lat_s), proj.mapfac(lat_n)))
        if d["parent"]:
            p = d["parent"]
            w, s = (d["x0"] - p["x0"]) / p["dx"], (d["y0"] - p["y0"]) / p["dx"]
            e, n = p["nx"] - w - d["nx"] / d["ratio"], p["ny"] - s - d["ny"] / d["ratio"]
            print("       parent cells between its edges and %s's: west %g, east %g, south %g, north %g"
                  % (p["name"], w, e, s, n))
            check(d["nx"] % d["ratio"] == 0 and d["ny"] % d["ratio"] == 0,
                  "%s: (e_we - 1) and (e_sn - 1) are multiples of parent_grid_ratio %d" % (d["name"], d["ratio"]))
            check(min(w, e, s, n) >= 10, "%s: at least 10 parent cells from every edge of %s" % (d["name"], p["name"]))


def report_points(proj, doms, points):
    print("2. Points")
    cells = {}
    for name, lat, lon, alt in points:
        x, y = proj.xy(lat, lon)
        print("  %s  latitude %.5f, longitude %.5f%s" % (name, lat, lon, "" if alt is None else ", %g m" % alt))
        for d in doms:
            fi, fj = (x - d["x0"]) / d["dx"], (y - d["y0"]) / d["dx"]
            inside = 0 <= fi < d["nx"] and 0 <= fj < d["ny"]
            edge = min(fi, d["nx"] - fi, fj, d["ny"] - fj)
            if inside:
                cells[(name, d["name"])] = (int(fi), int(fj))
                print("       %s cell (%d, %d); cells from the edges: west %.1f, east %.1f, south %.1f, north %.1f"
                      % (d["name"], int(fi) + 1, int(fj) + 1, fi, d["nx"] - fi, fj, d["ny"] - fj))
            check(inside and edge >= 10, "%s is inside %s and at least 10 cells from its edge" % (name, d["name"]))
    return cells


def report_files(wps, doms):
    print("3. Files in %s" % HERE)
    n = len(doms)
    real = namelist(os.path.join(HERE, "namelist.input"))
    for key in ("e_we", "e_sn", "i_parent_start", "j_parent_start", "parent_grid_ratio"):
        check(real[key][:n] == wps[key][:n], "namelist.input %s = namelist.wps %s" % (key, key))
    check(int(real["max_dom"][0]) == n, "namelist.input max_dom = %d" % n)
    check(real["dx"][:n] == [d["dx"] for d in doms], "namelist.input dx = %s" % ", ".join("%g" % d["dx"] for d in doms))
    check(len(set(real["e_vert"][:n])) == 1, "namelist.input e_vert is the same on every domain")
    erf = erf_inputs(os.path.join(HERE, "inputs_eastriver"))
    d0 = doms[0]
    ncell = [int(v) for v in erf["amr.n_cell"]]
    check(ncell == [d0["nx"], d0["ny"], int(real["e_vert"][0]) - 1],
          "inputs_eastriver amr.n_cell = %d %d %d (e_we - 1, e_sn - 1, e_vert - 1)" % (d0["nx"], d0["ny"], real["e_vert"][0] - 1))
    ext = [float(v) for v in erf["geometry.prob_extent"]]
    check(ext[:2] == [d0["nx"] * d0["dx"], d0["ny"] * d0["dx"]],
          "inputs_eastriver geometry.prob_extent = %g %g in x and y" % (d0["nx"] * d0["dx"], d0["ny"] * d0["dx"]))
    check(int(erf["amr.max_level"][0]) == n - 1, "inputs_eastriver amr.max_level = %d" % (n - 1))
    ratios = [int(v) for v in erf["amr.ref_ratio_vect"]]
    names = erf["erf.refinement_indicators"]
    step = float(erf["erf.fixed_dt"][0])
    for lev, d in enumerate(doms[1:], 1):
        check(ratios[3 * (lev - 1):3 * lev] == [d["ratio"], d["ratio"], 1],
              "inputs_eastriver amr.ref_ratio_vect, level %d = %d %d 1" % (lev, d["ratio"], d["ratio"]))
        box = "erf.%s." % names[lev - 1]
        lo, hi = [float(v) for v in erf[box + "in_box_lo"]], [float(v) for v in erf[box + "in_box_hi"]]
        want_lo = [d["x0"] - d0["x0"], d["y0"] - d0["y0"]]
        want_hi = [want_lo[0] + d["nx"] * d["dx"], want_lo[1] + d["ny"] * d["dx"]]
        check(max(abs(a - b) for a, b in zip(lo[:2] + hi[:2], want_lo + want_hi)) < 1e-6 * d["dx"],
              "inputs_eastriver %sin_box = %g %g to %g %g m (the %s footprint)" % ((box,) + tuple(want_lo + want_hi) + (d["name"],)))
        check(int(erf[box + "max_level"][0]) == lev, "inputs_eastriver %smax_level = %d" % (box, lev))
        check(erf.get("erf.nc_init_file_%d" % lev) == ["wrfinput_%s" % d["name"]],
              "inputs_eastriver erf.nc_init_file_%d = wrfinput_%s" % (lev, d["name"]))
        sub = int(erf["erf.dt_ref_ratio"][0])
        step /= sub
        print("        time step on level %d: %g s for %g m cells" % (lev, step, d["dx"]))
    check(int(erf["erf.real_width"][0]) == int(real["spec_bdy_width"][0]), "erf.real_width = namelist.input spec_bdy_width")
    for key in ("erf.pbl_type", "erf.les_type"):
        check(len(erf[key]) == n, "inputs_eastriver %s has one entry per level" % key)
    nml = open(os.path.join(HERE, "namelist.erf")).read()
    got = re.findall(r'ERF_SETUP_FILE_(\d+)\s*=\s*"([^"]+)"', nml)
    check(got == [("%02d" % (i + 1), "wrfinput_%s" % d["name"]) for i, d in enumerate(doms)],
          "namelist.erf names wrfinput_d01 to wrfinput_d%02d, one per level" % n)
    # The HRRR crop keeps the HRRR points inside this latitude-longitude box. metgrid interpolates from them,
    # so d01 needs room on every side: half a degree is 14 or more of HRRR's 3 km cells.
    rows = [l.split() for l in open(os.path.join(HERE, "hrrr_bbox")) if l.strip() and not l.lstrip().startswith("#")]
    la0, lo0, la1, lo1 = [float(v) for v in rows[0]]
    d = doms[0]
    room = (d["lat_s"] - la0, la1 - d["lat_n"], d["lon_w"] - lo0, lo1 - d["lon_e"])
    print("        hrrr_bbox beyond d01: south %.2f, north %.2f, west %.2f, east %.2f degrees" % room)
    check(min(room) >= 0.5, "hrrr_bbox holds d01 with at least 0.5 degrees on every side")


def report_geo_em(folder, proj, doms, points, cells):
    try:
        import netCDF4
        import numpy as np
    except ImportError:
        raise SystemExit("--geo-em needs netCDF4 and numpy (e.g. the python in ERF_PYTHON)")
    print("4. geogrid output in %s" % folder)
    for d in doms:
        path = os.path.join(folder, "geo_em.%s.nc" % d["name"])
        if not os.path.exists(path):
            check(False, "%s exists" % path)
            continue
        nc = netCDF4.Dataset(path)
        # corner_lats/corner_lons: entries 13-16 are the unstaggered corners (SW, NW, NE, SE)
        clat, clon = nc.corner_lats[12:16], nc.corner_lons[12:16]
        want_lat = [d["lat_s"], d["lat_n"], d["lat_n"], d["lat_s"]]
        want_lon = [d["lon_w"], d["lon_w"], d["lon_e"], d["lon_e"]]
        err = max(max(abs(a - b) for a, b in zip(clat, want_lat)), max(abs(a - b) for a, b in zip(clon, want_lon)))
        check(err < 1e-3, "%s corners match to %.5f degrees (limit 0.001)" % (d["name"], err))
        m = nc["MAPFAC_M"][0]
        lo, hi = proj.mapfac(proj.latlon(0, d["y0"] + d["dx"] / 2)[0]), proj.mapfac(proj.latlon(0, d["y0"] + (d["ny"] - 0.5) * d["dx"])[0])
        check(abs(float(m.min()) - lo) < 1e-4 and abs(float(m.max()) - hi) < 1e-4,
              "%s MAPFAC_M runs from %.4f to %.4f (expected %.4f to %.4f)" % (d["name"], m.min(), m.max(), lo, hi))
        hgt = nc["HGT_M"][0]
        print("        %s terrain %.0f to %.0f m" % (d["name"], hgt.min(), hgt.max()))
        for name, lat, lon, alt in points:
            if (name, d["name"]) in cells:
                i, j = cells[(name, d["name"])]
                near = math.hypot(float(nc["XLAT_M"][0, j, i]) - lat, (float(nc["XLONG_M"][0, j, i]) - lon) * math.cos(math.radians(lat)))
                check(near * 111.2e3 < d["dx"], "%s: the centre of %s cell (%d, %d) is %.0f m from the point"
                      % (name, d["name"], i + 1, j + 1, near * 111.2e3))
                print("        %s: model terrain %.0f m%s" % (name, hgt[j, i], "" if alt is None else ", site %.0f m" % alt))
        nc.close()


def main():
    args = sys.argv[1:]
    points, geo = [(n, la, lo, al) for n, la, lo, al in SAIL], None
    while args:
        a = args.pop(0)
        if a == "--point" and len(args) >= 3:
            points.append((args.pop(0), float(args.pop(0)), float(args.pop(0)), None))
        elif a == "--geo-em" and args:
            geo = args.pop(0)
        else:
            raise SystemExit(__doc__)
    wps = namelist(os.path.join(HERE, "namelist.wps"))
    proj, doms = domains(wps)
    report_grids(proj, doms)
    cells = report_points(proj, doms, points)
    report_files(wps, doms)
    if geo:
        report_geo_em(geo, proj, doms, points, cells)
    print("%d check(s) failed" % len(fails) if fails else "all checks passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
