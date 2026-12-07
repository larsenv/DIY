"""Standard MIDI file -> WarioWare D.I.Y. music record (.mio).

Record layout (offsets into the 8192 byte file), as used by the game:

  0x100        swing flag (odd 16th notes are pushed back by 11/32 of a step)
  0x101        tempo, (bpm - 60) / 10
  0x102        number of blocks (2 bars of 16th notes each) that are played
  0x107 + n*0x114 per block n:
      +0x00    4 melodic voices x 32 steps, note 0-24 or 0xFF for a rest
      +0x80    4 drum slots     x 32 steps, drum 0-13 or 0xFF
      +0x100   volume   (4 voices + drums)
      +0x105   pan      (4 voices + drums), 0 = left, 2 = centre, 4 = right
      +0x10A   instrument (4 voices) + drum set (& 7)

Each DIY instrument has its own base octave, so a note index 0-24 is the MIDI
pitch `low(instrument) + index`. The tables below come from the community
DIY -> MIDI exporter, the inverse of what is done here.
"""

import bisect
import io
import math
import sys
from collections import defaultdict
from dataclasses import dataclass, field

import mido

from .miolib import decode_name, fix_checksums, part_mark, safe_name, template

BLOCKS = 24
STEPS = 32  # 16th-note steps per block
VOICES = 4
MAX_STEPS = BLOCKS * STEPS

BLOCK_BASE = 0x107
BLOCK_SIZE = 0x114
DRUM_OFFSET = 0x80
VOLUME_OFFSET = 0x100
PAN_OFFSET = 0x105
INSTRUMENT_OFFSET = 0x10A
SWING_OFFSET = 0x100
TEMPO_OFFSET = 0x101
LENGTH_OFFSET = 0x102
REST = 0xFF

HEADER = bytes.fromhex(
    "110011000000000044534D494F5F530031250000E6E21400654D1FA5000000000000000000000000000000000000000000000000006D696469326D696F00000000000000000000006D696469326D696F00000000000000000000006D696469326D696F00000000000000"
)

# General MIDI program of every DIY instrument, by DIY instrument id
INSTRUMENT_GM = [
    0, 18, 6, 22, 73, 56, 65, 75,
    24, 29, 106, 33, 40, 13, 11, 47,
    72, 78, 17, 38, 77, 59, 126, 124,
    60, 61, 62, 123, 66, 125, 68, 122,
    53, 54, 52, 49, 67, 121, 119, 48,
    83, 84, 85, 86, 87, 88, 89, 90,
]
# octave of the lowest note (G) of each DIY instrument
INSTRUMENT_BASE = [
    3, 3, 3, 3, 4, 3, 3, 3,
    3, 2, 2, 1, 4, 4, 4, 2,
    4, 4, 4, 1, 3, 3, 3, 3,
    3, 3, 3, 2, 3, 3, 3, 2,
    3, 1, 2, 3, 3, 3, 3, 2,
    3, 3, 3, 3, 3, 3, 3, 3,
]

# GM percussion note played by each of the 14 drums of the 8 DIY drum sets
DRUM_SETS = [
    [35, 38, 42, 46, 49, 45, 50, 47, 37, 39, 82, 29, 80, 81],
    [35, 38, 44, 46, 49, 40, 41, 42, 39, 37, 50, 51, 81, 80],
    [66, 65, 82, 56, 57, 61, 60, 62, 75, 58, 79, 78, 83, 72],
    [36, 37, 38, 50, 40, 60, 61, 62, 44, 39, 46, 47, 49, 51],
    [36, 37, 82, 81, 38, 40, 42, 47, 39, 34, 41, 43, 44, 80],
    [36, 38, 80, 81, 39, 35, 40, 41, 42, 58, 44, 45, 49, 43],
    [35, 38, 42, 46, 49, 40, 44, 39, 37, 51, 52, 53, 54, 55],
    [35, 38, 42, 46, 49, 41, 45, 50, 36, 39, 43, 34, 47, 48],
]

# GM percussion families, with a priority for when a step has too many hits
DRUM_FAMILY = {}
for _family, _notes in {
    "kick": (35, 36),
    "snare": (38, 40),
    "hat": (42, 44),
    "openhat": (46,),
    "clap": (39,),
    "stick": (37,),
    "crash": (49, 52, 55, 57),
    "ride": (51, 53, 59),
    "tom": (41, 43, 45, 47, 48, 50),
    "cowbell": (56,),
}.items():
    for _n in _notes:
        DRUM_FAMILY[_n] = _family
