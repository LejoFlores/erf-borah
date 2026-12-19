#!/usr/bin/env python3
"""Fetch HRRR GRIB2 for WPS (ungrib with the Vtable that setup/hrrr_vtable.py writes) from the AWS archive.

Same source and lead as the SCHNAPS forcing (setup/hrrr_forcing.py in schnaps-borah): each valid hour
comes from the forecast of length --lead (default 6 h) started --lead hours earlier, falling back to a
longer lead when a file is missing. Only the GRIB records ungrib needs are downloaded (HTTP byte
ranges from the .idx files), so each hour is one small GRIB2 file:
  native (hybrid) levels from wrfnat: HGT PRES TMP SPFH UGRD VGRD + CLMR CICE RWMR SNMR GRLE
  surface fields from wrfnat; soil temperature and moisture from wrfprs (wrfnat has none in 2015).
  Sea-level pressure is PRMSL in the 2015 files and MSLMA in the 2021-23 files; whichever is there is fetched.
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
NAT = [r":(HGT|PRES|TMP|SPFH|UGRD|VGRD|CLMR|CICE|CIMIXR|RWMR|SNMR|GRLE):\d+ hybrid level:",
       r":(TMP|SPFH):2 m above ground:", r":(UGRD|VGRD):10 m above ground:",
       r":(PRES|HGT|TMP|SNOD|LAND|ICEC):surface:", r":(PRMSL|MSLMA):mean sea level:",
       r":WEASD:surface:\d+ hour fcst:"]
PRS = [r":(TSOIL|SOILW):[\d.]+-[\d.]+ m below ground:", r":CNWAT:surface:"]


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


def fetch_hour(valid, lead, out, max_lead=18):
    """Write the records of one valid hour to <dest>.part and return (dest, lead used, number of records)."""
    for L in range(lead, max_lead + 1):
        init = valid - dt.timedelta(hours=L)
        stem = f"{BASE}/hrrr.{init:%Y%m%d}/conus/hrrr.t{init:%H}z"
        dest = os.path.join(out, f"hrrr.{valid:%Y%m%d%H}.f{L:02d}.grib2")
        try:
            n = 0
            with open(dest + ".part", "wb") as f:
                for kind, pats in (("wrfnat", NAT), ("wrfprs", PRS)):
                    url = f"{stem}.{kind}f{L:02d}.grib2"
                    rngs = ranges(get(url + ".idx").decode(), pats)
                    n += len(rngs)
                    for rng in merge(rngs):
                        f.write(get(url, rng))
            return dest, L, n
        except urllib.error.HTTPError as e:
            if e.code not in (403, 404):
                raise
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
