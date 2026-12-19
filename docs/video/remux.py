"""Turn a fragmented MP4 (what a browser's MediaRecorder writes) into a plain MP4 that every player can seek.

Pure Python, no ffmpeg: reads each fragment's sample table, then writes one moov with full sample tables
(stts, ctts, stss, stsz, stsc, co64) ahead of a single mdat, keeping the original codec settings (stsd).

    python remux.py in.mp4 out.mp4
"""
import struct
import sys

CONTAINERS = {"moov", "trak", "mdia", "minf", "stbl", "moof", "traf", "mvex", "edts", "dinf"}


def walk(b, off, end):
    while off + 8 <= end:
        size, typ = struct.unpack(">I4s", b[off:off + 8])
        hdr = 8
        if size == 1:
            size, hdr = struct.unpack(">Q", b[off + 8:off + 16])[0], 16
        elif size == 0:
            size = end - off
        yield typ.decode("latin1"), off, hdr, size
        off += size


def kids(b, off, hdr, size):
    return list(walk(b, off + hdr, off + size))


def find(b, parent, name):
    return next(k for k in kids(b, *parent[1:]) if k[0] == name)


def box(typ, payload):
    return struct.pack(">I4s", 8 + len(payload), typ.encode()) + payload


def full(typ, version, flags, payload):
    return box(typ, struct.pack(">I", (version << 24) | flags) + payload)


