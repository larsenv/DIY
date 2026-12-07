"""Page copy shared by the generated site."""

EDITOR_MIDI = "https://www.romhacking.net/utilities/1008/"
EDITOR_BMP = "http://romhacking.net/utilities/1011/"

TOOLS = {
    "midi": {
        "page": "midi.html",
        "name": "midi2mio",
        "title": "MIDI to WarioWare D.I.Y. Converter - midi2mio",
        "description": (
            "Convert any MIDI file into a WarioWare D.I.Y. music record (.mio) online. "
            "Handles melody, bass, chords, drums, tempo and swing, and lets you listen "
            "to the result in your browser before you import it."
        ),
        "h1": "midi2mio",
        "tagline": "Turn a MIDI file into a WarioWare D.I.Y. music record.",
        "accept": ".mid,.midi,.kar,.smf,.mod,.s3m,.xm,.it,audio/midi",
        "steps": [
            "Pick a .mid, .midi or .kar file, or a tracker module (.mod, .s3m, .xm, .it), up to 10 MB.",
            "Press Convert. The tool picks the four most important melodic parts plus the drums.",
            "Press Play to hear the record with the real D.I.Y. instruments, then download the .mio.",
            f'Import the .mio into your game with the <a href="{EDITOR_MIDI}">WarioWare D.I.Y. Editor</a>.',
        ],
        "faq": [
            (
                "Is my file uploaded anywhere?",
                "No. The converter is the same Python code that used to run on a server, compiled to "
                "WebAssembly with Pyodide and run inside this page. Your files never leave your browser.",
            ),
            (
                "What does midi2mio do?",
                "midi2mio converts a standard MIDI file into a WarioWare D.I.Y. music record, a .mio file "
                "that the WarioWare D.I.Y. editor can import. The record keeps the tempo, up to four "
                "melodic voices, a drum track and the dynamics of the original song.",
            ),
            (
                "What are the limits of a D.I.Y. music record?",
                "A record has four melodic voices of 25 notes each (two octaves plus one note), one "
                "four-hit drum track, a tempo between 60 and 220 BPM and at most 24 blocks of two bars "
                "(48 bars). Longer songs are split into consecutive parts of 48 bars, each its own record.",
            ),
            (
                "How are MIDI instruments and drums mapped?",
                "Each General MIDI program is matched to the closest of the 48 D.I.Y. instruments, and "
                "notes are folded into that instrument's own octave range so basses stay low. GM "
                "percussion is matched to the best of the eight D.I.Y. drum sets.",
            ),
            (
                "What about songs longer than 48 bars?",
                "A single record cannot hold more than 48 bars, so midi2mio splits longer songs into "
                "numbered parts, each marked with the D.I.Y. numbered symbol at the end of its name. "
                "Import them one after another and play them in order.",
            ),
            (
                "Does midi2mio keep the volume of the MIDI?",
                "Yes. Note velocity and the channel volume and expression controllers (CC 7 and CC 11) "
                "are combined, so fades and quiet or loud passages carry over. A D.I.Y. record only has "
                "four volume steps per voice for every two bars, so changes are averaged per block.",
            ),
            (
                "Can I convert tracker music (MOD, S3M, XM, IT)?",
                "Yes. Upload a .mod, .s3m, .xm or .it module and it is played through in song order "
                "(speed, tempo, pattern jumps and breaks, note volumes), turned into MIDI notes, and then "
                "converted like any MIDI file. Samples named after drums, or short one-shots that only play "
                "a few pitches, become the drum track; the rest are matched to a General MIDI instrument "
                "by name, loop and register.",
            ),
            (
                "Can I preview the result?",
                "Yes. The result page plays the .mio in your browser with the same sound engine and "
                "instrument samples that DoujinSoft uses, so what you hear is what the game plays.",
            ),
            (
                "How do I get the .mio into the game?",
                f'Open the .mio with the <a href="{EDITOR_MIDI}">WarioWare D.I.Y. Editor</a> and import '
                "it into your game data.",
            ),
            (
                "Can I upload these to DoujinSoft?",
                "No. DoujinSoft rejects any creations made with this tool, so a .mio file from it cannot be "
                "uploaded there. Import it into your own game with the editor instead.",
            ),
        ],
    },
    "bmp": {
        "page": "bmp.html",
        "name": "bmp4mio",
        "title": "Image to WarioWare D.I.Y. Sprite Converter - bmp4mio",
        "description": (
            "Convert PNG, JPEG, GIF or BMP images into 14-colour WarioWare D.I.Y. "
            "cels and backgrounds (16x16 to 192x128) ready to import into a microgame."
        ),
        "h1": "bmp4mio",
        "tagline": "Turn any picture into a WarioWare D.I.Y. cel or background.",
        "accept": "image/*",
        "steps": [
            "Pick an image and a cel size.",
            "Press Convert. The image is fitted and reduced to the 14 D.I.Y. colours.",
            "Download the .bmp and import it into a microgame with mioedit.",
        ],
        "faq": [
            (
                "What does bmp4mio do?",
                "It resizes an image to a WarioWare D.I.Y. cel (16, 32, 48 or 64 pixels square) or a "
                "192x128 background and maps every pixel to the 14-colour D.I.Y. palette. Transparent "
                "pixels become the D.I.Y. transparency colour #377E7F.",
            ),
            (
                "Which file types can I upload?",
                "PNG, JPEG, GIF (first frame), BMP, WebP and TIFF images up to 20 MB.",
            ),
            (
                "How do I import the BMP?",
                f'Use mioedit, available from <a href="{EDITOR_BMP}">romhacking.net</a>, to import the '
                "converted .bmp into a microgame record.",
            ),
        ],
    },
    "png": {
        "page": "png.html",
        "name": "png2mio",
        "title": "PNG to WarioWare D.I.Y. Comic Converter - png2mio",
        "description": (
            "Turn four PNG panels into a WarioWare D.I.Y. comic record (.mio) you can "
            "import with the D.I.Y. Editor."
        ),
        "h1": "png2mio",
        "tagline": "Turn four panels into a WarioWare D.I.Y. comic.",
        "accept": "image/*",
        "steps": [
            "Pick up to four panel images and give the comic a name (12 characters at most).",
            "Press Convert. Each panel is scaled to 192x128 and drawn in black and white.",
            f'Download the .mio and import it with the <a href="{EDITOR_MIDI}">WarioWare D.I.Y. Editor</a>.',
        ],
        "faq": [
            (
                "What does png2mio do?",
                "It converts up to four images into the four 192x128 one-bit panels of a WarioWare "
                "D.I.Y. comic record, stored as a .mio file.",
            ),
            (
                "What happens to empty slots?",
                "Slots you leave empty become blank white panels, so a comic can have one to four panels.",
            ),
            (
                "Can I upload these to DoujinSoft?",
                "No. DoujinSoft rejects any creations made with this tool, so a .mio file from it cannot be "
                "uploaded there. Import it into your own game with the editor instead.",
            ),
        ],
    },
}

MIO_FACTS = [
    ("File size", "8192 bytes for music records, 14336 bytes for comics."),
    ("Music voices", "4 melodic voices, 25 chromatic notes each, plus a 4-hit drum track."),
    ("Tempo", "60 to 220 BPM in steps of 10."),
    ("Length", "Up to 24 blocks; one block is 32 sixteenth-note steps (2 bars of 4/4)."),
    ("Instruments", "48 melodic instruments in 6 groups and 8 drum sets of 14 drums."),
    ("Swing", "A single flag that delays every second sixteenth note by 11/32 of a step."),
    ("Comic panels", "4 panels, 192x128 pixels, 1 bit per pixel."),
    ("Cel palette", "14 colours plus the transparency key #377E7F."),
]
