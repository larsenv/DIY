"""Tracker modules (MOD, S3M, XM, IT) -> Standard MIDI file.

The converted MIDI is fed to midi2mio, so a tracker song becomes a WarioWare D.I.Y. record the
same way a MIDI file does.  CLI: python -m diytools.tracker2midi in.xm out.mid
"""
import io
import math
import struct
import sys
from collections import defaultdict

import mido

EXTENSIONS = (".mod", ".s3m", ".xm", ".it")
MAX_ROWS = 24000
ROW_TICKS = 120  # one tracker row is a 16th note: 4 rows per 480-tick quarter note


class Sample:
    def __init__(self, name="", length=0, loop=False, vol=64, zcr=None, transpose=0):
        self.name = name
        self.length = length
        self.loop = loop
        self.vol = vol
        self.zcr = zcr
        self.transpose = transpose


class Module:
    def __init__(self):
        self.channels = 0
        self.orders = []
        self.patterns = []  # pattern -> rows -> {channel: (note, inst, vol, fx)}
        self.speed = 6
        self.tempo = 125
        self.insts = {}  # instrument number -> Sample


def zero_crossing_rate(values):
    values = values[:4000]
    if len(values) < 8:
        return None
    mean = sum(values) / len(values)
    crossings = sum(1 for a, b in zip(values, values[1:]) if (a - mean) * (b - mean) < 0)
    return crossings / len(values)


