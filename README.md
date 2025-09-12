# Real‑Time Music Transcriber (Flask + Socket.IO + OSMD)

Record from your browser, stream audio to Flask in real time, transcribe to notes, and view live sheet music. When you stop, download MusicXML or MIDI.

> **Demo limitations**: the included transcriber is a light, monophonic pipeline (YIN f0 + onset segmentation). For chords/polyphony or better accuracy, integrate a model like BasicPitch or note-seq.

## Quickstart

1. Install system deps:
   - Python 3.10+
   - **ffmpeg** on PATH (for decoding `audio/webm`)

2. Create env & install:

```bash
python -m venv .venv
. .venv/bin/activate  # on Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
```

3. Run:

```bash
python app.py
```

4. Open http://localhost:5000

## How it works

- **Frontend**: uses `MediaRecorder` to capture mic and emits ~1s `audio/webm` chunks via Socket.IO. Receives `partial_update` events containing live MusicXML + a note summary; renders notation using **OpenSheetMusicDisplay**.
- **Backend**: Flask + Flask‑SocketIO accepts chunks, decodes to mono 16 kHz PCM with `pydub`/ffmpeg, does a quick transcription with `librosa` + **pretty_midi**, converts to **MusicXML** with `music21`, and broadcasts updates.
- **Stop/Download**: on stop, the server finalizes, then the UI exposes `/api/download/musicxml/<session>` and `/api/download/midi/<session>`.

## Swapping in a better transcription engine

- Replace `Transcriber._f0_to_pretty_midi` and/or `feed_pcm` with your model logic.
- For **BasicPitch**: load the TF model once per process and feed waveforms as they arrive, merging new notes over time.
- For **polyphony**: use spectral methods or ML to detect multiple pitches per frame; then quantize with beat tracking before exporting.

## Notes

- Browsers may prompt for microphone permission.
- If your browser doesn't support `audio/webm`, adjust `MediaRecorder` options or handle `audio/ogg`/`audio/wav`.
- Rendering MusicXML frequently can be heavy; the demo updates once per chunk; you can debounce or only update when there are new notes.
