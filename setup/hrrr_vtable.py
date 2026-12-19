#!/usr/bin/env python3
"""Write the ungrib Vtable for a HRRR file, with the GRIB2 codes that file really uses.

    python3 setup/hrrr_vtable.py setup/Vtable.hrrr $ERF_CASE/hrrr/hrrr.*.grib2 > Vtable

ungrib picks records by their GRIB2 codes (discipline, category, parameter, level type), and HRRR has
changed three of them. Read from files in the AWS archive (6 h forecasts of December 2015 and January 2023):

    field (Vtable name)        2015 files               2021-23 files
    sea-level pressure (PMSL)  PRMSL  0, 3,   1, 101    MSLMA   0, 3, 198, 101
    cloud ice (QI)             CICE   0, 6,   0, 105    CIMIXR  0, 1,  82, 105
    canopy water (CANWAT)      not in the files         CNWAT   2, 0,  13,   1

A Vtable written for one era silently drops the field in the other: WPS 4.6's own Vtable.raphrrr reads
MSLMA and CICE, so it loses sea-level pressure on 2015 files and cloud ice on 2021-23 files. real.exe
needs sea-level pressure (see run/wps_real.slurm), and ERF takes cloud ice at the boundaries.

This script lists the codes in the GRIB2 files given (it reads only the section headers, so it is fast on
full CONUS files), and prints the template with the PMSL, QI and CANWAT lines set to whichever variant
the files hold. Every other line is copied unchanged. With the 2015 files the output is the template itself.
One Vtable serves one ungrib run, so the script stops if the files disagree (a case that spans a change of
HRRR version), if one has no sea-level pressure, or if one lacks cloud water, rain, snow or graupel on the
hybrid levels (a file fetched incompletely). Standard library only; runs on Python 3.6.
"""
import struct
import sys

# Vtable name: (discipline, category, parameter, level type) in order of preference, and the record's name
VARIANTS = {
    "PMSL": [((0, 3, 198, 101), "MSLMA"), ((0, 3, 1, 101), "PRMSL")],
    "QI": [((0, 1, 82, 105), "CIMIXR"), ((0, 6, 0, 105), "CICE")],
    "CANWAT": [((2, 0, 13, 1), "CNWAT"), ((2, 0, 196, 1), "CNWAT (older code)")],
}
REQUIRED = {"PMSL": "real.exe needs sea-level pressure; fetch the HRRR again with setup/hrrr_wps.py, "
                    "which takes PRMSL or MSLMA (before that change it took PRMSL only, which the 2021-23 files lack)"}
# Hydrometeors on hybrid levels, whose codes have not changed: Vtable name: (codes, what it is). Every HRRR
# native-level file holds them, so a file without one was fetched incompletely. The fetch picks records by
# their name in the index, and the index calls cloud water CLMR in most hours and CLWMR in others: before
# setup/hrrr_wps.py took both names it wrote the CLWMR hours without cloud water.
EVERY_FILE = {"QC": ((0, 1, 22, 105), "cloud water"), "QR": ((0, 1, 24, 105), "rain"),
              "QS": ((0, 1, 25, 105), "snow"), "QG": ((0, 1, 32, 105), "graupel")}


def grib2_codes(path):
    """Set of (discipline, category, parameter, type of first fixed surface) over every field in the file."""
    codes = set()
    with open(path, "rb") as f:
        pos = 0
        while True:
            f.seek(pos)
            head = f.read(16)
            if len(head) < 16:
                break
            if head[:4] != b"GRIB" or head[7] != 2:
                raise SystemExit("%s: no GRIB2 message at byte %d" % (path, pos))
            disc, total = head[6], struct.unpack(">Q", head[8:16])[0]
            p = pos + 16
            while p < pos + total - 4:              # the message ends with the 4 bytes '7777'
                f.seek(p)
                sec = f.read(23)
                length, num = struct.unpack(">IB", sec[:5])
                if num == 4:                         # product definition: octets 10, 11 and 23
                    codes.add((disc, sec[9], sec[10], sec[22]))
                p += length
            pos += total
    return codes


def choose(path):
    """Vtable name -> (codes, record name) for the variant this file holds, or None if it holds neither.
    Stops if the file lacks a hydrometeor that every HRRR file has."""
    have = grib2_codes(path)
    gone = ["%s (%s, GRIB2 codes %s)" % (what, name, " ".join(map(str, code)))
            for name, (code, what) in sorted(EVERY_FILE.items()) if code not in have]
    if gone:
        raise SystemExit("%s holds no %s on hybrid levels, so it was fetched incompletely. Delete that file and "
                         "run run/hrrr_fetch.slurm again: it fetches only the hours that have no file."
                         % (path, " and no ".join(gone)))
    return {name: next(((code, label) for code, label in variants if code in have), None)
            for name, variants in VARIANTS.items()}


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    template, gribs = sys.argv[1], sys.argv[2:]
    chosen = choose(gribs[0])
    for grib in gribs:
        this = chosen if grib == gribs[0] else choose(grib)
        for name in sorted(VARIANTS):
            if this[name] is None and name in REQUIRED:
                raise SystemExit("%s holds no %s record: %s" % (grib, name, REQUIRED[name]))
            if this[name] != chosen[name]:
                say = lambda c: "%s %s" % (c[1], c[0]) if c else "absent"
                raise SystemExit("%s is %s in %s but %s in %s: run ungrib separately for each set of files"
                                 % (name, say(this[name]), grib, say(chosen[name]), gribs[0]))
    out = []
    for line in open(template):
        f = line.rstrip("\n").split("|")
        name = f[4].strip() if len(f) >= 12 else ""
        if chosen.get(name) and f[0].strip().isdigit() and tuple(int(v) for v in f[7:11]) != chosen[name][0]:
            f[7:11] = [str(v).center(5) for v in chosen[name][0]]
            line = "|".join(f) + "\n"
        out.append(line)
    sys.stdout.write("".join(out))
    for name in sorted(chosen):
        if chosen[name]:
            print("hrrr_vtable: %-6s <- %s %s" % (name, chosen[name][1], chosen[name][0]), file=sys.stderr)
        else:
            print("hrrr_vtable: %-6s    not in these files; its Vtable line is left as it is" % name, file=sys.stderr)
    print("hrrr_vtable: %d file(s) read" % len(gribs), file=sys.stderr)


if __name__ == "__main__":
    main()
