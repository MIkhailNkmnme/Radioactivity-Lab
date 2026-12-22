const audio = document.querySelector('audio');
const play = document.querySelector('#play');
const slider = document.querySelector('input');
const canvas = document.querySelector('#record-panel canvas');
const clock = document.querySelector('#elapsed');
const transport = document.querySelector('.transport');

function nativeControls() {
  transport.hidden = true;
  audio.hidden = false;
}

async function waveform() {
  const response = await fetch(audio.src);
  if (!response.ok) return;
  // demo_audio.write produces mono 16-bit PCM with a 44-byte WAV header.
  const bytes = await response.arrayBuffer();
  if (bytes.byteLength !== 44 + 16000 * 16 * 2) return;
  if (!audio.paused || audio.currentTime) return;
  audio.preload = "metadata";
  audio.src = URL.createObjectURL(new Blob([bytes], {type: "audio/wav"}));
  const samples = new Int16Array(bytes, 44);
  const ctx = canvas.getContext('2d');
  let peaks = [];
  function draw() {
    const pos = Number(slider.value) / Number(slider.max);
    const w = canvas.clientWidth, h = canvas.clientHeight;
    ctx.clearRect(0, 0, w, h);
    peaks.forEach((v, i) => {
      const height = Math.max(2, v * (h - 4));
      ctx.fillStyle = i / peaks.length < pos ? '#8ee1b7' : '#5f9397';
      ctx.fillRect(i * w / peaks.length, (h - height) / 2, 2, height);
    });
    ctx.fillStyle = '#f4fff9';
    ctx.fillRect(pos * (w - 2), 0, 2, h);
    clock.textContent = '0:' + String(Math.floor(slider.value)).padStart(2, '0');
  }
  function resize() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const scale = window.devicePixelRatio || 1;
    canvas.width = w * scale;
    canvas.height = h * scale;
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    const count = Math.max(1, Math.floor(w / 4));
    peaks = Array(count).fill(0);
    for (let i = 0; i < samples.length; i++) {
      const bin = Math.floor(i * count / samples.length);
      peaks[bin] = Math.max(peaks[bin], Math.abs(samples[i]));
    }
    const max = Math.max(1, ...peaks);
    peaks = peaks.map(p => p / max);
    draw();
  }
  const sync = () => {
    slider.value = audio.currentTime;
    play.querySelector('path').setAttribute('d', audio.paused ? 'M8 4 L26 15 8 26 Z' : 'M6 4h6v22H6z M18 4h6v22h-6z');
    play.setAttribute('aria-label', audio.paused ? 'Слушать Дыхание' : 'Пауза');
    draw();
  };
  play.onclick = () => audio.paused ? audio.play().catch(nativeControls) : audio.pause();
  slider.oninput = () => {audio.currentTime = Number(slider.value); draw();};
  for (const event of ['timeupdate','play','pause','ended','seeked']) audio.addEventListener(event, sync);
  audio.hidden = true;
  transport.hidden = false;
  new ResizeObserver(resize).observe(canvas);
  resize();
  sync();
}

const recordMode = document.querySelector('#record-mode');
const liveMode = document.querySelector('#live-mode');
const livePanel = document.querySelector('#live-panel');
const livePlay = document.querySelector('#live-play');
const liveState = document.querySelector('#live-state');
const liveClock = document.querySelector('#live-clock');
const liveGraph = livePanel.querySelector('.track canvas');
const meter = new Float32Array(16 * 20);
let live = null;

