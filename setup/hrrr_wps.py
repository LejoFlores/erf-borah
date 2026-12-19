#!/usr/bin/env python3
"""Fetch HRRR GRIB2 for WPS (ungrib with the Vtable that setup/hrrr_vtable.py writes) from the AWS archive.

Same source and lead as the SCHNAPS forcing (setup/hrrr_forcing.py in schnaps-borah): each valid hour
comes from the forecast of length --lead (default 6 h) started --lead hours earlier, falling back to a
longer lead when a file is missing. Only the GRIB records ungrib needs are downloaded (HTTP byte
ranges from the .idx files), so each hour is one small GRIB2 file:
  native (hybrid) levels from wrfnat: HGT PRES TMP SPFH UGRD VGRD + cloud water, cloud ice, RWMR SNMR GRLE
  surface fields from wrfnat; soil temperature and moisture from wrfprs (wrfnat has none in 2015).
Records are picked by their name in the index, and three names are not always the same: sea-level pressure is
PRMSL in the 2015 files and MSLMA in 2021-23, cloud ice is CICE or CIMIXR, and cloud water is CLMR in most
hours and CLWMR in others (the same GRIB2 record, 0-1-22 on hybrid levels, indexed by another wgrib2). Every
name is taken, and an hour whose index lacks one of the fields stops the fetch instead of being written
without it: ungrib, metgrid and real.exe would run on such a file and nothing later would say so.
Optionally crops each file with wgrib2 -small_grib to --bbox to save space.

  python3 hrrr_wps.py --start 2015-12-18T00 --end 2015-12-23T00 --out $ERF_CASE/hrrr \
      [--lead 6] [--bbox 42.7 -117.6 44.7 -114.8] [--workers 4] [--resume]

--workers fetches that many hours at once. --resume skips an hour that already has its file, so a fetch that
was cut short carries on where it stopped; a file appears under its final name only once it is complete
(downloaded and, with --bbox, cropped). On Borah, run/hrrr_fetch.slurm runs this in a job on a compute node.
"""
import argparse, concurrent.futures, datetime as dt, glob, os, re, shutil, subprocess, sys, time
import urllib.error, urllib.request

BASE = "https://noaa-hrrr-bdp-pds.s3.amazonaws.com"
# What each valid hour must hold on the hybrid levels: (what it is, every name the index has used for it).
# A name that is missing here is a field left out of every file where the index uses it, so add names, never
# replace them. CLWMR is the index name of cloud water in, for example, 14 of the 241 hours from
# 23 December 2021 to 1 January 2022.
HYBRID = [("height", "HGT"), ("pressure", "PRES"), ("temperature", "TMP"), ("specific humidity", "SPFH"),
          ("u wind", "UGRD"), ("v wind", "VGRD"), ("cloud water", "CLMR", "CLWMR"),
          ("cloud ice", "CICE", "CIMIXR"), ("rain", "RWMR"), ("snow", "SNMR"), ("graupel", "GRLE")]
HYB = r":(%s):\d+ hybrid level:"
# Single-level records an hour must hold: (what it is, the pattern that picks it)
SINGLE = [("2 m temperature and humidity", r":(TMP|SPFH):2 m above ground:", 2),
          ("10 m wind", r":(UGRD|VGRD):10 m above ground:", 2),
          ("surface pressure, height, temperature, snow depth, land mask and sea ice",
           r":(PRES|HGT|TMP|SNOD|LAND|ICEC):surface:", 6),
          ("sea-level pressure (PRMSL or MSLMA)", r":(PRMSL|MSLMA):mean sea level:", 1),
          ("snow water equivalent (WEASD)", r":WEASD:surface:(anl|\d+ hour fcst):", 1)]
SOIL = [("soil temperature", r":TSOIL:[\d.]+-[\d.]+ m below ground:"),
        ("soil moisture", r":SOILW:[\d.]+-[\d.]+ m below ground:")]
NAT = [HYB % "|".join(n for g in HYBRID for n in g[1:])] + [pat for _, pat, _ in SINGLE]
PRS = [pat for _, pat in SOIL] + [r":CNWAT:surface:"]      # canopy water is not in the 2015 files


def get(url, rng=None, tries=4):
    """One file or byte range. A missing file (404, or 403 on some buckets) is raised at once so that the caller
    can try a longer lead; anything else (a dropped connection, a busy server) is retried a few times first."""
    req = urllib.request.Request(url, headers={"Range": f"bytes={rng[0]}-{rng[1]}"} if rng else {})
    for k in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404) or k == tries - 1:
                raise
        except OSError:                      # URLError, timeouts and resets are all OSError
            if k == tries - 1:
                raise
        time.sleep(5 * 2 ** k)


def ranges(idx_text, patterns):
    lines = [l for l in idx_text.splitlines() if l]
    offs = [int(l.split(":")[1]) for l in lines]
    out = []
    for i, l in enumerate(lines):
        if any(re.search(p, ":" + l.split(":", 2)[2]) for p in patterns):
            end = offs[i + 1] - 1 if i + 1 < len(lines) else ""
            out.append((offs[i], end))
    return out


