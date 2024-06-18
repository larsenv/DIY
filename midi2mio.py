import binascii
import mido
import pretty_midi
import struct
import sys

if len(sys.argv) != 2:
    print("Usage: midi2mio.py <midi>")
    sys.exit(1)

midi_path = sys.argv[1]
midi = pretty_midi.PrettyMIDI(midi_path)
mio = open("z.mio", "rb").read()

octaves = {
    "21": "14",
    "22": "15",
    "23": "16",
    "24": "17",
    "25": "18",
    "26": "19",
    "27": "20",
    "28": "21",
    "29": "22",
    "30": "23",
    "31": "0",
    "32": "1",
    "33": "2",
    "34": "3",
    "35": "4",
    "36": "5",
    "37": "6",
    "38": "7",
    "39": "8",
    "40": "9",
    "41": "10",
    "42": "11",
    "43": "12",
    "44": "13",
    "45": "14",
    "46": "15",
    "47": "16",
    "48": "17",
    "49": "18",
    "50": "19",
    "51": "20",
    "52": "21",
    "53": "22",
    "54": "23",
    "55": "0",
    "56": "1",
    "57": "2",
    "58": "3",
    "59": "4",
    "60": "5",
    "61": "6",
    "62": "7",
    "63": "8",
    "64": "9",
    "65": "10",
    "66": "11",
    "67": "12",
    "68": "13",
    "69": "14",
    "70": "15",
    "71": "16",
    "72": "17",
    "73": "18",
    "74": "19",
    "75": "20",
    "76": "21",
    "77": "22",
    "78": "23",
    "79": "24",
    "80": "1",
    "81": "2",
    "82": "3",
    "83": "4",
    "84": "5",
    "85": "6",
    "86": "7",
    "87": "8",
    "88": "9",
    "89": "10",
    "90": "11",
    "91": "12",
    "92": "13",
    "93": "14",
    "94": "15",
    "95": "16",
    "96": "17",
    "97": "18",
    "98": "19",
    "99": "20",
    "100": "21",
    "101": "22",
    "102": "23",
    "103": "24",
    "104": "1",
    "105": "2",
    "106": "3",
    "107": "4",
    "108": "5",
}

instrument_lookup = [
    0,
    18,
    6,
    22,
    73,
    56,
    65,
    75,
    24,
    29,
    106,
    33,
    40,
    13,
    11,
    47,
    72,
    78,
    17,
    38,
    77,
    59,
    126,
    124,
    60,
    61,
    62,
    123,
    66,
    125,
    68,
    122,
    53,
    54,
    52,
    49,
    67,
    121,
    119,
    48,
    83,
    84,
    85,
    86,
    87,
    88,
    89,
    90,
]


def u8(data):
    return struct.pack(">B", data)


mid2 = mido.MidiFile(midi_path)
tempo = None
for track in mid2.tracks:
    for msg in track:
        if msg.type == "set_tempo":
            tempo = mido.tempo2bpm(msg.tempo)
            break
    if tempo:
        break

volumes = []
for track in mid2.tracks:
    for msg in track:
        if msg.type == "control_change" and msg.control == 7:
            volume = min(int(msg.value / 20), 4)
            volumes.append(u8(volume))
            break

notes = [[254] * 50000 for _ in range(4)]
beat_duration = 60 / tempo

note_upper = [False, False, False, True]
note_starts = [[], [], [], []]
note_index = [0, 0, 0, 0]