function drawLive() {
  const w = liveGraph.clientWidth, h = liveGraph.clientHeight;
  if (!w || !h) return;
  const scale = window.devicePixelRatio || 1;
  const ctx = liveGraph.getContext('2d');
  if (liveGraph.width !== Math.round(w * scale) || liveGraph.height !== Math.round(h * scale)) {
    liveGraph.width = Math.round(w * scale);
    liveGraph.height = Math.round(h * scale);
  }
  ctx.setTransform(scale, 0, 0, scale, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const count = Math.min(meter.length, Math.floor(w / 4));
  for (let i = 0; i < count; i++) {
    let peak = 0;
    for (let j = Math.floor(i * meter.length / count); j < Math.floor((i+1) * meter.length / count); j++) {
      peak = Math.max(peak, meter[j]);
    }
    // Maximum gain of the generator is 0.105.
    const height = Math.max(2, peak / .105 * (h - 4));
    ctx.fillStyle = peak ? '#8ee1b7' : '#5f9397';
    ctx.fillRect(i * w / count, (h - height) / 2, 2, height);
  }
}

function stopLive(message = 'Остановлено') {
  if (!live) return;
  const {context, node, volume} = live;
  live = null;
  if (node) node.port.onmessage = null;
  if (volume && context.state === 'running') {
    const now = context.currentTime;
    volume.gain.cancelScheduledValues(now);
    volume.gain.setValueAtTime(volume.gain.value, now);
    volume.gain.linearRampToValueAtTime(0, now + .025);
    setTimeout(() => context.close(), 75);
  } else {
    context.close();
  }
  livePlay.querySelector('path').setAttribute('d', 'M8 4 L26 15 8 26 Z');
  livePlay.setAttribute('aria-label', 'Запустить живое дыхание');
  liveState.textContent = message;
}

async function startLive() {
  if (live) return;
  audio.pause();
  closeVideo();
  meter.fill(0);
  scope.reset();
  liveClock.textContent = '0:00';
  drawLive();
  let context;
  try {
    context = new AudioContext({sampleRate: 16000});
  } catch {
    try {
      context = new AudioContext();
    } catch {
      liveState.textContent = 'Браузер не поддерживает живой звук';
      return;
    }
  }
  const session = live = {context};
  livePlay.querySelector('path').setAttribute('d', 'M6 6h18v18H6z');
  livePlay.setAttribute('aria-label', 'Остановить живое дыхание');
  liveState.textContent = 'Запуск…';
  try {
    if (!context.audioWorklet) {
      stopLive('Для синтеза нужен браузер с AudioWorklet и HTTPS');
      return;
    }
    await Promise.all([context.resume(), context.audioWorklet.addModule('breath.js?v=3')]);
    if (live !== session) return;
    const node = session.node = new AudioWorkletNode(context, 'breath-001', {
      numberOfInputs: 0, numberOfOutputs: 1, outputChannelCount: [1]
    });
    const volume = session.volume = context.createGain();
    node.onprocessorerror = () => {
      if (live === session) stopLive('Сбой синтеза. Запустите снова.');
    };
    node.port.onmessage = ({data}) => {
      if (live !== session) return;
      const seconds = Math.floor(data.seconds);
      liveClock.textContent = Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
      meter.copyWithin(0, 1);
      meter[meter.length - 1] = data.peak;
      scope.update(data, context.sampleRate);
      if (!document.hidden) drawLive();
    };
    volume.gain.setValueAtTime(0, context.currentTime);
    volume.gain.linearRampToValueAtTime(1, context.currentTime + .025);
    node.connect(volume).connect(context.destination);
    const status = () => {
      if (live === session) liveState.textContent = context.state === 'running' ? 'Синтез · без ограничения' : 'Звук приостановлен браузером';
    };
    context.onstatechange = status;
    status();
  } catch {
    if (live === session) stopLive('Синтез не запустился. Попробуйте снова.');
  }
}

function selectMode(isLive) {
  liveMode.setAttribute('aria-pressed', String(isLive));
  recordMode.setAttribute('aria-pressed', String(!isLive));
  document.querySelector('#record-panel').hidden = isLive;
  document.querySelector('#record-note').hidden = isLive;
  livePanel.hidden = !isLive;
  document.querySelector('#live-note').hidden = !isLive;
}

livePlay.onclick = () => live ? stopLive() : startLive();
liveMode.onclick = () => {
  selectMode(true);
  startLive();
};
recordMode.onclick = () => {
  if (livePanel.hidden) return;
  const wasPlaying = Boolean(live);
  stopLive();
  selectMode(false);
  if (wasPlaying) audio.play().catch(nativeControls);
};
window.addEventListener('pagehide', () => {stopLive(); audio.pause();});
window.addEventListener('resize', drawLive);
document.querySelector('.modes').hidden = false;
if (location.hash === '#live') {
  selectMode(true);
  drawLive();
}

let frame;
function closeVideo() {
  if (!frame) return;
  const button = frame.previousElementSibling.querySelector('.watch');
  button.textContent = button.dataset.label;
  frame.remove();
  frame = null;
}

for (const link of document.querySelectorAll('.watch')) {
  link.dataset.label = link.textContent;
  link.onclick = event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const actions = link.parentElement;
    const open = frame && frame.previousElementSibling === actions;
    closeVideo();
    if (open) return;
    stopLive();
    audio.pause();
    frame = document.createElement('iframe');
    frame.title = actions.parentElement.querySelector('h3').textContent;
    frame.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen';
    frame.referrerPolicy = 'strict-origin-when-cross-origin';
    frame.src = 'https://www.youtube-nocookie.com/embed/' + link.dataset.id + '?autoplay=1';
    actions.after(frame);
    link.textContent = 'Закрыть плеер';
    frame.scrollIntoView({block:'nearest'});
  };
}
audio.addEventListener('play', () => {
  if (!livePanel.hidden) audio.pause();
  else closeVideo();
});
waveform().catch(nativeControls);
