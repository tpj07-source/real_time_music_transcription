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
        self._samples = np.array([], dtype=np.float32)  # short buffer for analysis
        self._raw_buf = bytearray()  # full raw bytes
        self._sr = 16000
        self._sample_width = 2
        self._final_midi = None
        self._final_xml = None
        self._all_notes = []  # store all notes for continuous sheet

    def reset(self):
        self._samples = np.array([], dtype=np.float32)
        self._raw_buf = bytearray()
        self._final_midi = None
        self._final_xml = None
        self._all_notes = []

    def feed_pcm(self, pcm_bytes: bytes, sample_rate: int, sample_width: int):
        self._sr = sample_rate
        self._sample_width = sample_width
        self._raw_buf.extend(pcm_bytes)

        # convert new chunk to float32
        new_samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0

        # append safely
        self._samples = np.concatenate((self._samples, new_samples))
        max_len = int(self._sr * 5)  # short buffer for pitch detection
        if len(self._samples) > max_len:
            self._samples = self._samples[-max_len:]

        if len(self._samples) < self._sr * 1.5:
            return None

        # compute pitches for short buffer
        y = self._samples
        f0 = librosa.yin(y, fmin=librosa.note_to_hz('C2'), fmax=librosa.note_to_hz('C7'), sr=self._sr)
        times = librosa.times_like(f0, sr=self._sr)
        onsets = librosa.onset.onset_detect(y=y, sr=self._sr, units='time')
        onsets = np.concatenate(([0.0], onsets, [times[-1]]))

        # generate notes for this chunk
        pm_chunk = self._f0_to_pretty_midi(times, f0, onsets)

        # store all notes for continuous sheet
        if pm_chunk.instruments:
            self._all_notes.extend(pm_chunk.instruments[0].notes)

        # build full MIDI/MusicXML from all notes
        pm_full = pretty_midi.PrettyMIDI()
        inst_full = pretty_midi.Instrument(program=0)
        inst_full.notes.extend(self._all_notes)
        pm_full.instruments.append(inst_full)

        xml_bytes = midi_to_musicxml(pm_full)
        midi_b = io.BytesIO()
        pm_full.write(midi_b)
        self._final_midi = midi_b.getvalue()
        self._final_xml = xml_bytes

        notes_text = ', '.join([pretty_midi.note_number_to_name(n.pitch) for n in self._all_notes[-16:]])

        return {'notes_text': notes_text, 'musicxml': xml_bytes.decode('utf-8', errors='ignore')}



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
