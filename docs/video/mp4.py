"""Write H.264 video and AAC audio samples, as WebCodecs encodes them, into a plain MP4. Pure Python, no ffmpeg.

One moov with full sample tables ahead of one mdat ("fast start"), so the file plays and seeks everywhere.
"""
import struct


def box(typ, *parts):
    payload = b"".join(parts)
    return struct.pack(">I4s", 8 + len(payload), typ.encode()) + payload


def full(typ, version, flags, *parts):
    return box(typ, struct.pack(">I", (version << 24) | flags), *parts)


MATRIX = struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)


def descriptor(tag, payload):
    return bytes([tag, len(payload)]) + payload        # every payload here is under 128 bytes


def esds(asc, bitrate):
    dec_specific = descriptor(5, asc)
    dec_config = descriptor(4, bytes([0x40, 0x15]) + (0).to_bytes(3, "big") + struct.pack(">II", bitrate, bitrate) + dec_specific)
    es = descriptor(3, struct.pack(">HB", 1, 0) + dec_config + descriptor(6, b"\x02"))
    return full("esds", 0, 0, es)


def trak(track_id, kind, timescale, sizes, durations, offsets, sample_entry, keys=None, width=0, height=0):
    media_dur = sum(durations)
    movie_dur = media_dur * 1000 // timescale
    stts, run = [], None
    for d in durations:
        if run and run[1] == d:
            run[0] += 1
        else:
            run = [1, d]
            stts.append(run)
    tables = [
        full("stsd", 0, 0, struct.pack(">I", 1), sample_entry),
        full("stts", 0, 0, struct.pack(">I", len(stts)), *(struct.pack(">II", *r) for r in stts)),
    ]
    if keys is not None:
        sync = [i + 1 for i, k in enumerate(keys) if k]
        tables.append(full("stss", 0, 0, struct.pack(">I", len(sync)), *(struct.pack(">I", s) for s in sync)))
    tables += [
        full("stsz", 0, 0, struct.pack(">II", 0, len(sizes)), *(struct.pack(">I", s) for s in sizes)),
        full("stsc", 0, 0, struct.pack(">IIII", 1, 1, 1, 1)),
        full("co64", 0, 0, struct.pack(">I", len(offsets)), *(struct.pack(">Q", o) for o in offsets)),
    ]
    video = kind == "vide"
    tkhd = full("tkhd", 0, 3, struct.pack(">IIIII", 0, 0, track_id, 0, movie_dur), bytes(8),
                struct.pack(">hhhH", 0, 0, 0 if video else 0x100, 0), MATRIX, struct.pack(">II", width << 16, height << 16))
    mdhd = full("mdhd", 0, 0, struct.pack(">IIII", 0, 0, timescale, media_dur), struct.pack(">HH", 0x55C4, 0))
    hdlr = full("hdlr", 0, 0, struct.pack(">I", 0), kind.encode(), bytes(12), (b"VideoHandler" if video else b"SoundHandler") + b"\0")
    head = full("vmhd", 0, 1, bytes(8)) if video else full("smhd", 0, 0, bytes(4))
    dinf = box("dinf", full("dref", 0, 0, struct.pack(">I", 1), full("url ", 0, 1)))
    return box("trak", tkhd, box("mdia", mdhd, hdlr, box("minf", head, dinf, box("stbl", *tables)))), movie_dur


def write(path, head, video, audio):
    """head: fps, width, height, vdesc (avcC bytes), adesc (AudioSpecificConfig bytes), video keys.
    video, audio: lists of encoded sample bytes in decode order."""
    fps, w, h = head["fps"], head["width"], head["height"]
    vts = fps * 1000                                    # one frame = 1000 ticks
    avc1 = box("avc1", bytes(6), struct.pack(">H", 1), bytes(16), struct.pack(">HHII", w, h, 0x480000, 0x480000),
               bytes(4), struct.pack(">H", 1), bytes(32), struct.pack(">Hh", 0x18, -1), box("avcC", head["vdesc"]))
    mp4a = box("mp4a", bytes(6), struct.pack(">H", 1), bytes(8), struct.pack(">HHHHI", 2, 16, 0, 0, 48000 << 16),
               esds(head["adesc"], 192000))
    # interleave about every half second so players can stream it
    order, vi, ai = [], 0, 0
    while vi < len(video) or ai < len(audio):
        vt, at = vi / fps, ai * 1024 / 48000
        if ai >= len(audio) or (vi < len(video) and vt <= at):
            order.append(("v", vi)); vi += 1
        else:
            order.append(("a", ai)); ai += 1

    def build(base):
        pos, voff, aoff = base, [0] * len(video), [0] * len(audio)
        for kind, i in order:
            if kind == "v":
                voff[i] = pos; pos += len(video[i])
            else:
                aoff[i] = pos; pos += len(audio[i])
        vt, vdur = trak(1, "vide", vts, [len(s) for s in video], [1000] * len(video), voff, avc1, head["keys"], w, h)
        at, adur = trak(2, "soun", 48000, [len(s) for s in audio], [1024] * len(audio), aoff, mp4a)
        mvhd = full("mvhd", 0, 0, struct.pack(">IIII", 0, 0, 1000, max(vdur, adur)), struct.pack(">IH", 0x10000, 0x100),
                    bytes(10), MATRIX, bytes(24), struct.pack(">I", 3))
        return box("moov", mvhd, vt, at), max(vdur, adur)

    ftyp = box("ftyp", b"isom", struct.pack(">I", 512), b"isomiso2avc1mp41")
    total = sum(len(s) for s in video) + sum(len(s) for s in audio)
    mdat_head = struct.pack(">I4sQ", 1, b"mdat", 16 + total)
    moov, _ = build(0)
    moov, dur = build(len(ftyp) + len(moov) + len(mdat_head))
    with open(path, "wb") as f:
        f.write(ftyp + moov + mdat_head)
        for kind, i in order:
            f.write(video[i] if kind == "v" else audio[i])
    return dur / 1000
