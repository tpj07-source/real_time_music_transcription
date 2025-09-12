import os
import io
import time
import uuid
import struct
from threading import Lock
from flask import Flask, send_file, request, jsonify, current_app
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
    session_id = data.get('session_id')
    chunk = data.get('chunk')
    rms_db = data.get('rms_db')

    if session_id not in sessions:
        print(f"[WARN] Session {session_id} not found")
        return

    transcriber = sessions[session_id]['transcriber']

    print(f"[DEBUG] on_audio_chunk called for session {session_id}")
    print(f"[DEBUG] Chunk type: {type(chunk)}, length: {len(chunk)}")
    print(f"[DEBUG] RMS dB: {rms_db}")
    print(f"[DEBUG] Chunk preview (first 16 bytes): {chunk[:16]}")

    # Feed the PCM chunk into the transcriber
    result = transcriber.feed_pcm(bytes(chunk), sample_rate=16000, sample_width=2)

    if result:
        notes_text = result.get('notes_text', '')
        musicxml = result.get('musicxml', '')

        emit('partial_update', {
            'session_id': session_id,
            'notes_text': notes_text,
            'musicxml': musicxml,
            'rms_db': rms_db
        }, to=request.sid)



# @socketio.on("audio_chunk")
# def on_audio_chunk(data):
#     """
#     Handle incoming audio chunk from frontend.
#     Interface:
#     data = {
#         "session_id": str,
#         "chunk": bytes (Uint8Array from JS),
#         "rms_db": float
#     }
#     """
#     session_id = data.get("session_id")
#     chunk = data.get("chunk")
#     rms_db = data.get("rms_db")
# 
#     if not session_id or chunk is None:
#         print("[ERROR] on_audio_chunk missing session_id or chunk")
#         return
# 
#     print(f"[DEBUG] on_audio_chunk called for session {session_id}")
#     print(f"[DEBUG] Chunk type: {type(chunk)}, length: {len(chunk)}")
#     print(f"[DEBUG] RMS dB: {rms_db}")
#     print(f"[DEBUG] Chunk preview (first 16 bytes): {chunk[:16]}")
# 
#     transcriber = session_transcribers.get(session_id)
#     if not transcriber:
#         print(f"[ERROR] No transcriber for session {session_id}")
#         return
# 
#     # Feed PCM to transcriber and get partial transcription
#     result = transcriber.feed_pcm(chunk, sample_rate=16000, sample_width=2)
#     if result:
#         notes_text = result.get("notes_text", "")
#         musicxml = result.get("musicxml", "")
# 
#         # Emit partial update to frontend
#         socketio.emit(
#             "partial_update",
#             {
#                 "session_id": session_id,
#                 "notes_text": notes_text,
#                 "musicxml": musicxml,
#                 "rms_db": rms_db,
#             },
#         )
#         print(f"[DEBUG] Partial update emitted for session {session_id}: {notes_text}")
# 
# 
# 
# @socketio.on('audio_chunk')
# def on_audio_chunk(data):
#     session_id = data.get('session_id')
#     chunk = data.get('chunk')
#     rms_db = data.get('rms_db')
#     sample_rate = data.get('sample_rate', 16000)
#     sample_width = data.get('sample_width', 2)
# 
#     print(f"[DEBUG] on_audio_chunk called for session {session_id}")
#     print(f"[DEBUG] Chunk type: {type(chunk)}, length: {len(chunk)}")
#     print(f"[DEBUG] RMS dB: {rms_db}")
#     print(f"[DEBUG] Chunk preview (first 16 bytes): {chunk[:16]}")
# 
#     if chunk is None or rms_db is None:
#         print(f"[ERROR] Missing chunk or rms_db in data: {data.keys()}")
#         return
# 
#     # Create transcriber if not exists
#     if session_id not in transcribers:
#         transcribers[session_id] = Transcriber(session_id)
# 
#     transcriber = transcribers[session_id]
# 
#     try:
#         # Feed PCM to the transcriber
#         result = transcriber.feed_pcm(chunk, sample_rate=sample_rate, sample_width=sample_width)
# 
#         # Emit partial update if we have notes
#         if result and result.get('notes_text'):
#             socketio.emit('partial_update', {
#                 'session_id': session_id,
#                 'notes_text': result['notes_text'],
#                 'rms_db': rms_db
#             })
#             print(f"[DEBUG] Partial update emitted for session {session_id}: {result['notes_text']}")
# 
#     except Exception as e:
#         print(f"[ERROR] Processing chunk failed: {e}")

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