def remux(src, dst):
    b = open(src, "rb").read()
    top = list(walk(b, 0, len(b)))
    moov = next(t for t in top if t[0] == "moov")
    traks = [k for k in kids(b, *moov[1:]) if k[0] == "trak"]
    trex = {}
    for k in kids(b, *find(b, moov, "mvex")[1:]):
        if k[0] == "trex":
            o = k[1] + 12
            tid, _, dur, size, flags = struct.unpack(">5I", b[o:o + 20])
            trex[tid] = (dur, size, flags)
    samples = {}                                   # track id -> list of (offset, size, duration, flags, cts)
    for t in top:
        if t[0] != "moof":
            continue
        moof_start = t[1]
        for traf in (k for k in kids(b, *t[1:]) if k[0] == "traf"):
            parts = {k[0]: k for k in kids(b, *traf[1:])}
            o = parts["tfhd"][1] + 8
            fl = struct.unpack(">I", b[o:o + 4])[0] & 0xFFFFFF
            tid = struct.unpack(">I", b[o + 4:o + 8])[0]
            p = o + 8
            base = moof_start
            d_dur, d_size, d_flags = trex[tid]
            if fl & 0x1:
                base = struct.unpack(">Q", b[p:p + 8])[0]; p += 8
            if fl & 0x2:
                p += 4
            if fl & 0x8:
                d_dur = struct.unpack(">I", b[p:p + 4])[0]; p += 4
            if fl & 0x10:
                d_size = struct.unpack(">I", b[p:p + 4])[0]; p += 4
            if fl & 0x20:
                d_flags = struct.unpack(">I", b[p:p + 4])[0]; p += 4
            for k in kids(b, *traf[1:]):
                if k[0] != "trun":
                    continue
                o = k[1] + 8
                vf = struct.unpack(">I", b[o:o + 4])[0]
                ver, tfl = vf >> 24, vf & 0xFFFFFF
                count = struct.unpack(">I", b[o + 4:o + 8])[0]
                p = o + 8
                data = base
                if tfl & 0x1:
                    data = base + struct.unpack(">i", b[p:p + 4])[0]; p += 4
                first = None
                if tfl & 0x4:
                    first = struct.unpack(">I", b[p:p + 4])[0]; p += 4
                for i in range(count):
                    dur, size, sflags, cts = d_dur, d_size, d_flags, 0
                    if tfl & 0x100:
                        dur = struct.unpack(">I", b[p:p + 4])[0]; p += 4
                    if tfl & 0x200:
                        size = struct.unpack(">I", b[p:p + 4])[0]; p += 4
                    if tfl & 0x400:
                        sflags = struct.unpack(">I", b[p:p + 4])[0]; p += 4
                    if tfl & 0x800:
                        cts = struct.unpack(">i" if ver else ">I", b[p:p + 4])[0]; p += 4
                    if i == 0 and first is not None:
                        sflags = first
                    samples.setdefault(tid, []).append((data, size, dur, sflags, cts))
                    data += size

    # lay the samples out interleaved by time, one chunk per sample
    info = {}
    for trak in traks:
        tkhd = find(b, trak, "tkhd")
        ver = b[tkhd[1] + 8]
        tid = struct.unpack(">I", b[tkhd[1] + (28 if ver else 20): tkhd[1] + (32 if ver else 24)])[0]
        mdhd = find(b, find(b, trak, "mdia"), "mdhd")
        mver = b[mdhd[1] + 8]
        ts = struct.unpack(">I", b[mdhd[1] + (28 if mver else 20): mdhd[1] + (32 if mver else 24)])[0]
        info[tid] = dict(trak=trak, ts=ts)
    order = []
    for tid, ss in samples.items():
        t = 0
        for i, s in enumerate(ss):
            order.append((t / info[tid]["ts"], tid, i))
            t += s[2]
    order.sort()
    mdat_payload, where = bytearray(), {}
    for _, tid, i in order:
        off, size = samples[tid][i][0], samples[tid][i][1]
        where[(tid, i)] = len(mdat_payload)
        mdat_payload += b[off:off + size]

    def build_moov(mdat_start):
        out_traks, movie_dur = [], 0
        for tid, inf in info.items():
            ss, trak = samples[tid], inf["trak"]
            media_dur = sum(s[2] for s in ss)
            movie_dur = max(movie_dur, media_dur * 1000 // inf["ts"])
            stts, run = [], None
            for s in ss:
                if run and run[1] == s[2]:
                    run[0] += 1
                else:
                    run = [1, s[2]]; stts.append(run)
            tables = [full("stts", 0, 0, struct.pack(">I", len(stts)) + b"".join(struct.pack(">II", *r) for r in stts))]
            if any(s[4] for s in ss):
                ctts, run = [], None
                for s in ss:
                    if run and run[1] == s[4]:
                        run[0] += 1
                    else:
                        run = [1, s[4]]; ctts.append(run)
                tables.append(full("ctts", 1, 0, struct.pack(">I", len(ctts)) + b"".join(struct.pack(">Ii", *r) for r in ctts)))
            sync = [i + 1 for i, s in enumerate(ss) if not s[3] & 0x10000]
            if len(sync) < len(ss):
                tables.append(full("stss", 0, 0, struct.pack(">I", len(sync)) + b"".join(struct.pack(">I", x) for x in sync)))
            tables.append(full("stsz", 0, 0, struct.pack(">II", 0, len(ss)) + b"".join(struct.pack(">I", s[1]) for s in ss)))
            tables.append(full("stsc", 0, 0, struct.pack(">IIII", 1, 1, 1, 1)))
            tables.append(full("co64", 0, 0, struct.pack(">I", len(ss)) + b"".join(
                struct.pack(">Q", mdat_start + where[(tid, i)]) for i in range(len(ss)))))
            mdia = find(b, trak, "mdia")
            minf = find(b, mdia, "minf")
            stbl = find(b, minf, "stbl")
            stsd = find(b, stbl, "stsd")
            new_stbl = box("stbl", b[stsd[1]:stsd[1] + stsd[3]] + b"".join(tables))
            minf_kids = b"".join(new_stbl if k[0] == "stbl" else b[k[1]:k[1] + k[3]] for k in kids(b, *minf[1:]))
            mdia_kids = []
            for k in kids(b, *mdia[1:]):
                raw = bytearray(b[k[1]:k[1] + k[3]])
                if k[0] == "mdhd":
                    v = raw[8]
                    if v:
                        struct.pack_into(">Q", raw, 32, media_dur)
                    else:
                        struct.pack_into(">I", raw, 24, media_dur)
                mdia_kids.append(box("minf", minf_kids) if k[0] == "minf" else bytes(raw))
            trak_kids = []
            for k in kids(b, *trak[1:]):
                raw = bytearray(b[k[1]:k[1] + k[3]])
                if k[0] == "tkhd":
                    v = raw[8]
                    track_dur = media_dur * 1000 // inf["ts"]
                    if v:
                        struct.pack_into(">Q", raw, 36, track_dur)
                    else:
                        struct.pack_into(">I", raw, 28, track_dur)
                if k[0] == "mdia":
                    raw = box("mdia", b"".join(mdia_kids))
                if k[0] != "edts":
                    trak_kids.append(bytes(raw))
            out_traks.append(box("trak", b"".join(trak_kids)))
        mvhd = find(b, moov, "mvhd")
        raw = bytearray(b[mvhd[1]:mvhd[1] + mvhd[3]])
        if raw[8]:
            struct.pack_into(">IQ", raw, 28, 1000, movie_dur)
        else:
            struct.pack_into(">II", raw, 20, 1000, movie_dur)
        return box("moov", bytes(raw) + b"".join(out_traks)), movie_dur

    ftyp = box("ftyp", b"isom" + struct.pack(">I", 512) + b"isomiso2avc1mp41")
    moov_box, _ = build_moov(0)
    mdat_hdr = struct.pack(">I4sQ", 1, b"mdat", 16 + len(mdat_payload))     # 64-bit size
    start = len(ftyp) + len(moov_box) + len(mdat_hdr)
    moov_box, dur = build_moov(start)                                          # same length, real offsets
    with open(dst, "wb") as f:
        f.write(ftyp + moov_box + mdat_hdr)
        f.write(mdat_payload)
    counts = {tid: len(ss) for tid, ss in samples.items()}
    return dur / 1000, counts


if __name__ == "__main__":
    print(remux(sys.argv[1], sys.argv[2]))
