import io
import numpy as np
import librosa
import pretty_midi
from midi_xml import midi_to_musicxml

# Simple monophonic transcription pipeline.
# For production or polyphony, consider swapping with Spotify BasicPitch or other ML models.

class Transcriber:
    def __init__(self, session_id: str):
        self.session_id = session_id
        self._buf = bytearray()
        self._sr = 16000
        self._sample_width = 2  # bytes (16-bit)
        self._final_midi = None
        self._final_xml = None

    def reset(self):
        self._buf = bytearray()
        self._final_midi = None
        self._final_xml = None

    def feed_pcm(self, pcm_bytes: bytes, sample_rate: int, sample_width: int):
        # Keep SR/SW consistent
        self._sr = sample_rate
        self._sample_width = sample_width
        self._buf.extend(pcm_bytes)

        # Process every ~1.5 seconds of new audio
        samples = np.frombuffer(self._buf, dtype=np.int16).astype(np.float32) / 32768.0
        if len(samples) < self._sr * 1.5:
            return None

        # Use YIN for f0 (monophonic assumption), onset detection for note boundaries
        y = samples
        f0 = librosa.yin(y, fmin=librosa.note_to_hz('C2'), fmax=librosa.note_to_hz('C7'), sr=self._sr)
        times = librosa.times_like(f0, sr=self._sr)
        onsets = librosa.onset.onset_detect(y=y, sr=self._sr, units='time')
        onsets = np.concatenate(([0.0], onsets, [times[-1]]))

        pm = self._f0_to_pretty_midi(times, f0, onsets)
        xml_bytes = midi_to_musicxml(pm)

        # Keep latest artifacts for final download if user stops soon
        self._final_midi = pm.fluidsynth()  # renders audio; not MIDI bytes. We'll rebuild MIDI bytes below for final
        midi_b = io.BytesIO()
        pm.write(midi_b)
        midi_bytes = midi_b.getvalue()

        self._final_xml = xml_bytes

        # Create a tiny text summary of last few notes
        notes_text = ', '.join([pretty_midi.note_number_to_name(n.pitch) for n in pm.instruments[0].notes[-8:]]) if pm.instruments else ''

        return {
            'notes_text': notes_text,
            'musicxml': xml_bytes.decode('utf-8', errors='ignore'),
        }

    def finalize(self):
        # Rebuild MIDI from current buffer with a slightly more stable segmentation
        samples = np.frombuffer(self._buf, dtype=np.int16).astype(np.float32) / 32768.0
        if len(samples) == 0:
            return None, None
        y = samples
        f0 = librosa.yin(y, fmin=librosa.note_to_hz('C2'), fmax=librosa.note_to_hz('C7'), sr=self._sr)
        times = librosa.times_like(f0, sr=self._sr)
        onsets = librosa.onset.onset_detect(y=y, sr=self._sr, units='time', backtrack=True)
        onsets = np.concatenate(([0.0], onsets, [times[-1]]))
        pm = self._f0_to_pretty_midi(times, f0, onsets)

        midi_b = io.BytesIO()
        pm.write(midi_b)
        xml_b = midi_to_musicxml(pm)
        self._final_xml = xml_b
        return xml_b, midi_b.getvalue()

    def get_final_midi(self):
        # Recompute if missing
        xml_b, midi_b = self.finalize()
        return midi_b

    def get_final_musicxml(self):
        xml_b, midi_b = self.finalize()
        return xml_b

    def _f0_to_pretty_midi(self, times, f0, onsets):
        """Quantize f0 into note steps between onsets; simple median pitch per segment; velocity fixed."""
        pm = pretty_midi.PrettyMIDI()
        inst = pretty_midi.Instrument(program=0)  # Acoustic Grand Piano
        for i in range(len(onsets) - 1):
            t0, t1 = float(onsets[i]), float(onsets[i+1])
            if t1 - t0 < 0.06:  # ignore too short
                continue
            mask = (times >= t0) & (times < t1)
            seg_f0 = f0[mask]
            seg_f0 = seg_f0[np.isfinite(seg_f0)]
            if len(seg_f0) == 0:
                continue
            hz = np.median(seg_f0)
            pitch = int(np.round(pretty_midi.hz_to_note_number(hz)))
            pitch = np.clip(pitch, 21, 108)  # piano range
            note = pretty_midi.Note(velocity=80, pitch=pitch, start=t0, end=t1)
            inst.notes.append(note)
        if not inst.notes:
            # fallback: take global median if any f0
            if np.any(np.isfinite(f0)):
                hz = float(np.nanmedian(f0))
                pitch = int(np.round(pretty_midi.hz_to_note_number(hz)))
                inst.notes.append(pretty_midi.Note(velocity=80, pitch=pitch, start=0.0, end=max(times[-1], 0.5)))
        pm.instruments.append(inst)
        pm.remove_invalid_notes()
        return pm
