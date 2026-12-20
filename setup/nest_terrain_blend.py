#!/usr/bin/env python3
"""Blend each nest's terrain into its parent's near the nest edge, the way WRF does, before metgrid.

Usage:
  nest_terrain_blend.py WPS_DIR SPEC_WIDTH BLEND_WIDTH     blend HGT_M in WPS_DIR/geo_em.d02.nc, d03, ...
  nest_terrain_blend.py --check-met WPS_DIR                 exit 1 if a nest's met_em HGT_M differs from its geo_em

Why. geogrid gives a nest its own terrain from the 1 km (or finer) data right up to its edge, so along the edge it
can sit hundreds of metres above or below the parent's. ERF fills the nest's edge from the parent level, so the
fine cells next to the edge and the ghost cells beside them describe different terrain. On the East River grid a
run blew up from such a spot on the nest's north edge after 8.4 model hours (setup/eastriver/README.md).

WRF never runs a nest that way. When a nest starts from its own input file it calls blend_terrain
(dyn_em/nest_init_utils.F, from med_nest_initial in share/mediation_integrate.F): the outer spec_bdy_width
rows and columns take the parent's terrain interpolated to the nest, the next blend_width rows ramp from it to the
nest's own (the nest's share is n / (blend_width + 1) in the n-th of them), and the interior keeps the nest's own.
Both widths are 5 by default (Registry.EM_COMMON). ERF has no such step, so this script applies the same weights to
HGT_M in geo_em.d0N.nc; metgrid copies it to met_em and real.exe builds the nest's columns on it.

The parent's terrain is interpolated bilinearly from its cell centres. Nests are done in order, so a nest inside
a nest is blended against its parent's blended terrain. The first run keeps geogrid's file as
geo_em.d0N.geogrid.nc and later runs start from that copy, so the script can run again with the same result. A
geo_em file that geogrid writes anew is copied again. Needs numpy and netCDF4.
"""
import os
import shutil
import sys

import numpy as np
import netCDF4

ATTR = "NEST_TERRAIN_BLEND"


def attr(ds, name, default=None):
    """Global attribute by name, ignoring case (WPS writes some in lower case)."""
    for k in ds.ncattrs():
        if k.lower() == name.lower():
            return ds.getncattr(k)
    return default


def nest_files(wps):
    out = []
    for n in range(2, 10):
        f = os.path.join(wps, "geo_em.d%02d.nc" % n)
        if not os.path.exists(f):
            break
        out.append((n, f))
    return out


def parent_on_nest(hp, ip0, jp0, r, ny, nx):
    """Parent cell-centre field hp (ny_p, nx_p) interpolated bilinearly to the nest's cell centres.
    The nest's lower-left corner is the lower-left corner of parent cell (ip0, jp0), 1-based."""
    # Position of each nest cell centre in parent cell-centre index space (0-based)
    x = (ip0 - 1) + (np.arange(nx) + 0.5) / r - 0.5
    y = (jp0 - 1) + (np.arange(ny) + 0.5) / r - 0.5
    nyp, nxp = hp.shape
    if x.min() < 0 or y.min() < 0 or x.max() > nxp - 1 or y.max() > nyp - 1:
        sys.exit("nest_terrain_blend: nest reaches the parent's outermost half cell; cannot interpolate there")
    i0 = np.minimum(np.floor(x).astype(int), nxp - 2); fx = x - i0
    j0 = np.minimum(np.floor(y).astype(int), nyp - 2); fy = y - j0
    h00 = hp[np.ix_(j0, i0)]; h01 = hp[np.ix_(j0, i0 + 1)]
    h10 = hp[np.ix_(j0 + 1, i0)]; h11 = hp[np.ix_(j0 + 1, i0 + 1)]
    fx = fx[None, :]; fy = fy[:, None]
    return (1 - fy) * ((1 - fx) * h00 + fx * h01) + fy * ((1 - fx) * h10 + fx * h11)


