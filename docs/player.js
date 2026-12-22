const audio = document.querySelector('audio');
const play = document.querySelector('#play');
const slider = document.querySelector('input');
const canvas = document.querySelector('canvas');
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
audio.addEventListener('play', closeVideo);
waveform().catch(nativeControls);