DRUM_PRIORITY = ["kick", "snare", "hat", "openhat", "clap", "crash", "tom", "stick", "ride", "cowbell", "perc"]


def family(note: int) -> str:
    return DRUM_FAMILY.get(note, "perc")


def low_pitch(instrument: int) -> int:
    """MIDI pitch of note index 0 (a G) for a DIY instrument."""
    return 12 * (INSTRUMENT_BASE[instrument] + 1) + 7


def diy_instrument(program: int) -> int:
    """Closest DIY instrument for a General MIDI program (same family first)."""
    best, best_score = 0, None
    for diy_id, gm in enumerate(INSTRUMENT_GM):
        score = abs(program - gm) + (0 if program // 8 == gm // 8 else 40)
        if best_score is None or score < best_score:
            best, best_score = diy_id, score
    return best


@dataclass
class Part:
    """All notes of one (track, channel) pair."""

    drum: bool
    program: int
    notes: list = field(default_factory=list)  # (start_tick, end_tick, pitch, level, pan)
    name: str = ""

    @property
    def mean_pitch(self) -> float:
        return sum(n[2] for n in self.notes) / len(self.notes)

    @property
    def onsets(self) -> int:
        return len({n[0] for n in self.notes})

    @property
    def pan(self) -> int:
        """DIY pan 0-4 from the average MIDI pan."""
        mean = sum(n[4] for n in self.notes) / len(self.notes)
        return max(0, min(4, int(round(mean / 127 * 4))))


@dataclass
class Result:
    mio: bytes
    bpm: int
    blocks: int
    swing: bool
    instruments: list
    drums: bool
    source_bpm: float
    truncated: bool
    name: str
    part: int = 0
    parts: int = 1
    def summary(self) -> dict:
        return {
            "bpm": self.bpm,
            "blocks": self.blocks,
            "bars": self.blocks * 2,
            "swing": self.swing,
            "voices": len(self.instruments),
            "drums": self.drums,
            "truncated": self.truncated,
            "name": self.name,
            "part": self.part + 1,
            "parts": self.parts,
        }


def _tolerate_bad_smpte():
    # Some files carry an SMPTE offset event with an invalid frame-rate field,
    # which makes mido raise. The offset is irrelevant for conversion, so accept it.
    from mido.midifiles import meta as _meta
    table = _meta._smpte_framerate_decode
    for key in range(8):
        table.setdefault(key, 30)


_tolerate_bad_smpte()


def read_midi(data: bytes):
    midi = mido.MidiFile(file=io.BytesIO(data), clip=True)
    ppq = midi.ticks_per_beat or 480
    parts: dict = {}
    tempos = []
    signature = (4, 4)
    controllers: dict = defaultdict(list)  # (channel, controller) -> [(tick, value)]
    for track in midi.tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if msg.type == "control_change" and msg.control in (7, 10, 11):
                controllers[(msg.channel, msg.control)].append((tick, msg.value))
    timelines = {}
    for key, events in controllers.items():
        events.sort(key=lambda e: e[0])
        timelines[key] = ([e[0] for e in events], [e[1] for e in events])

    def controller(channel, control, at_tick, default):
        line = timelines.get((channel, control))
        if not line:
            return default
        index = bisect.bisect_right(line[0], at_tick) - 1
        return line[1][index] if index >= 0 else default

    for track_idx, track in enumerate(midi.tracks):
        tick = 0
        program = defaultdict(int)
        held: dict = {}
        track_name = ""
        for msg in track:
            tick += msg.time
            kind = msg.type
            if kind == "track_name":
                track_name = msg.name
            elif kind == "set_tempo":
                tempos.append((tick, msg.tempo))
            elif kind == "time_signature" and not parts:
                signature = (msg.numerator, msg.denominator)
            elif kind == "program_change":
                program[msg.channel] = msg.program
            elif kind == "note_on" and msg.velocity > 0:
                key = (track_idx, msg.channel)
                if key not in parts:
                    parts[key] = Part(msg.channel == 9, program[msg.channel], name=track_name)
                level = (
                    msg.velocity / 127
                    * controller(msg.channel, 7, tick, 100) / 127
                    * controller(msg.channel, 11, tick, 127) / 127
                )
                held.setdefault((msg.channel, msg.note), []).append(
                    (tick, level, controller(msg.channel, 10, tick, 64))
                )
            elif kind == "note_off" or (kind == "note_on" and msg.velocity == 0):
                starts = held.get((msg.channel, msg.note))
                if starts:
                    start, level, panning = starts.pop(0)
                    parts[(track_idx, msg.channel)].notes.append(
                        (start, max(tick, start), msg.note, level, panning)
                    )
        # notes that never got a note_off last until the end of the track
        for (channel, note), starts in held.items():
            for start, level, panning in starts:
                parts[(track_idx, channel)].notes.append((start, tick, note, level, panning))
    return ppq, tempos, signature, [p for p in parts.values() if p.notes]


def dominant_bpm(tempos, end_tick) -> float:
    """Tempo (BPM) that is in effect for the longest part of the song."""
    if not tempos:
        return 120.0
    tempos = sorted(tempos)
    if tempos[0][0] > 0:
        tempos.insert(0, (0, 500000))
    weight: dict = defaultdict(int)
    ends = tempos[1:] + [(max(end_tick, tempos[-1][0] + 1), 0)]
    for (tick, tempo), nxt in zip(tempos, ends):
        weight[tempo] += max(nxt[0] - tick, 0)
    return mido.tempo2bpm(max(weight, key=weight.get))


def choose_grid(bpm: float):
    """Pick (DIY tempo, steps per quarter note) so that tempo is 60-220 and accurate.

    The DIY plays `tempo * 4` 16th steps a minute and the source plays
    `bpm * steps_per_quarter`; the tempo only moves in tens, so a finer or
    coarser grid is used when it lands closer to the original speed.
    """
    best = None
    for divisor in (1, 2, 4, 8, 16):
        raw = bpm * divisor / 4
        if raw < 55 or raw > 225:
            continue
        diy = min(max(int(round(raw / 10.0)) * 10, 60), 220)
        cost = abs(diy - raw) / raw + 0.06 * abs(math.log2(divisor / 4))
        if best is None or cost < best[0]:
            best = (cost, diy, divisor)
    if best is None:  # absurdly slow/fast: clamp
        divisor = 16 if bpm < 60 else 1
        return 60 if bpm < 60 else 220, divisor
    return best[1], best[2]


def triplet_grid(starts, ppq, bpm):
    """(DIY tempo, steps per quarter) when the notes sit on triplets (3 or 6 to the beat), else None.

    Swing puts notes at 0 and 2/3 of a beat pair; real triplets also use the 1/3 position.
    """
    tol = ppq / 24
    third, two_thirds = ppq / 3, 2 * ppq / 3
    c1 = sum(1 for s in starts if abs(s % ppq - third) <= tol)
    c2 = sum(1 for s in starts if abs(s % ppq - two_thirds) <= tol)
    if c1 < 8 or c2 < 8 or min(c1, c2) < 0.35 * max(c1, c2):
        return None
    on_thirds = sum(
        1 for s in starts if min(s % third, third - s % third) <= tol
    )
    for divisor in ((3, 6) if on_thirds >= 0.85 * len(starts) else (6,)):
        raw = bpm * divisor / 4
        if 57 <= raw <= 225:
            diy = min(max(int(round(raw / 10.0)) * 10, 60), 220)
            if abs(diy - raw) / raw < 0.08:
                return diy, divisor
    return None


def swing_counts(starts, step_ticks):
    """(straight, swung) counts of off-beat 16th notes at this grid."""
    straight = swung = 0
    for start in starts:
        phase = (start / step_ticks) % 2
        if 0.85 <= phase < 1.17:
            straight += 1
        elif 1.17 <= phase < 1.5:
            swung += 1
    return straight, swung


def quantise(start, step_ticks, swing):
    pos = start / step_ticks
    if not swing:
        # round half up; round() is banker's rounding and sent .5 ties to even steps only
        return math.floor(pos + 0.5)
    pair = math.floor(pos / 2) * 2
    frac = pos - pair
    return pair + (0 if frac < 0.67 else 1 if frac < 1.67 else 2)


MELODY_NAME = ("melody", "vocal", "vox", "lead", "voice", "sing", "solo", "main", "theme", "tune", "kar")
ACCOMPANIMENT_NAME = ("bass", "pad", "chord", "comp", "rhythm", "string", "drum", "perc", "arp", "harmony", "backing")


def program_lead(program: int) -> float:
    """How much a General MIDI program sounds like a melody instrument (0 to 1)."""
    if 52 <= program <= 54 or 56 <= program <= 87 or program in (40, 41, 24, 25, 26, 27, 28, 29, 30, 73, 74):
        return 1.0
    if program < 24 or program in (46, 47):
        return 0.45  # keys and organs carry melodies as often as chords
    return 0.0  # bass, ensemble strings, pads, effects


def melody_score(part: "Part", top_onsets: int) -> float:
    """Likelihood that a part is the tune: single notes, a singing register, a lead sound, real contour."""
    onsets = part.onsets
    if not onsets:
        return 0.0
    at = defaultdict(int)
    for note in part.notes:
        at[note[0]] += 1
    mono = sum(1 for count in at.values() if count == 1) / len(at)
    density = min(onsets / max(top_onsets, 1), 1.0)
    register = max(0.0, min((part.mean_pitch - 45) / 25, 1.0))
    variety = min(len({n[2] for n in part.notes}) / 12, 1.0)
    # a tune is often sparser than its accompaniment, so note count counts least
    score = (
        0.10 * density + 0.25 * mono + 0.25 * register + 0.25 * program_lead(part.program) + 0.15 * variety
    )
    name = part.name.lower()
    if any(word in name for word in MELODY_NAME):
        score += 0.5
    if any(word in name for word in ACCOMPANIMENT_NAME):
        score -= 0.3
    return score


def pick_parts(parts):
    """Choose up to VOICES melodic parts: the melody first, then the rest, bass guaranteed if present."""
    melodic = [p for p in parts if not p.drum]
    if not melodic:
        return []
    top = max(p.onsets for p in melodic)
    # a part with next to no notes is never the tune, however singable
    ranked = sorted(
        melodic,
        key=lambda p: melody_score(p, top) if p.onsets >= 0.08 * top else -1.0,
        reverse=True,
    )
    chosen = ranked[:VOICES]
    if len(ranked) > VOICES and ranked[0].onsets:
        bass = min(ranked, key=lambda p: p.mean_pitch)
        if bass not in chosen and bass.mean_pitch < 50 and bass.onsets >= 0.3 * top:
            chosen[-1] = bass
    return chosen


def best_octave_shift(pitches, low, high):
    best, best_cost = 0, None
    for shift in range(-84, 85, 12):
        cost = sum(max(low - (p + shift), 0) + max((p + shift) - high, 0) for p in pitches)
        cost = (cost, abs(shift))
        if best_cost is None or cost < best_cost:
            best, best_cost = shift, cost
    return best


def fit_voice(events, low):
    """Map {step: pitch} to DIY note ids (0-24), keeping the melodic contour."""
    if not events:
        return {}
    high = low + 24
    shift = best_octave_shift(list(events.values()), low, high)
    out = {}
    previous = None
    for step in sorted(events):
        pitch = events[step] + shift
        candidates = [c for c in range(low, high + 1) if (c - pitch) % 12 == 0]
        if pitch in candidates:
            chosen = pitch
        elif previous is None:
            chosen = min(candidates, key=lambda c: abs(c - (low + high) / 2))
        else:
            chosen = min(candidates, key=lambda c: abs(c - previous))
        out[step] = chosen - low
        previous = chosen
    return out


def best_drum_set(hits):
    """Pick the DIY drum set that covers the song's percussion best.

    Returns (set index, {GM note: drum id}).
    """
    best = None
    for index, kit in enumerate(DRUM_SETS):
        mapping, cost = {}, 0
        for note, count in hits.items():
            options = [
                (0 if gm == note else 1, drum)
                for drum, gm in enumerate(kit)
                if gm == note or family(gm) == family(note)
            ]
            if options:
                weight, drum = min(options)
                mapping[note] = drum
                cost += count * weight
            else:
                cost += count * 4
        if best is None or cost < best[0]:
            best = (cost, index, mapping)
    return best[1], best[2]


def convert(data: bytes, filename: str = "midi2mio", part_index: int = 0) -> Result:
    ppq, tempos, signature, parts = read_midi(data)
    melodic = pick_parts(parts)
    drum_parts = [p for p in parts if p.drum]
    drum_notes = [n for p in drum_parts for n in p.notes]
    if not melodic and not drum_notes:
        raise ValueError("The MIDI contains no notes")

    used = [n for p in melodic for n in p.notes] + drum_notes
    end_tick = max(n[1] for n in used)
    source_bpm = dominant_bpm(tempos, end_tick)
    diy_bpm, divisor = choose_grid(source_bpm)

    swing = False
    starts = [n[0] for n in used]
    triplets = triplet_grid(starts, ppq, source_bpm)
    if triplets:
        diy_bpm, divisor = triplets
    straight, swung = swing_counts(starts, ppq / divisor)
    if triplets:
        pass
    elif divisor == 4 and swung >= 8 and swung > 1.5 * straight:
        swing = True
    elif divisor == 4:
        # triplet-feel eighths are a swung 16th grid at half the resolution
        raw = source_bpm * 2 / 4
        if raw >= 57:
            alt = min(max(int(round(raw / 10.0)) * 10, 60), 220)
            straight2, swung2 = swing_counts(starts, ppq / 2)
            if swung2 >= 8 and swung2 > 1.5 * straight2 and abs(alt - raw) / raw < 0.06:
                swing, diy_bpm, divisor = True, alt, 2
    step_ticks = ppq / divisor

    # a bar of the source, in steps, so the bar phase survives dropping the intro
    numerator, denominator = signature
    bar_steps = max(int(round(divisor * 4 * numerator / denominator)), 1)

    # choose the window of at most BLOCKS blocks: first notes, or busiest part
    step_of = [quantise(n[0], step_ticks, swing) for n in used]
    first_bar = max(min(step_of), 0) // bar_steps
    last_bar = max(step_of) // bar_steps
    window_bars = max(MAX_STEPS // bar_steps, 1)
    # songs longer than one record are cut into consecutive parts of BLOCKS blocks
    parts_total = max(1, math.ceil((last_bar - first_bar + 1) / window_bars))
    part_index = min(max(part_index, 0), parts_total - 1)
    truncated = parts_total > 1
    start_bar = first_bar + part_index * window_bars
    offset = start_bar * bar_steps

    # quantise every melodic part to {step: {pitch: length}}
    quantised = []
    for part in melodic:
        steps: dict = defaultdict(dict)
        for start, end, pitch, level, _pan in part.notes:
            step = quantise(start, step_ticks, swing) - offset
            if 0 <= step < MAX_STEPS:
                length = max(int(round(end / step_ticks)) - offset - step, 1)
                if pitch not in steps[step] or length > steps[step][pitch]:
                    steps[step][pitch] = length
        quantised.append(steps)

    instruments_of = [diy_instrument(p.program) for p in melodic]

    voices = [dict() for _ in range(VOICES)]
    owner = {i: i for i in range(len(melodic))}  # voice -> part that feeds it
    for idx, (part, steps) in enumerate(zip(melodic, quantised)):
        low = part.mean_pitch < 55
        for step, chord in steps.items():
            voices[idx][step] = (min if low else max)(chord)
    # extra chord notes go to idle voices, or voices with the same instrument
    for idx, (part, steps) in enumerate(zip(melodic, quantised)):
        for step, chord in steps.items():
            extras = sorted(
                (p for p in chord if p != voices[idx].get(step)),
                key=lambda p: (-chord[p], p),
            )
            for pitch in extras:
                sounding = {voices[v][step] % 12 for v in range(VOICES) if step in voices[v]}
                if pitch % 12 in sounding:
                    continue
                for v in range(VOICES):
                    if v == idx or step in voices[v]:
                        continue
                    if v >= len(melodic) and owner.get(v, idx) == idx:
                        owner[v] = idx
                        voices[v][step] = pitch
                        break
                    if v < len(melodic) and instruments_of[v] == instruments_of[idx]:
                        voices[v][step] = pitch
                        break

    voice_instrument = []
    for v in range(VOICES):
        part_idx = owner.get(v, 0 if melodic else None)
        voice_instrument.append(instruments_of[part_idx] if part_idx is not None else 0)
    notes = [fit_voice(voices[v], low_pitch(voice_instrument[v])) for v in range(VOICES)]

    # per block loudness of every voice and of the drums
    levels = [defaultdict(list) for _ in range(VOICES)]
    for idx, part in enumerate(melodic):
        for start, _end, _pitch, level, _pan in part.notes:
            step = quantise(start, step_ticks, swing) - offset
            if 0 <= step < MAX_STEPS:
                for v in range(VOICES):
                    if owner.get(v) == idx:
                        levels[v][step // STEPS].append(level)
    drum_levels: dict = defaultdict(list)

    # drums
    hits = defaultdict(int)
    for _s, _e, note, _l, _p in drum_notes:
        hits[note] += 1
    drum_set, drum_map = best_drum_set(hits) if hits else (0, {})
    drum_steps: dict = defaultdict(dict)  # step -> {drum id: priority}
    for start, _end, note, level, _pan in drum_notes:
        if note not in drum_map:
            continue
        step = quantise(start, step_ticks, swing) - offset
        if 0 <= step < MAX_STEPS:
            drum_steps[step][drum_map[note]] = DRUM_PRIORITY.index(family(note))
            drum_levels[step // STEPS].append(level)

    total_steps = 1 + max(
        [s for t in notes for s in t] + list(drum_steps) + [0]
    )
    blocks = max(1, min(BLOCKS, math.ceil(total_steps / STEPS)))

    mio = bytearray(template("z.mio"))
    top = max([n[3] for n in used] + [0.01])

    def volume(values, fallback):
        if not values:
            return fallback
        mean = sum(values) / len(values)
        return 1 + int(round(3 * min(mean / top, 1.0)))

    voice_pan = [
        melodic[owner[v]].pan if v in owner and owner[v] < len(melodic) else 2 for v in range(VOICES)
    ]
    for block in range(BLOCKS):
        base = BLOCK_BASE + BLOCK_SIZE * block
        for i in range(0x100):
            mio[base + i] = REST
        for voice, track in enumerate(notes):
            for step, note in track.items():
                if step // STEPS == block:
                    mio[base + voice * 32 + step % STEPS] = note
        for step, chord in drum_steps.items():
            if step // STEPS == block:
                chosen = sorted(chord, key=lambda d: (chord[d], d))[:4]
                for slot, drum in enumerate(chosen):
                    mio[base + DRUM_OFFSET + slot * 32 + step % STEPS] = drum
        for voice in range(VOICES):
            mio[base + VOLUME_OFFSET + voice] = volume(levels[voice].get(block), 3)
            mio[base + PAN_OFFSET + voice] = voice_pan[voice]
            mio[base + INSTRUMENT_OFFSET + voice] = voice_instrument[voice]
        mio[base + VOLUME_OFFSET + 4] = volume(drum_levels.get(block), 3)
        mio[base + PAN_OFFSET + 4] = 2
        mio[base + INSTRUMENT_OFFSET + 4] = drum_set

    mio[: len(HEADER)] = HEADER
    base = filename.rsplit(".", 1)[0]
    if parts_total > 1:
        # 10 characters + space + the numbered D.I.Y. glyph = the game's 12 characters
        name = safe_name(base, 10, "midi2mio").rstrip() + b" " + part_mark(part_index + 1)
    else:
        name = safe_name(base, default="midi2mio")
    mio[28:48] = name.ljust(20, b"\0")
    mio[207:214] = b"midi\x00\x00\x00"
    mio[SWING_OFFSET] = 1 if swing else 0
    mio[TEMPO_OFFSET] = (diy_bpm - 60) // 10
    mio[LENGTH_OFFSET] = blocks

    return Result(
        mio=fix_checksums(bytes(mio[:8192])),
        bpm=diy_bpm,
        blocks=blocks,
        swing=swing,
        instruments=voice_instrument[: max(len(melodic), 1)],
        drums=bool(drum_steps),
        source_bpm=source_bpm,
        truncated=truncated,
        name=decode_name(name),
        part=part_index,
        parts=parts_total,
    )


def main() -> None:
    if len(sys.argv) not in (2, 3):
        sys.exit("Usage: midi2mio.py <midi> [output.mio]")
    path = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) == 3 else path.rsplit(".", 1)[0] + ".mio"
    with open(path, "rb") as f:
        result = convert(f.read(), path.rsplit("/", 1)[-1])
    with open(out, "wb") as f:
        f.write(result.mio)
    print(result.summary())


if __name__ == "__main__":
    main()