def pcm(data, offset, count, sixteen, signed=True, delta=False):
    """Up to 4000 leading samples as ints (enough to judge a sample's character)."""
    count = min(count, 4000)
    if sixteen:
        raw = data[offset : offset + count * 2]
        values = list(struct.unpack("<%dh" % (len(raw) // 2), raw[: len(raw) // 2 * 2]))
        if not signed:
            values = [v - 32768 for v in values]
    else:
        raw = data[offset : offset + count]
        values = list(struct.unpack("%db" % len(raw), raw))
        if not signed:
            values = [b - 128 for b in raw]
    if delta:
        total, out = 0, []
        for v in values:
            total += v
            out.append(total)
        values = out
    return values


def u16(d, o):
    return struct.unpack_from("<H", d, o)[0]


def u32(d, o):
    return struct.unpack_from("<I", d, o)[0]


def text(raw):
    return raw.split(b"\0")[0].decode("latin-1").strip()


# ---------------------------------------------------------------- MOD
def parse_mod(d):
    sig = d[1080:1084]
    table = {b"M.K.": 4, b"M!K!": 4, b"FLT4": 4, b"4CHN": 4, b"6CHN": 6, b"8CHN": 8, b"FLT8": 8,
             b"CD81": 8, b"OKTA": 8, b"OCTA": 8}
    chans = table.get(sig)
    if chans is None and sig[1:4] == b"CHN" and sig[:1].isdigit():
        chans = int(sig[:1])
    if chans is None and sig[2:4] == b"CH" and sig[:2].isdigit():
        chans = int(sig[:2])
    if not chans:
        raise ValueError("Unsupported MOD (no 31-sample signature)")
    m = Module()
    m.channels = chans
    song_len = d[950]
    m.orders = [o for o in d[952 : 952 + 128][: max(song_len, 1)]]
    npat = max(d[952 : 952 + 128]) + 1
    pos = 1084
    for p in range(npat):
        rows = []
        for r in range(64):
            row = {}
            for c in range(chans):
                b = d[pos : pos + 4]
                pos += 4
                if len(b) < 4:
                    b = b"\0\0\0\0"
                inst = (b[0] & 0xF0) | (b[2] >> 4)
                period = ((b[0] & 0x0F) << 8) | b[1]
                eff, par = b[2] & 0x0F, b[3]
                note = None
                if period:
                    note = 48 + int(round(12 * math.log2(856 / period)))
                fx = []
                if eff == 0xF and par:
                    fx.append(("speed", par) if par < 32 else ("tempo", par))
                elif eff == 0xB:
                    fx.append(("jump", par))
                elif eff == 0xD:
                    fx.append(("break", (par >> 4) * 10 + (par & 15)))
                elif eff == 0xC:
                    fx.append(("vol", min(par, 64)))
                elif eff == 0xE and par >> 4 == 0xC:
                    fx.append(("cut", par & 15))
                if note is not None or inst or fx:
                    row[c] = (note, inst or None, None, fx)
            rows.append(row)
        m.patterns.append(rows)
    for i in range(31):
        h = d[20 + 30 * i : 50 + 30 * i]
        length = struct.unpack(">H", h[22:24])[0] * 2
        vol = h[25]
        loop_len = struct.unpack(">H", h[28:30])[0] * 2
        data = pcm(d, pos, length, False) if length > 2 else []
        pos += length
        m.insts[i + 1] = Sample(text(h[:22]), length, loop_len > 2, min(vol, 64), zero_crossing_rate(data))
    return m


# ---------------------------------------------------------------- S3M
def parse_s3m(d):
    if d[0x2C:0x30] != b"SCRM":
        raise ValueError("Not an S3M")
    ordnum, insnum, patnum = u16(d, 0x20), u16(d, 0x22), u16(d, 0x24)
    ffi = u16(d, 0x2A)
    m = Module()
    m.speed = d[0x31] or 6
    m.tempo = d[0x32] if d[0x32] >= 32 else 125
    orders = [o for o in d[0x60 : 0x60 + ordnum] if o < 254]
    m.orders = orders
    ins_ptr = [u16(d, 0x60 + ordnum + 2 * i) * 16 for i in range(insnum)]
    pat_ptr = [u16(d, 0x60 + ordnum + 2 * insnum + 2 * i) * 16 for i in range(patnum)]
    for i, o in enumerate(ins_ptr):
        if not o or o + 0x50 > len(d) or d[o] != 1:
            continue
        mem = ((d[o + 0x0D] << 16) | u16(d, o + 0x0E)) * 16
        length = u32(d, o + 0x10)
        flags = d[o + 0x1F]
        sixteen = bool(flags & 4)
        data = pcm(d, mem, length, sixteen, signed=(ffi == 1)) if mem and length else []
        m.insts[i + 1] = Sample(text(d[o + 0x30 : o + 0x4C]), length, bool(flags & 1), min(d[o + 0x1C], 64),
                                zero_crossing_rate(data))
    maxch = 0
    for o in pat_ptr:
        rows = []
        if o:
            size = u16(d, o)
            pos, end = o + 2, o + size
            row = {}
            while pos < end and len(rows) < 64:
                b = d[pos]
                pos += 1
                if b == 0:
                    rows.append(row)
                    row = {}
                    continue
                ch = b & 31
                note = inst = vol = None
                fx = []
                if b & 0x20:
                    n, inst = d[pos], d[pos + 1]
                    pos += 2
                    if n == 254:
                        note = -1
                    elif n != 255:
                        note = (n >> 4) * 12 + (n & 15) + 12
                if b & 0x40:
                    vol = min(d[pos], 64)
                    pos += 1
                if b & 0x80:
                    cmd, par = d[pos], d[pos + 1]
                    pos += 2
                    if cmd == 1 and par:
                        fx.append(("speed", par))
                    elif cmd == 20 and par >= 32:
                        fx.append(("tempo", par))
                    elif cmd == 2:
                        fx.append(("jump", par))
                    elif cmd == 3:
                        fx.append(("break", (par >> 4) * 10 + (par & 15)))
                row[ch] = (note, inst or None, vol, fx)
                maxch = max(maxch, ch + 1)
            while len(rows) < 64:
                rows.append({})
        else:
            rows = [{} for _ in range(64)]
        m.patterns.append(rows)
    m.channels = max(maxch, 1)
    return m


# ---------------------------------------------------------------- XM
def parse_xm(d):
    if d[:17] != b"Extended Module: ":
        raise ValueError("Not an XM")
    hsize = u32(d, 60)
    song_len, chans, npat, ninst = u16(d, 64), u16(d, 68), u16(d, 70), u16(d, 72)
    m = Module()
    m.channels = chans
    m.speed = u16(d, 76) or 6
    m.tempo = u16(d, 78) or 125
    m.orders = list(d[80 : 80 + min(song_len, 256)])
    pos = 60 + hsize
    for _ in range(npat):
        plen, rows_n, psize = u32(d, pos), u16(d, pos + 5), u16(d, pos + 7)
        p = pos + plen
        end = p + psize
        rows = []
        for _r in range(rows_n):
            row = {}
            for c in range(chans):
                if p >= end:
                    break
                b = d[p]
                p += 1
                note = inst = vol = eff = par = 0
                if b & 0x80:
                    if b & 1:
                        note = d[p]; p += 1
                    if b & 2:
                        inst = d[p]; p += 1
                    if b & 4:
                        vol = d[p]; p += 1
                    if b & 8:
                        eff = d[p]; p += 1
                    if b & 16:
                        par = d[p]; p += 1
                else:
                    note = b
                    inst, vol, eff, par = d[p], d[p + 1], d[p + 2], d[p + 3]
                    p += 4
                fx = []
                if eff == 0xF and par:
                    fx.append(("speed", par) if par < 32 else ("tempo", par))
                elif eff == 0xB:
                    fx.append(("jump", par))
                elif eff == 0xD:
                    fx.append(("break", (par >> 4) * 10 + (par & 15)))
                elif eff == 0xC:
                    fx.append(("vol", min(par, 64)))
                n = None
                if note == 97:
                    n = -1
                elif 1 <= note <= 96:
                    n = note - 1 + 12
                v = vol - 16 if 0x10 <= vol <= 0x50 else None
                if n is not None or inst or v is not None or fx:
                    row[c] = (n, inst or None, v, fx)
            rows.append(row)
        pos = end
        m.patterns.append(rows)
    for i in range(ninst):
        if pos + 29 > len(d):
            break
        isize = u32(d, pos)
        name = text(d[pos + 4 : pos + 26])
        nsamp = u16(d, pos + 27)
        samples = []
        if nsamp:
            ssize = u32(d, pos + 29)
            keymap = d[pos + 33] if pos + 33 < len(d) else 0
            sp = pos + isize
            heads = []
            for s in range(nsamp):
                h = d[sp : sp + 40]
                sp += ssize
                heads.append(h)
            for h in heads:
                if len(h) < 40:
                    continue
                length, ls, ll = struct.unpack_from("<III", h, 0)
                vol, fine, typ, _pan, rel = struct.unpack_from("<BbBBb", h, 12)
                sixteen = bool(typ & 16)
                data = pcm(d, sp, length // (2 if sixteen else 1), sixteen, delta=True)
                sp += length
                s = Sample(name or text(h[18:40]), length, bool(typ & 3), min(vol, 64), zero_crossing_rate(data), rel)
                samples.append(s)
            pos = sp
        else:
            pos += isize
        if samples:
            m.insts[i + 1] = samples[0]
        else:
            m.insts[i + 1] = Sample(name, 0, False, 64)
    return m


# ---------------------------------------------------------------- IT
def parse_it(d):
    if d[:4] != b"IMPM":
        raise ValueError("Not an IT (compressed ITs from old trackers are not supported)")
    ordnum, insnum, smpnum, patnum = u16(d, 32), u16(d, 34), u16(d, 36), u16(d, 38)
    flags = u16(d, 44)
    use_inst = bool(flags & 4)
    m = Module()
    m.speed = d[50] or 6
    m.tempo = d[51] if d[51] >= 32 else 125
    m.orders = [o for o in d[192 : 192 + ordnum] if o != 254]
    if 255 in m.orders:
        m.orders = m.orders[: m.orders.index(255)]
    base = 192 + ordnum
    ins_off = [u32(d, base + 4 * i) for i in range(insnum)]
    smp_off = [u32(d, base + 4 * insnum + 4 * i) for i in range(smpnum)]
    pat_off = [u32(d, base + 4 * insnum + 4 * smpnum + 4 * i) for i in range(patnum)]
    smps = {}
    for i, o in enumerate(smp_off):
        if not o or o + 0x50 > len(d) or d[o : o + 4] != b"IMPS":
            continue
        fl = d[o + 0x12]
        length = u32(d, o + 0x30)
        cvt = d[o + 0x2E]
        zcr = None
        if (fl & 1) and not (fl & 8):
            sixteen = bool(fl & 2)
            data = pcm(d, u32(d, o + 0x48), length, sixteen, signed=bool(cvt & 1))
            zcr = zero_crossing_rate(data)
        smps[i + 1] = Sample(text(d[o + 0x14 : o + 0x2E]), length if fl & 1 else 0, bool(fl & 16),
                             min(d[o + 0x13], 64), zcr)
    if use_inst:
        for i, o in enumerate(ins_off):
            if not o or o + 0x130 > len(d) or d[o : o + 4] != b"IMPI":
                continue
            name = text(d[o + 0x20 : o + 0x3A])
            note, sample_no = d[o + 0x40 + 2 * 60], d[o + 0x40 + 2 * 60 + 1]
            if not sample_no:
                sample_no = next((d[o + 0x40 + 2 * k + 1] for k in range(120) if d[o + 0x40 + 2 * k + 1]), 0)
            base_s = smps.get(sample_no, Sample())
            m.insts[i + 1] = Sample(name or base_s.name, base_s.length, base_s.loop, base_s.vol, base_s.zcr,
                                    note - 60)
    else:
        m.insts = smps
    maxch = 0
    for o in pat_off:
        rows = []
        if o:
            size, nrows = u16(d, o), u16(d, o + 2)
            pos, end = o + 8, o + 8 + size
            last_mask = [0] * 64
            last = [(0, 0, 0, 0, 0)] * 64
            row = {}
            while pos < end and len(rows) < nrows:
                b = d[pos]
                pos += 1
                if b == 0:
                    rows.append(row)
                    row = {}
                    continue
                ch = (b - 1) & 63
                if b & 128:
                    last_mask[ch] = d[pos]
                    pos += 1
                mask = last_mask[ch]
                note, inst, vol, cmd, par = last[ch]
                new = [None, None, None, None]
                if mask & 1:
                    note = d[pos]; pos += 1
                    new[0] = note
                if mask & 2:
                    inst = d[pos]; pos += 1
                    new[1] = inst
                if mask & 4:
                    vol = d[pos]; pos += 1
                    new[2] = vol
                if mask & 8:
                    cmd, par = d[pos], d[pos + 1]; pos += 2
                    new[3] = (cmd, par)
                last[ch] = (note, inst, vol, cmd, par)
                n = None
                if mask & 17:
                    nn = note
                    if nn == 255 or nn == 254:
                        n = -1
                    elif nn < 120:
                        n = nn
                i_ = inst if mask & 34 else None
                v = vol if (mask & 68) and vol <= 64 else None
                fx = []
                if mask & 136:
                    if cmd == 1 and par:
                        fx.append(("speed", par))
                    elif cmd == 20 and par >= 32:
                        fx.append(("tempo", par))
                    elif cmd == 2:
                        fx.append(("jump", par))
                    elif cmd == 3:
                        fx.append(("break", par))
                if n is not None or i_ or v is not None or fx:
                    row[ch] = (n, i_ or None, v, fx)
                maxch = max(maxch, ch + 1)
            while len(rows) < nrows:
                rows.append({})
        else:
            rows = [{} for _ in range(64)]
        m.patterns.append(rows)
    m.channels = max(maxch, 1)
    return m


PARSERS = {".mod": parse_mod, ".s3m": parse_s3m, ".xm": parse_xm, ".it": parse_it}


def detect(data: bytes, filename: str = "") -> str:
    if data[:17] == b"Extended Module: ":
        return ".xm"
    if data[:4] == b"IMPM":
        return ".it"
    if data[0x2C:0x30] == b"SCRM":
        return ".s3m"
    ext = "." + filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext in PARSERS:
        return ext
    return ".mod"


# ---------------------------------------------------------------- playback to MIDI
KEYWORDS_DRUM = [
    (("hihat", "hi-hat", "hi hat", "hat", "hh"), 42),
    (("openhat", "open hat", "ohat", "ohh"), 46),
    (("kick", "bassdrum", "bass drum", "bd", "bdrum"), 36),
    (("snare", "snr", "sd"), 38),
    (("clap",), 39),
    (("tom",), 45),
    (("crash", "cymbal"), 49),
    (("ride",), 51),
    (("cowbell",), 56),
    (("rim", "stick", "perc"), 37),
]
KEYWORDS_PROG = [
    (("sbass", "synbass", "synth bass", "synthbass", "acid"), 38),
    (("slap",), 36),
    (("bass", "bs"), 33),
    (("piano", "pno", "keys", "epiano", "rhodes"), 0),
    (("organ", "org"), 16),
    (("dist", "overdrive", "metal"), 30),
    (("guit", "gtr"), 25),
    (("string", "strng", "orch"), 48),
    (("violin", "fiddle"), 40),
    (("cello",), 42),
    (("flute", "flt"), 73),
    (("trumpet", "tpt"), 56),
    (("trombone",), 57),
    (("brass", "horn"), 61),
    (("sax",), 65),
    (("choir", "voice", "vox", "vocal", "aah", "ooh"), 52),
    (("pad", "ambient"), 88),
    (("saw", "lead", "sync"), 81),
    (("square", "pulse", "chip"), 80),
    (("harp",), 46),
    (("bell", "chime", "glock"), 14),
    (("xylo", "marimba", "vibra"), 12),
    (("pluck", "pizz"), 45),
    (("synth", "syn"), 90),
]


def _keyword(name, table):
    words = name.lower()
    for keys, value in table:
        for key in keys:
            if len(key) <= 3:
                tokens = [t for t in "".join(ch if ch.isalnum() else " " for ch in words).split() if t]
                if key in tokens or any(t.startswith(key) and not t.isdigit() and len(t) <= len(key) + 2
                                        and t[len(key):].isdigit() for t in tokens):
                    return value
            elif key in words:
                return value
    return None


def classify(sample: Sample, notes):
    """('drum', gm note) or ('prog', gm program) for an instrument and the notes played with it."""
    drum = _keyword(sample.name, KEYWORDS_DRUM)
    if drum is not None:
        return "drum", drum
    prog = _keyword(sample.name, KEYWORDS_PROG)
    if prog is not None:
        return "prog", prog
    distinct = len(set(notes))
    if not sample.loop and 0 < sample.length < 16000 and distinct <= 3:
        z = sample.zcr
        if z is None:
            return "drum", 42 if sample.length < 1500 else 38 if sample.length < 5000 else 36
        return "drum", 42 if z > 0.28 else 38 if z > 0.1 else 36
    median = sorted(notes)[len(notes) // 2] if notes else 60
    if sample.loop:
        return "prog", 38 if median < 48 else 81
    return "prog", 33 if median < 45 else 0


def simulate(m: Module):
    """Yield rows in play order as (row index, row dict, speed, tempo) and stop on the first loop."""
    speed, tempo = m.speed, m.tempo
    seen = set()
    out = []
    order = 0
    row_at = 0
    while order < len(m.orders) and len(out) < MAX_ROWS:
        pattern = m.orders[order]
        if pattern >= len(m.patterns):
            order += 1
            row_at = 0
            continue
        rows = m.patterns[pattern]
        jump = brk = None
        while row_at < len(rows):
            key = (order, row_at)
            if key in seen:
                return out
            seen.add(key)
            row = rows[row_at]
            for _ch, cell in row.items():
                for kind, value in cell[3]:
                    if kind == "speed":
                        speed = value
                    elif kind == "tempo":
                        tempo = value
                    elif kind == "jump":
                        jump = value
                    elif kind == "break":
                        brk = value
            out.append((row, speed, tempo))
            row_at += 1
            if jump is not None or brk is not None:
                break
        if jump is not None:
            order, row_at = jump, brk or 0
        else:
            order += 1
            row_at = brk or 0 if brk is not None else 0
    return out


def convert(data: bytes, filename: str = "") -> bytes:
    ext = detect(data, filename)
    m = PARSERS[ext](data)
    played = simulate(m)
    if not played:
        raise ValueError("The module has no playable rows")
    # which notes each instrument plays: decides drum or pitched, and the register
    uses = defaultdict(list)
    current = {}
    for row, _s, _t in played:
        for ch, (note, inst, _v, _fx) in row.items():
            if inst:
                current[ch] = inst
            if note is not None and note >= 0 and ch in current:
                uses[current[ch]].append(note)
    inst_class = {i: classify(s, uses.get(i, [])) for i, s in m.insts.items()}

    midi = mido.MidiFile(type=1, ticks_per_beat=ROW_TICKS * 4)
    tempo_track = mido.MidiTrack()
    midi.tracks.append(tempo_track)
    notes_by_key = defaultdict(list)  # (tracker channel, midi channel, program) -> [(tick, on?, note, vel)]
    channel_map = {}  # (tracker channel, program) -> midi channel
    used_channels = set()
    state = {}  # tracker channel -> dict(inst, vol, playing=(key, note))
    tempo_us = None
    tempo_events = []  # (tick, microseconds per quarter note)
    ticks = 0

    def midi_channel(tch, kind, value):
        if kind == "drum":
            return 9
        key = (tch, value)
        if key in channel_map:
            return channel_map[key]
        free = [c for c in range(16) if c != 9 and c not in used_channels]
        if free:
            channel_map[key] = free[0]
            used_channels.add(free[0])
            return free[0]
        for (t, v), c in channel_map.items():
            if v == value:
                return c
        return None

    def stop(tch, at):
        cur = state.get(tch)
        if cur and cur.get("playing"):
            key, note = cur["playing"]
            notes_by_key[key].append((at, False, note, 0))
            cur["playing"] = None

    for row, speed, tempo in played:
        us = int(round(2.5 * speed / tempo * 4 * 1e6))
        if us != tempo_us:
            tempo_events.append((ticks, max(us, 1)))
            tempo_us = us
        for ch, (note, inst, vol, fx) in row.items():
            st = state.setdefault(ch, {"inst": None, "vol": 64, "playing": None})
            if inst:
                st["inst"] = inst
            if note is not None and inst and inst in m.insts:
                st["vol"] = m.insts[inst].vol
            if vol is not None:
                st["vol"] = vol
            for kind, value in fx:
                if kind == "vol":
                    st["vol"] = value
                elif kind == "cut" and value == 0:
                    note = -1
            if note is None:
                continue
            stop(ch, ticks)
            if note < 0 or st["inst"] not in m.insts or st["vol"] <= 0:
                continue
            sample = m.insts[st["inst"]]
            kind, value = inst_class.get(st["inst"], ("prog", 0))
            target = value if kind == "drum" else max(0, min(127, note + sample.transpose))
            channel = midi_channel(ch, kind, value)
            if channel is None:
                continue
            key = (ch, channel, value if kind == "prog" else -1)
            velocity = max(1, min(127, int(round(127 * st["vol"] / 64))))
            notes_by_key[key].append((ticks, True, target, velocity))
            st["playing"] = (key, target)
        ticks += ROW_TICKS
    for ch in list(state):
        stop(ch, ticks)
    last = 0
    for tick, us in tempo_events:
        tempo_track.append(mido.MetaMessage("set_tempo", tempo=us, time=tick - last))
        last = tick
    tempo_track.append(mido.MetaMessage("end_of_track", time=max(0, ticks - last)))

    for (_tch, channel, program), events in sorted(notes_by_key.items()):
        track = mido.MidiTrack()
        if program >= 0:
            track.append(mido.Message("program_change", channel=channel, program=program, time=0))
        last = 0
        # note-offs sort before note-ons at the same tick
        for tick, on, note, velocity in sorted(events, key=lambda e: (e[0], e[1])):
            kind = "note_on" if on else "note_off"
            track.append(mido.Message(kind, channel=channel, note=note, velocity=velocity, time=tick - last))
            last = tick
        track.append(mido.MetaMessage("end_of_track", time=0))
        midi.tracks.append(track)
    buf = io.BytesIO()
    midi.save(file=buf)
    return buf.getvalue()


def main() -> None:
    if len(sys.argv) not in (2, 3):
        sys.exit("Usage: tracker2midi.py <module> [output.mid]")
    path = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) == 3 else path.rsplit(".", 1)[0] + ".mid"
    with open(path, "rb") as f:
        mid = convert(f.read(), path.rsplit("/", 1)[-1])
    with open(out, "wb") as f:
        f.write(mid)


if __name__ == "__main__":
    main()