def fine_weight(ny, nx, spec, blend):
    """WRF blend_terrain's share of the nest's own terrain in each cell."""
    i = np.arange(1, nx + 1)[None, :]; j = np.arange(1, ny + 1)[:, None]
    d = np.minimum(np.minimum(i, nx + 1 - i), np.minimum(j, ny + 1 - j))   # 1 = outermost row or column
    w = np.ones((ny, nx))
    ramp = (d > spec) & (d <= spec + blend)
    w[ramp] = (d - spec)[ramp] / (blend + 1.0)
    w[d <= spec] = 0.0
    return w


def blend(wps, spec, blend_w):
    files = nest_files(wps)
    if not files:
        print("nest_terrain_blend: no nests in %s, nothing to do" % wps)
        return
    tag = "spec_bdy_width=%d blend_width=%d" % (spec, blend_w)
    blended = {1: None}   # domain -> blended HGT_M (None: read the file)
    for n, f in files:
        orig = f[:-3] + ".geogrid.nc"
        with netCDF4.Dataset(f) as ds:
            done = attr(ds, ATTR)
        if done is None:
            shutil.copy2(f, orig)          # fresh from geogrid (or never blended): keep it
        elif not os.path.exists(orig):
            sys.exit("nest_terrain_blend: %s is marked blended but %s is missing; rerun geogrid" % (f, orig))
        with netCDF4.Dataset(orig) as ds:
            h = np.asarray(ds["HGT_M"][0], dtype=np.float64)
            pid = int(attr(ds, "parent_id", n - 1))
            ip0 = int(attr(ds, "i_parent_start")); jp0 = int(attr(ds, "j_parent_start"))
            r = int(attr(ds, "parent_grid_ratio"))
        if blended.get(pid) is not None:
            hp = blended[pid]
        else:
            with netCDF4.Dataset(os.path.join(wps, "geo_em.d%02d.nc" % pid)) as ds:
                hp = np.asarray(ds["HGT_M"][0], dtype=np.float64)
        ny, nx = h.shape
        hpar = parent_on_nest(hp, ip0, jp0, r, ny, nx)
        w = fine_weight(ny, nx, spec, blend_w)
        hb = w * h + (1 - w) * hpar
        edge = w < 1
        gap = h[w == 0] - hpar[w == 0]
        print("d%02d: %s (parent d%02d, ratio %d). Outer %d rows: own terrain minus parent's %+.0f to %+.0f m "
              "(rms %.0f) before, 0 after. %d of %d cells change, by up to %.0f m; the interior is unchanged."
              % (n, tag, pid, r, spec, gap.min(), gap.max(), np.sqrt((gap ** 2).mean()),
                 int(edge.sum()), h.size, np.abs(hb - h).max()))
        with netCDF4.Dataset(f, "r+") as ds:
            ds["HGT_M"][0] = hb.astype(ds["HGT_M"].dtype)
            ds.setncattr(ATTR, tag + " (erf-borah setup/nest_terrain_blend.py)")
        blended[n] = hb


def check_met(wps):
    bad = 0
    for n, f in nest_files(wps):
        with netCDF4.Dataset(f) as ds:
            h = np.asarray(ds["HGT_M"][0])
        mets = sorted(x for x in os.listdir(wps) if x.startswith("met_em.d%02d." % n))
        for m in mets:
            with netCDF4.Dataset(os.path.join(wps, m)) as ds:
                if not np.array_equal(np.asarray(ds["HGT_M"][0]), h):
                    print("nest_terrain_blend: %s terrain differs from %s" % (m, os.path.basename(f)))
                    bad += 1
    return bad


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) == 2 and a[0] == "--check-met":
        sys.exit(1 if check_met(a[1]) else 0)
    if len(a) != 3:
        sys.exit(__doc__)
    spec, bw = int(a[1]), int(a[2])
    if spec < 1 or bw < 0:
        sys.exit("nest_terrain_blend: SPEC_WIDTH must be at least 1 and BLEND_WIDTH at least 0")
    blend(a[0], spec, bw)
