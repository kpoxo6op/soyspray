import './style.css'
import { plate } from './plate'
import script from './cues.txt'
import a from './0.mp3'
import b from './1.mp3'
import c from './2.mp3'
import d from './3.mp3'
import e from './4.mp3'
import f from './5.mp3'
import g from './6.mp3'
import h from './7.mp3'

const $ = (s) => document.querySelector(s)
const main = $('main')
const cues = script.trim().split('\n')
const audio = new Audio()
const views = ['Front', 'Right side', 'Back', 'Left side']
const date = (t) => new Date(t).toLocaleString()
let stream,
    entries = [],
    busy = false,
    pending,
    timer,
    run,
    recorder,
    setup = ''
const warn = (message) => ($('aside').textContent = message)
function page(html) {
    clearTimeout(timer)
    if (audio.src !== h) audio.pause()
    stream?.getTracks().forEach((t) => t.stop())
    stream = null
    warn('')
    main.innerHTML = html
    window.scrollTo(0, 0)
}
function lock(value) {
    busy = value
    document
        .querySelectorAll('header button')
        .forEach((el) => (el.disabled = value))
}
window.onbeforeunload = (event) => {
    if (busy || pending) {
        event.preventDefault()
        event.returnValue = true
    }
}
function home() {
    page(`<div class="split"><section><small>01 / Standing assessment</small>
  <h1>Stand as you usually do.</h1>
  <p>Face the camera. Follow three spoken turns. The preview disappears so you can forget the lens.</p>
  <div class="row"><button class="primary" id="setup">Set up camera</button><button id="listen">Hear a cue</button></div>
  <p>About a minute · No microphone</p></section>${plate}</div>
  <footer>Start with a draft. It stays in your private archive and out of baseline comparisons.</footer>
  <details><summary>Match the setup next time</summary><ol>
  <li>Keep the tripod fixed. Mark a separate standing spot for the full body. Record the lens setting, distance and lens height. Keep the camera level and centred.</li>
  <li>Leave room above your head and below both feet. Use even light, a plain background and similar fitted clothing each time.</li>
  <li>Place a small dot straight ahead at eye height on each wall. Keep the dots and your foot marks in place. Repeat at a similar time of day.</li></ol></details>
  <details><summary>How to avoid posing</summary><p>Step onto the mark as if waiting in line. Look towards the dot in front of you. Leave your knees, shoulders and chin alone. Let your breath find its own rhythm. If you catch yourself posing, walk away and start again another time.</p>
  <p>The drawings show framing only. There’s no shape to copy. A surface view cannot diagnose muscle weakness or measure the bones of your spine.</p></details>
  <details><summary>What you’ll hear</summary><ol>${cues.map((s, i) => `<li>${i === 6 ? 'Optional · ' : ''}${s}</li>`).join('')}</ol></details>`)
    $('#setup').onclick = camera
    $('#listen').onclick = () => speak(1)
}
function speak(i) {
    audio.src = [a, b, c, d, e, f, g, h][i]
    return audio
        .play()
        .catch(() =>
            warn('Sound unavailable. Check the speaker before turning away.'),
        )
}
async function camera() {
    page(`<div class="split"><section><small>02 / Framing</small><h2>Check the whole frame</h2>
  <video autoplay muted playsinline></video><output></output><select aria-label="Camera"></select>
  <p>Check your feet and head. Mark the floor and put a dot at eye height in each direction. Test the sound before you step away.</p>
  <button id="sound">Play voice cue</button></section>
  <section><label>Take<select id="kind"><option>Draft</option><option>Baseline</option><option>Follow-up</option></select></label>
  <label>Setup and how you feel<textarea rows="3" maxlength="2000" placeholder="Lens, height, distance, lighting, energy today"></textarea></label>
  <label><input id="reach" type="checkbox"> Include one easy arm raise at the end</label>
  <p>Skip it if exertion might trigger symptoms. Stop if you feel unwell, dizzy, breathless or in pain. You can simply sit down and let the timer finish.</p>
  <button class="primary" id="start" disabled>Record with voice cues</button>
  <p>Recording saves automatically to the cluster. Use Space or Stop to keep a partial take.</p></section></div>`)
    $('textarea').value = setup
    $('#sound').onclick = () => speak(1)
    const devices = $('select'),
        start = $('#start')
    async function open() {
        start.disabled = devices.disabled = true
        stream?.getTracks().forEach((t) => t.stop())
        try {
            const media = await navigator.mediaDevices.getUserMedia({
                video: {
                    deviceId: devices.value
                        ? { exact: devices.value }
                        : undefined,
                    width: { ideal: 1920 },
                    height: { ideal: 1080 },
                },
                audio: false,
            })
            if (!devices.isConnected) {
                media.getTracks().forEach((t) => t.stop())
                return
            }
            stream = media
            $('video').srcObject = stream
            const track = stream.getVideoTracks()[0],
                settings = track.getSettings()
            $('output').textContent =
                settings.width +
                ' × ' +
                settings.height +
                ' · ' +
                Math.round(settings.frameRate) +
                ' fps'
            devices.replaceChildren(
                ...(await navigator.mediaDevices.enumerateDevices())
                    .filter((x) => x.kind === 'videoinput')
                    .map((x) => new Option(x.label, x.deviceId)),
            )
            devices.value = settings.deviceId
            start.disabled = !window.MediaRecorder
            warn(
                start.disabled
                    ? 'Use Chrome with video recording enabled.'
                    : '',
            )
        } catch {
            warn(
                'Camera unavailable. Connect a webcam or capture feed, allow camera access and retry. A DSLR in photo transfer mode won’t appear here.',
            )
        } finally {
            devices.disabled = false
        }
    }
    devices.onchange = open
    start.onclick = record
    await open()
}
function record() {
    const track = stream.getVideoTracks()[0],
        { width, height, frameRate } = track.getSettings()
    const info = {
        kind: $('#kind').value,
        notes: $('textarea').value,
        camera: track.label,
        width,
        height,
        frameRate,
        protocol: 1,
        started: new Date().toISOString(),
        timeline: [],
        frames: [],
        reach: $('#reach').checked,
    }
    setup = info.notes
    const chunks = []
    try {
        recorder = new MediaRecorder(stream, { videoBitsPerSecond: 6000000 })
        recorder.ondataavailable = (ev) => {
            if (ev.data.size) chunks.push(ev.data)
        }
        recorder.start(1000)
    } catch {
        warn('Recording unavailable. Try Chrome and check the camera feed.')
        return
    }
    lock(true)
    const zero = performance.now(),
        elapsed = () => Math.round(performance.now() - zero)
    const parts = {}
    const video = $('video')
    // Reparenting the preview pauses playback in Chromium. Pull each still
    // directly from the track, independent of the hidden preview.
    const camera = window.ImageCapture ? new ImageCapture(track) : null
    video.hidden = true
    for (const child of [...main.children]) {
        if (!child.contains(video)) child.remove()
        else child.hidden = true
    }
    async function still() {
        const frame = camera ? await camera.grabFrame() : video
        const canvas = document.createElement('canvas')
        canvas.width = frame.videoWidth || frame.width
        canvas.height = frame.videoHeight || frame.height
        canvas.getContext('2d').drawImage(frame, 0, 0)
        if (camera) frame.close()
        return new Promise((resolve) => canvas.toBlob(resolve))
    }
    main.insertAdjacentHTML(
        'beforeend',
        '<section class="stage"><small>● Recording</small><h1 aria-live="polite"></h1><button class="primary" id="stop">Stop &amp; save</button></section>',
    )
    const sequence = [
        [0, 11],
        [1, 10, 0],
        [2, 8],
        [3, 9, 1],
        [4, 14, 2],
        [5, 14, 3],
    ]
    if (info.reach) sequence.push([6, 17])
    function stop(reason) {
        if (!run) return
        run = null
        clearTimeout(timer)
        info.end = reason
        info.durationMs = elapsed()
        if (reason === 'complete') speak(7)
        else audio.pause()
        $('#stop').disabled = true
        if (recorder.state !== 'inactive') recorder.stop()
    }
    run = stop
    recorder.onstop = () => {
        if (run) stop('interrupted')
        stream.getTracks().forEach((t) => t.stop())
        if (chunks.length)
            parts[
                recorder.mimeType.includes('mp4') ? 'take.mp4' : 'take.webm'
            ] = new Blob(chunks, { type: recorder.mimeType })
        else info.end = 'no video'
        pending = { info, parts }
        save()
    }
    recorder.onerror = () => stop('recorder error')
    track.onended = () => stop('camera disconnected')
    $('#stop').onclick = () => stop('stopped')
    function next() {
        if (!sequence.length) return stop('complete')
        const [i, seconds, view] = sequence.shift()
        info.timeline.push({ ms: elapsed(), cue: cues[i] })
        $('h1').textContent = cues[i]
        speak(i)
        timer = setTimeout(
            () => {
                if (view !== undefined) {
                    const ms = elapsed()
                    const file = view + '.png'
                    parts[file] = still().then((blob) => {
                        if (blob) info.frames.push({ ms, file, view: views[view] })
                        return blob
                    }).catch(() => null)
                }
                timer = setTimeout(next, 1000)
            },
            seconds * 1000 - 1000,
        )
    }
    next()
}
window.addEventListener('keydown', (e) => {
    if (run && e.code === 'Space') {
        e.preventDefault()
        run('stopped')
    }
})
document.addEventListener('visibilitychange', () => {
    if (document.hidden) run?.('tab hidden')
})
async function request(path, opts = {}) {
    const r = await fetch(path, {
        ...opts,
        cache: 'no-store',
        redirect: 'error',
    })
    if (!r.ok || !r.headers.get('content-type')?.includes('application/json'))
        throw Error('Archive unavailable')
    return r.json()
}
async function save() {
    lock(true)
    main.innerHTML =
        '<h2>Saving to the cluster…</h2><p>Keep this tab open until the archive confirms.</p>'
    try {
        const { info, parts } = pending
        const files = [],
            sizes = {}
        for (const [name, value] of Object.entries(parts)) {
            const file = await value
            if (file) {
                sizes[name] = file.size
                files.push(file)
            }
        }
        const body = new Blob([
            JSON.stringify({ ...info, parts: sizes }) + '\n',
            ...files,
        ])
        const saved = await request('entries', {
            method: 'POST',
            body,
            headers: { 'X-Posture': '1' },
        })
        pending = null
        lock(false)
        entries.push(saved)
        historyPage(saved)
    } catch {
        main.innerHTML =
            '<h2>Save unconfirmed</h2><p>Keep this tab open. Check the connection or renew your sign-in in another tab. A retry may create a duplicate.</p><button class="primary">Retry save</button>'
        $('main button').onclick = save
    }
}
function title(x) {
    return (
        x.kind +
        ' · ' +
        date(x.started) +
        (x.end && x.end !== 'complete' ? ' · ' + x.end : '')
    )
}
async function historyPage(current) {
    page('<h2>Opening history…</h2>')
    const token = $('h2')
    try {
        entries = await request('entries')
    } catch {
        warn('Cannot refresh history. Reopen the page to sign in.')
    }
    if (!token.isConnected) return
    main.innerHTML = `<small>Private archive / Kubernetes</small><h2>Session history</h2>
    <select aria-label="Session" id="session"></select><section id="review"></section>
    <details><summary>Add a log entry</summary>
    <label>Type<select id="type"><option>Session notes</option><option>Exercise</option><option>Delayed symptoms</option><option>Measurement</option></select></label>
    <label>Details<textarea maxlength="4000" rows="4" placeholder="Activity, dose, effort, symptoms later that day or over the next two days"></textarea></label>
    <button id="log" class="primary">Save entry</button></details>
    <footer><a download="posture.json" href="entries">Export full timeline (JSON)</a></footer>`
    const list = $('#session')
    for (const item of [...entries].reverse())
        list.add(new Option(title(item), item.id))
    if (current) list.value = current.id
    function review() {
        const item = entries.find((x) => x.id === list.value)
        const root = $('#review')
        root.replaceChildren()
        if (!item) {
            root.textContent = 'No takes yet. Start with a draft.'
            return
        }
        const notes = document.createElement('p')
        notes.textContent = [
            item.camera,
            item.width && item.width + ' × ' + item.height,
            item.notes,
        ]
            .filter(Boolean)
            .join(' · ')
        root.append(notes)
        if (item.parent) {
            const link = document.createElement('button')
            link.textContent = 'View linked session'
            link.onclick = () => {
                list.value = item.parent
                review()
            }
            root.append(link)
        }
        const movie = Object.keys(item.parts).find((x) =>
            /^take\.(mp4|webm)$/.test(x),
        )
        if (movie) {
            const video = document.createElement('video')
            video.controls = true
            video.playsInline = true
            video.preload = 'none'
            video.src = item.id + '/' + movie
            root.append(video)
            const slow = document.createElement('button')
            slow.textContent = 'Half speed'
            slow.onclick = () => {
                video.playbackRate = video.playbackRate === 1 ? 0.5 : 1
                slow.textContent =
                    video.playbackRate === 1 ? 'Half speed' : 'Normal speed'
            }
            root.append(slow)
        }
        if (movie && item.frames?.length !== 4) {
            root.append('Incomplete stills. Check the original video before comparing.')
        }
        if (item.frames?.length) {
            root.insertAdjacentHTML(
                'beforeend',
                `<article><h2>Match the same view</h2>
      <div class="row"><label>View<select id="view"></select></label><label>Compare with<select id="other"><option value="">This take only</option></select></label></div>
      <div class="compare"></div><p>Check the foot marks, framing and gaze before comparing. Drafts can be selected manually.</p></article>`,
            )
            const other = $('#other'),
                view = $('#view')
            for (const frame of item.frames)
                if (item.parts[frame.file])
                    view.add(new Option(frame.view, frame.file))
            for (const x of entries)
                if (x.id !== item.id && x.frames?.length)
                    other.add(new Option(title(x), x.id))
            const baseline = entries.find(
                (x) =>
                    x.kind === 'Baseline' &&
                    x.end === 'complete' &&
                    x.frames?.length === 4,
            )
            if (baseline && item.kind === 'Follow-up') other.value = baseline.id
            function draw() {
                const box = $('.compare')
                box.replaceChildren()
                for (const x of [
                    entries.find((y) => y.id === other.value),
                    item,
                ].filter(Boolean)) {
                    const fig = document.createElement('figure')
                    const caption = document.createElement('figcaption')
                    caption.textContent = title(x)
                    fig.append(caption)
                    if (x.parts[view.value]) {
                        const img = new Image()
                        img.src = x.id + '/' + view.value
                        img.alt = view.selectedOptions[0].text
                        fig.append(img)
                    } else fig.append('View missing')
                    box.append(fig)
                }
            }
            view.onchange = other.onchange = draw
            draw()
        }
        const links = document.createElement('div')
        links.className = 'row'
        for (const name of [...Object.keys(item.parts), 'entry.json']) {
            const link = document.createElement('a')
            link.href = item.id + '/' + name
            link.download = item.id + '-' + name
            link.textContent =
                item.frames?.find((x) => x.file === name)?.view || name
            links.append(link)
        }
        root.append(links)
        for (const x of entries.filter((x) => x.parent === item.id)) {
            const note = document.createElement('article')
            note.textContent = title(x) + ' · ' + x.notes
            root.append(note)
        }
    }
    list.onchange = review
    review()
    $('#log').onclick = () => {
        const notes = $('textarea').value.trim()
        if (!notes) return warn('Add details first.')
        const selected = entries.find((x) => x.id === list.value)
        pending = {
            info: {
                kind: $('#type').value,
                started: new Date().toISOString(),
                notes,
                parent: selected?.parent || selected?.id,
            },
            parts: {},
        }
        save()
    }
}
$('#new').onclick = home
$('#history').onclick = () => historyPage()
home()
