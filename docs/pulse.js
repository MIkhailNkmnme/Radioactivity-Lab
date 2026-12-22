'use strict';
const byId = id => document.getElementById(id);
const plot = byId('pulse');
const ctx = plot.getContext('2d');
const fmt = n => n.toFixed(2).replace('.', ',');
const colors = ['#ffca82','#84c8ff','#8ee1b7'];
const samples = [];
let audio, gain, processor, coupled = true, playing = false;
let lastNote, drawPending = false;

function draw() {
  drawPending = false;
  const w = plot.clientWidth, h = plot.clientHeight, ratio = window.devicePixelRatio || 1;
  if (plot.width !== Math.round(w*ratio) || plot.height !== Math.round(h*ratio)) {
    plot.width = Math.round(w*ratio);
    plot.height = Math.round(h*ratio);
  }
  ctx.setTransform(ratio,0,0,ratio,0,0);
  ctx.clearRect(0,0,w,h);
  const radius = Math.min(h*.39,w*.14), cx = radius+7, cy = h/2;
  const left = 2*cx+12;
  const end = samples.at(-1);
  const x = t => w-5 + (w-5-left)*(t-end.time)/16;
  function line(ax,ay,bx,by,color,width=1) {
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.beginPath(); ctx.moveTo(ax,ay); ctx.lineTo(bx,by); ctx.stroke();
  }
  function circle(x,y,r,color,fill=false) {
    ctx.beginPath(); ctx.arc(x,y,r,0,2*Math.PI);
    ctx.fillStyle = ctx.strokeStyle = color;
    ctx.lineWidth = 1;
    if (fill) ctx.fill(); else ctx.stroke();
  }
  circle(cx,cy,radius,'#57717b');
  line(cx-radius,cy,cx+radius,cy,'#30434b');
  line(left,cy,w-5,cy,'#57717b');
  for (let i=0;i<=4;i++) {
    const tick = x(end.time-i*4);
    line(tick,8,tick,h-8,'#30434b');
  }
  for (const s of samples) if (s.note) line(x(s.time),5,x(s.time),h-5,'#f1f5f388',2);
  colors.forEach((color,i) => {
    const px = cx+radius*Math.cos(end.phase[i]), py = cy-radius*Math.sin(end.phase[i]);
    line(cx,cy,px,py,color,1.5);
    circle(px,py,4,color,true);
    ctx.beginPath();
    for (const s of samples) ctx.lineTo(x(s.time),cy-h*.39*Math.sin(s.phase[i]));
    ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.stroke();
    circle(w-5,cy-h*.39*Math.sin(end.phase[i]),3,color,true);
  });
}

function show(s) {
  samples.push(s);
  if (samples.length>321) samples.shift();
  for (const key of ['energy','sync']) {
    byId(key).textContent = fmt(s[key]);
    byId(key+'-bar').value = s[key];
  }
  byId('elapsed').textContent = fmt(s.time)+' с';
  if (s.note) {
    lastNote = s.note.name+' · '+fmt(s.note.hz)+' Гц · '+fmt(s.note.duration)+' с';
    const row = document.createElement('li');
    const note = document.createElement('b');
    note.textContent = fmt(s.time)+' с · '+lastNote;
    row.append(note,'Согласованность '+fmt(s.sync)+' · энергия '+fmt(s.energy));
    const events = byId('events');
    events.prepend(row);
    if (events.children.length>8) events.lastChild.remove();
    statusText();
  }
  if (!drawPending) {
    drawPending = true;
    requestAnimationFrame(draw);
  }
}

function statusText() {
  byId('play').textContent = playing ? 'Ⅱ Пауза' : '▶ Пуск';
  byId('status').textContent = (playing ? 'Идёт расчёт' : processor ? 'Пауза' : 'Нажмите «Пуск»') +
    (lastNote ? ' · Последняя нота · '+lastNote : ' · Без внешнего звука');
}

function reset(link) {
  coupled = link;
  if (processor) {
    processor.port.onmessage = null;
    processor.port.postMessage("stop");
    processor.disconnect();
    processor = null;
  }
  if (playing) start();
  byId('linked').setAttribute('aria-pressed',String(coupled));
  byId('free').setAttribute('aria-pressed',String(!coupled));
  samples.length = 0;
  lastNote = null;
  byId('events').replaceChildren();
  const phase = [0,2,4];
  show({time:0,phase,energy:.2,sync:Math.hypot(1+Math.cos(2)+Math.cos(4),Math.sin(2)+Math.sin(4))/3});
  statusText();
}

function start() {
  processor = new AudioWorkletNode(audio,'pulse-005',{
    numberOfInputs:0,outputChannelCount:[1],processorOptions:{coupled}
  });
  processor.port.onmessage = event => show(event.data);
  processor.connect(gain);
}

function volume() {
  const level = Number(byId('level').value);
  byId('percent').textContent = level+'%';
  if (gain) gain.gain.setTargetAtTime(level/100,audio.currentTime,.01);
}

byId('play').onclick = async () => {
  byId('play').disabled = true;
  try {
    if (!audio) {
      audio = new AudioContext();
      gain = audio.createGain();
      gain.connect(audio.destination);
      volume();
      await audio.resume();
      await audio.audioWorklet.addModule('pulse-engine.js');
    }
    if (playing) await audio.suspend();
    else {
      await audio.resume();
      if (!processor) start();
    }
    playing = !playing;
    statusText();
  } catch {
    if (audio) await audio.close().catch(()=>{});
    audio = gain = processor = null;
    playing = false;
    reset(coupled);
    byId('status').textContent = 'Не удалось запустить звук. Откройте страницу по HTTPS в браузере с AudioWorklet.';
  } finally { byId('play').disabled = false; }
};
byId('level').oninput = volume;
byId('reset').onclick = () => reset(coupled);
byId('linked').onclick = () => { if (!coupled) reset(true); };
byId('free').onclick = () => { if (coupled) reset(false); };
window.addEventListener('resize',draw);
volume();
reset(true);
