let socket;
let sessionId;
let mediaRecorder;
const osmdContainer = document.getElementById("sheet");
const osmd = new opensheetmusicdisplay.OpenSheetMusicDisplay(osmdContainer, {
    autoResize: true,
    drawingParameters: "compacttight"
});
// let osmd = new opensheetmusicdisplay.OpenSheetMusicDisplay("sheet", {
//     autoResize: true,
//     drawingParameters: "compacttight"
// });

// # let osmd = new opensheetmusicdisplay.OpenSheetMusicDisplay("sheet", {
// #     autoResize: true
// # });

const recordBtn = document.getElementById('recordBtn');
const stopBtn = document.getElementById('stopBtn');
const discardBtn = document.getElementById('discardBtn');
const notesEl = document.getElementById('notes');
const statusEl = document.getElementById('status');
const micLevelEl = document.getElementById('micLevel');
const sheetEl = document.getElementById('sheet');

function setStatus(msg) {
    console.log(msg);
    statusEl.textContent = msg;
}

async function initSession() {
    const res = await fetch('/api/new-session', { method: 'POST' });
    const data = await res.json();
    sessionId = data.session_id;
}

async function startSocket() {
    socket = io();

    socket.on('connect', () => setStatus('Connected to server'));

    socket.on('partial_update', data => {
        if (!data) return;

        if (data.notes_text) notesEl.textContent = data.notes_text;
        if (data.musicxml) renderSheet(data.musicxml);

        if (data.rms_db !== undefined) {
            const level = Math.max(0, Math.min(100, (data.rms_db + 60) * 1.66));
            micLevelEl.style.width = `${level}%`;
        }
    });

    socket.on('final_update', data => setStatus('Final result ready'));
    socket.on('status', data => setStatus(data.message));
    socket.on('error', data => setStatus(`Error: ${data.message}`));
}

// function renderSheet(xml) {
//     osmd.load(xml).then(() => {
//         osmd.render();
// 
//         // Use a timeout to ensure rendering is fully applied
//         setTimeout(() => {
//             const container = document.getElementById('sheet');
//             container.scrollTop = container.scrollHeight; // scroll to bottom
//         }, 50); // 50ms delay is usually enough
//     }).catch(err => console.error("OSMD render error:", err));
// }

// function renderSheet(xml) {
//     osmd.load(xml).then(() => {
//         osmd.render();
// 
//         // Force browser reflow so the scrollHeight is accurate
//         const container = document.getElementById('sheet');
//         container.style.display = 'none';
//         container.offsetHeight; // trigger reflow
//         container.style.display = '';
// 
//         // Now scroll to bottom
//         container.scrollTop = container.scrollHeight;
// 
//         // Alternatively, repeat scroll a few times in next frames
//         requestAnimationFrame(() => { container.scrollTop = container.scrollHeight; });
//         requestAnimationFrame(() => { container.scrollTop = container.scrollHeight; });
//     }).catch(err => console.error("OSMD render error:", err));
// }
// 
function renderSheet(xml) {
    osmd.load(xml).then(() => {
        osmd.render();

        // scroll the container, not the inner sheet div
        const container = document.getElementById('sheet-container');
        container.scrollTop = container.scrollHeight;
    }).catch(err => console.error("OSMD render error:", err));
}



async function startRecording() {
    await initSession();
    await startSocket();

    try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const audioContext = new AudioContext();
        const source = audioContext.createMediaStreamSource(stream);
        const processor = audioContext.createScriptProcessor(4096, 1, 1);

        source.connect(processor);
        processor.connect(audioContext.destination);

        processor.onaudioprocess = (e) => {
            const input = e.inputBuffer.getChannelData(0);
            const buf = new ArrayBuffer(input.length * 2);
            const view = new DataView(buf);
            let sumSquares = 0;

            for (let i = 0; i < input.length; i++) {
                let s = Math.max(-1, Math.min(1, input[i]));
                view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
                sumSquares += s * s;
            }

            const rms = Math.sqrt(sumSquares / input.length);
            const rms_db = 20 * Math.log10(rms + 1e-8);

            socket.emit('audio_chunk', {
                session_id: sessionId,
                mime: 'audio/raw',
                chunk: new Uint8Array(buf),
                rms_db: rms_db
            });
        };

        setStatus('Recording…');
        recordBtn.disabled = true;
        stopBtn.disabled = false;
        discardBtn.disabled = false;

    } catch (err) {
        setStatus('Microphone access denied or unavailable');
        console.error('Microphone error:', err);
    }
}

function stopRecording() {
    if (socket) socket.emit('stop', { session_id: sessionId });
    setStatus('Processing final result…');
}

function discardSession() {
    if (socket) socket.emit('discard', { session_id: sessionId });
    recordBtn.disabled = false;
    stopBtn.disabled = true;
    discardBtn.disabled = true;
    notesEl.textContent = '';
    sheetEl.innerHTML = '';
    micLevelEl.style.width = '0%';
}

document.getElementById('recordBtn').addEventListener('click', startRecording);
document.getElementById('stopBtn').addEventListener('click', stopRecording);
document.getElementById('discardBtn').addEventListener('click', discardSession);

document.getElementById('downloadMusicXML').addEventListener('click', () => {
    if (!sessionId) return;
    window.open(`/api/download/musicxml/${sessionId}`);
});
document.getElementById('downloadMIDI').addEventListener('click', () => {
    if (!sessionId) return;
    window.open(`/api/download/midi/${sessionId}`);
});

