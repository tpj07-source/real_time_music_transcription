import io
import tempfile
from music21 import converter, instrument

def midi_to_musicxml(pm):
    # Write PrettyMIDI to BytesIO
    bio = io.BytesIO()
    pm.write(bio)
    midi_bytes = bio.getvalue()

    # Parse MIDI directly from bytes
    s = converter.parseData(midi_bytes, format='midi')

    # Ensure instrument so OSMD renders with clef
    for p in s.parts:
        if not any(isinstance(el, instrument.Instrument) for el in p.getInstruments()):
            p.insert(0, instrument.Piano())

    # Write MusicXML to a temp file
    with tempfile.NamedTemporaryFile(suffix=".musicxml", delete=False) as tmp:
        s.write('musicxml', fp=tmp.name)
        tmp_path = tmp.name

    # Read file back into memory
    with open(tmp_path, "rb") as f:
        xml_bytes = f.read()

    return xml_bytes