def merge(rngs):
    """Join byte ranges that touch, so that neighbouring records come in one request. The bytes fetched, and
    their order, are the same; an hour needs about 110 requests instead of about 580."""
    out = []
    for a, b in rngs:
        if out and out[-1][1] != "" and a == out[-1][1] + 1:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def lacking(kind, idx_text):
    """What the records picked from one index (kind wrfnat or wrfprs) lack; an empty list for a complete hour."""
    recs = [":" + l.split(":", 2)[2] for l in idx_text.splitlines() if l]
    count = lambda pat: sum(1 for r in recs if re.search(pat, r))
    out = []
    if kind == "wrfnat":
        nlev = count(HYB % "TMP")
        for what, *names in HYBRID:
            n = count(HYB % "|".join(names))
            if n < nlev or not n:
                out.append("%s (%s): %d records on hybrid levels where temperature has %d"
                           % (what, " or ".join(names), n, nlev))
        out += ["%s: %d of %d records" % (what, count(pat), need) for what, pat, need in SINGLE if count(pat) < need]
        if out:
            seen = sorted({m.group(1) for r in recs for m in [re.search(r":([^:]+):\d+ hybrid level:", r)] if m})
            out.append("names on hybrid levels in this index: " + " ".join(seen))
            out.append("if a field is there under a new name, add the name to HYBRID in setup/hrrr_wps.py")
    else:
        n = [count(pat) for _, pat in SOIL]
        if min(n) == 0 or n[0] != n[1]:
            out.append("soil temperature and moisture: %d and %d records" % tuple(n))
    return out


def fetch_hour(valid, lead, out, max_lead=18):
    """Write the records of one valid hour to <dest>.part and return (dest, lead used, number of records)."""
    for L in range(lead, max_lead + 1):
        init = valid - dt.timedelta(hours=L)
        stem = f"{BASE}/hrrr.{init:%Y%m%d}/conus/hrrr.t{init:%H}z"
        dest = os.path.join(out, f"hrrr.{valid:%Y%m%d%H}.f{L:02d}.grib2")
        try:
            todo = []
            for kind, pats in (("wrfnat", NAT), ("wrfprs", PRS)):
                url = f"{stem}.{kind}f{L:02d}.grib2"
                idx = get(url + ".idx").decode()
                gaps = lacking(kind, idx)
                if gaps:                     # stop here: a file without the field would look like any other
                    raise SystemExit(f"{valid:%Y-%m-%d %H}Z: {url}.idx lacks records this fetch needs, so nothing "
                                     f"was written for this hour:\n  " + "\n  ".join(gaps))
                todo.append((url, ranges(idx, pats)))
            with open(dest + ".part", "wb") as f:
                for url, rngs in todo:
                    for rng in merge(rngs):
                        f.write(get(url, rng))
            return dest, L, sum(len(rngs) for _, rngs in todo)
        except urllib.error.HTTPError as e:
            if e.code not in (403, 404):
                raise
            if os.path.exists(dest + ".part"):
                os.remove(dest + ".part")
            print(f"  {valid:%Y-%m-%d %H}Z lead {L}: {e.code}, trying a longer lead", file=sys.stderr)
    raise SystemExit(f"{valid:%Y-%m-%d %H}Z: no HRRR forecast in the archive at leads {lead} to {max_lead} h")
    raise RuntimeError(f"no HRRR file for {valid}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--start", required=True); p.add_argument("--end", required=True)
    p.add_argument("--out", required=True); p.add_argument("--lead", type=int, default=6)
    p.add_argument("--bbox", type=float, nargs=4, metavar=("LAT0", "LON0", "LAT1", "LON1"))
    p.add_argument("--workers", type=int, default=1, help="hours fetched at once")
    p.add_argument("--resume", action="store_true", help="skip an hour that already has its file in --out")
    a = p.parse_args()
    os.makedirs(a.out, exist_ok=True)
    t, end = dt.datetime.fromisoformat(a.start), dt.datetime.fromisoformat(a.end)
    wg = shutil.which("wgrib2") if a.bbox else None
    if a.bbox and not wg:
        print("wgrib2 not found: keeping full CONUS records (about 0.5 GB per hour)", file=sys.stderr)

    def one(t):
        have = sorted(glob.glob(os.path.join(a.out, f"hrrr.{t:%Y%m%d%H}.f[0-9][0-9].grib2")))
        if a.resume and have:
            return f"{t:%Y-%m-%d %H}Z  already here  {os.path.getsize(have[0])/1e6:.0f} MB  {have[0]}"
        dest, L, n = fetch_hour(t, a.lead, a.out)
        if wg:
            la0, lo0, la1, lo1 = a.bbox
            subprocess.run([wg, dest + ".part", "-small_grib", f"{lo0}:{lo1}", f"{la0}:{la1}", dest + ".crop"],
                           check=True, stdout=subprocess.DEVNULL)
            os.remove(dest + ".part")
            os.replace(dest + ".crop", dest)
        else:
            os.replace(dest + ".part", dest)
        return f"{t:%Y-%m-%d %H}Z  lead {L} h  {n} records  {os.path.getsize(dest)/1e6:.0f} MB  {dest}"

    hours = []
    while t <= end:
        hours.append(t); t += dt.timedelta(hours=1)
    with concurrent.futures.ThreadPoolExecutor(max(1, a.workers)) as ex:
        futs = [ex.submit(one, h) for h in hours]
        try:
            for f in futs:                   # in time order
                print(f.result(), flush=True)
        except BaseException:                # one hour failed: don't start the hours still waiting
            for f in futs:
                f.cancel()
            raise


if __name__ == "__main__":
    main()
