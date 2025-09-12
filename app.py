import os
import io
import time
import uuid
import struct
from threading import Lock
from flask import Flask, send_file, request, jsonify
from flask_socketio import SocketIO, emit, join_room
from transcription import Transcriber

app = Flask(__name__, static_folder='static', static_url_path='/static')
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'devsecret')
socketio = SocketIO(app, cors_allowed_origins='*', async_mode='threading', ping_timeout=30, ping_interval=10)

sessions = {}
sessions_lock = Lock()

@app.route('/')
def index():
    return app.send_static_file('index.html')

@app.post('/api/new-session')
def new_session():
    sid = str(uuid.uuid4())
    with sessions_lock:
        sessions[sid] = {
            'transcriber': Transcriber(session_id=sid),
            'created_at': time.time(),
        }
    return jsonify({'session_id': sid})

@app.get('/api/download/<fmt>/<session_id>')
def download(fmt, session_id):
    with sessions_lock:
        s = sessions.get(session_id)
    if not s:
        return jsonify({'error': 'invalid session'}), 404

    transcriber = s['transcriber']
    if fmt == 'midi':
        midi_bytes = transcriber.get_final_midi()
        if not midi_bytes:
            return jsonify({'error': 'no midi available'}), 404
        return send_file(io.BytesIO(midi_bytes), mimetype='audio/midi', as_attachment=True, download_name=f'{session_id}.mid')
    if fmt == 'musicxml':
        xml_bytes = transcriber.get_final_musicxml()
        if not xml_bytes:
            return jsonify({'error': 'no musicxml available'}), 404
        return send_file(io.BytesIO(xml_bytes), mimetype='application/vnd.recordare.musicxml+xml', as_attachment=True, download_name=f'{session_id}.musicxml')
    return jsonify({'error': 'unsupported format'}), 400

@socketio.on('connect')
def on_connect():
    emit('connected', {'ok': True})

@socketio.on('join')
def on_join(data):
    session_id = data.get('session_id')
    join_room(session_id)
    with sessions_lock:
        s = sessions.get(session_id)
    if not s:
        emit('error', {'message': 'invalid session'}); return
    emit('status', {'message': 'joined', 'session_id': session_id})


@socketio.on('audio_chunk')
def on_audio_chunk(data):
    """
    Handles incoming audio chunks from the frontend.
    Keeps old interface internally: session_id, chunk, rms_db.
    """

    # Unpack the dict
    session_id = data.get('session_id')
    chunk = data.get('chunk')
    rms_db = data.get('rms_db')

    # Debug logs
    print(f"[DEBUG] on_audio_chunk called for session {session_id}")
    print(f"[DEBUG] Chunk type: {type(chunk)}, length: {len(chunk)}")
    print(f"[DEBUG] RMS dB: {rms_db}")

    # Optional: preview first 16 bytes
    if isinstance(chunk, (bytes, bytearray)):
        preview = chunk[:16]
        print(f"[DEBUG] Chunk preview (first 16): {preview}")

    # --- Existing processing code ---
    # e.g., PCM decode, transcription, etc.
    # Make sure to add debug logs around transcription result
    try:
        # Example: pseudo-code for transcription
        transcription_result = process_chunk(session_id, chunk)  # replace with real function
        if transcription_result:
            print(f"[DEBUG] Transcription result for session {session_id}: {transcription_result}")
            # Emit to frontend if needed
            sio.emit('partial_update', {
                'session_id': session_id,
                'notes_text': transcription_result
            })
    except Exception as e:
        print(f"[ERROR] Processing chunk failed: {e}")


# @socketio.on('audio_chunk')
# def on_audio_chunk(data):
#     session_id = data.get('session_id')
#     raw_chunk = data.get('chunk')
#     rms_db = data.get('rms_db', -60.0)
# 
#     print(f"[DEBUG] Session {session_id} received audio_chunk")
#     print(f"[DEBUG] Type of chunk: {type(raw_chunk)}")
#     if raw_chunk is None:
#         print("[DEBUG] Chunk is None")
#     else:
#         try:
#             print(f"[DEBUG] Chunk length: {len(raw_chunk)}")
#             preview = raw_chunk[:16] if isinstance(raw_chunk, (bytes, bytearray, list)) else raw_chunk
#             print(f"[DEBUG] Chunk preview (first 16): {preview}")
#         except Exception as e:
#             print(f"[DEBUG] Error inspecting chunk: {e}")
# 
#     emit('partial_update', {
#         'session_id': session_id,
#         'notes_text': None,
#         'musicxml': None,
#         'rms_db': rms_db
#     }, to=session_id)


# @socketio.on('audio_chunk')
# def on_audio_chunk(data):
#     session_id = data.get('session_id')
#     b = data.get('chunk')
#     rms_db = data.get('rms_db', -60.0)
# 
#     with sessions_lock:
#         s = sessions.get(session_id)
#     if not s:
#         emit('error', {'message': 'invalid session'})
#         return
# 
#     transcriber: Transcriber = s['transcriber']
# 
#     # Skip very quiet chunks
#     if rms_db < -60:
#         emit('partial_update', {'session_id': session_id, 'rms_db': rms_db})
#         return
# 
#     # Debug logging for troubleshooting
#     print(f"[DEBUG] Received chunk type={type(b)}, length={len(b)} for session {session_id}")
#     print(f"[DEBUG] Chunk preview (first 16): {b[:16]}")
# 
#     try:
#         partial = transcriber.feed_pcm(b, sample_rate=16000, sample_width=2)
#     except Exception as e:
#         print(f"[DEBUG] PCM decode error for session {session_id}: {e}")
#         emit('error', {'message': f'Transcriber error: {e}'})
#         return
# 
#     emit('partial_update', {
#         'session_id': session_id,
#         'notes_text': partial.get('notes_text') if partial else None,
#         'musicxml': partial.get('musicxml') if partial else None,
#         'rms_db': rms_db
#     }, to=session_id)


@socketio.on('stop')
def on_stop(data):
    session_id = data.get('session_id')
    with sessions_lock:
        s = sessions.get(session_id)
    if not s:
        emit('error', {'message': 'invalid session'}); return

    transcriber: Transcriber = s['transcriber']
    final_xml, final_midi = transcriber.finalize()
    emit('final_update', {
        'session_id': session_id,
        'musicxml_available': final_xml is not None,
        'midi_available': final_midi is not None,
    }, to=session_id)

@socketio.on('discard')
def on_discard(data):
    session_id = data.get('session_id')
    with sessions_lock:
        s = sessions.pop(session_id, None)
    if s:
        try:
            s['transcriber'].reset()
        except Exception:
            pass
    emit('status', {'message': 'discarded', 'session_id': session_id})

if __name__ == "__main__":
    socketio.run(app,
                 host="0.0.0.0",
                 port=5000,
                 ssl_context=("certs/cert.pem", "certs/key.pem"))