for j, track in enumerate(midi.instruments[:4]):
    i = 0
    for note in track.notes:
        start = note.start
        end = note.end
        pitch = note.pitch

        l = j

        shifted = False

        if start in note_starts[j]:
            if len(midi.instruments[:4]) < 5 and j != 3:
                shifted = True
                l += 1
                note_upper[l] = True
            else:
                continue
        elif note_upper[j]:
            l += 1

        note_starts[j].append(start)

        note_value = int(octaves.get(str(pitch), "0"))

        # Calculate the start and end positions in the note array
        start_pos = int(start / beat_duration * 4)
        end_pos = int(end / beat_duration * 4)

        # Fill rest values if there's a gap before the note
        try:
            if i < start_pos:
                for k in range(i, start_pos):
                    notes[l][k] = u8(255)
                i = start_pos

            # Write the note value
            if shifted:
                i = note_index[l - 1]

            notes[l][i] = u8(note_value)

            note_index[l] = i
            i += 1

            # Fill the note duration with 255 (rest) values
            if i < end_pos:
                for k in range(i, end_pos):
                    notes[l][k] = u8(255)
                i = end_pos
        except:
            pass

instruments = []
for instrument in midi.instruments:
    try:
        instruments.append(u8(instrument_lookup.index(instrument.program)))
    except:
        instruments.append(u8(0))


def chunks(lst, n):
    for i in range(0, len(lst), n):
        yield lst[i : i + n]


with open(midi_path.replace(".mid", "") + ".mio", "wb") as f:
    f.write(mio)
    for track_num, track in enumerate(notes):
        blocks = chunks(track, 32)
        for block_num, block in enumerate(blocks):
            if block_num < 24:
                for position_num, note in enumerate(block):
                    offset = 0x107 + 0x114 * block_num + track_num * 0x20 + position_num
                    if note != 254:
                        f.seek(offset)
                        f.write(note)
    for track_num, volume in enumerate(volumes[:5]):
        for block_num in range(1, 25):
            offset = 0x107 + 0x114 * block_num + 0x100 + track_num
            f.seek(offset)
            f.write(volume)
    for track_num, instrument in enumerate(instruments):
        for block_num in range(1, 25):
            offset = 0x107 + 0x114 * block_num + 0x10A + track_num
            if instrument != 0:
                f.seek(offset)
                f.write(instrument)
    f.seek(0)
    f.write(
        binascii.unhexlify(
            "110011000000000044534D494F5F530031250000E6E21400654D1FA5000000000000000000000000000000000000000000000000006D696469326D696F00000000000000000000006D696469326D696F00000000000000000000006D696469326D696F00000000000000"
        )
    )
    f.seek(28)
    f.write(midi_path.replace(".mid", "")[:12].encode("utf-8"))
    f.seek(207)
    f.write(b"midi\x00\x00\x00")
    f.seek(257)
    tempo_byte = int((tempo - 60) / 10)
    f.write(u8(min(tempo_byte, 16)))

with open(midi_path.replace(".mid", "") + ".mio", "rb") as f:
    read = f.read()

with open(midi_path.replace(".mid", "") + ".mio", "wb") as f:
    checkSumOne = 0
    checkSumTwo = 0

    f.write(read)

    for i in range(16, 23):
        f.seek(i)
        f.write(u8(0))

with open(midi_path.replace(".mid", "") + ".mio", "rb") as f:
    read = f.read()

with open(midi_path.replace(".mid", "") + ".mio", "wb") as f:
    f.write(read[:8192])

    for i in range(16, 23):
        f.seek(i)
        f.write(u8(0))

    checkSumOne = sum(read[i] & 0xFF for i in range(0, 256))
    checkSumTwo = sum(read[i] & 0xFF for i in range(256, len(read)))
    f.seek(19)
    f.write(u8((checkSumOne >> 24) & 0xFF))
    f.seek(18)
    f.write(u8((checkSumOne >> 16) & 0xFF))
    f.seek(17)
    f.write(u8((checkSumOne >> 8) & 0xFF))
    f.seek(16)
    f.write(u8((checkSumOne) & 0xFF))
    f.seek(23)
    f.write(u8((checkSumTwo >> 24) & 0xFF))
    f.seek(22)
    f.write(u8((checkSumTwo >> 16) & 0xFF))
    f.seek(21)
    f.write(u8((checkSumTwo >> 8) & 0xFF))
    f.seek(20)
    f.write(u8((checkSumTwo) & 0xFF))
