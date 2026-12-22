// The graph has its own clock. Freezing it never stops the sound or the meter.
const scope = (() => {
  const graph = document.querySelector('#signals');
  const ctx = graph.getContext('2d');
  const waveButton = document.querySelector('#wave-view');
  const frequencyButton = document.querySelector('#hz-view');
  const hold = document.querySelector('#hold');
  const values = [document.querySelector('#first-hz'), document.querySelector('#second-hz')];
  const colors = values.map(v => getComputedStyle(v).color);
  const frequencyCount = 4 * 200;
  const history = new Float32Array((frequencyCount + 10) * 2);
  let latest = null, frozen = null, frequencies = false;

  function draw() {
    const width = graph.clientWidth, height = graph.clientHeight;
    if (!width || !height) return;
    const scale = window.devicePixelRatio || 1;
    if (graph.width !== Math.round(width * scale) || graph.height !== Math.round(height * scale)) {
      graph.width = Math.round(width * scale);
      graph.height = Math.round(height * scale);
    }
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const left = frequencies ? 30 : 1;
    const top = 10, w = width - left - 1, h = height - 36;
    ctx.font = '12px system-ui';
    ctx.fillStyle = '#abbfc7';
    ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const x = left + w * i / 4, y = top + h * i / 4;
      ctx.textAlign = i === 0 ? 'left' : i === 4 ? 'right' : 'center';
      ctx.fillText(frequencies ? (i === 4 ? '0 с' : '−' + (4 - i)) : (i === 4 ? '20 мс' : i * 5), x, height - 4);
      if (frequencies) {
        ctx.textAlign = 'left';
        ctx.fillText(270 - i * 50, 0, y + 4);
      }
      ctx.strokeStyle = '#284049';
      ctx.beginPath();
      ctx.moveTo(x, top);
      ctx.lineTo(x, top + h);
      ctx.stroke();
      ctx.strokeStyle = i === 2 && !frequencies ? '#48616b' : '#284049';
      ctx.beginPath();
      ctx.moveTo(left, y);
      ctx.lineTo(left + w, y);
      ctx.stroke();
    }
    const data = frozen || latest;
    if (!data) return;
    const points = frequencies ? data.history : data.waves;
    // Trigger on wave 1 rising through zero. End both views at the same
    // instant (rounded to the nearest 5 ms frequency measurement).
    const waveCount = Math.round(data.rate * .02);
    let trigger = data.waves.length / 2 - waveCount;
    while (trigger > 0 && !(data.waves[2*trigger - 2] <= 0 && data.waves[2*trigger] > 0)) trigger--;
    const lastBin = Math.round((trigger + waveCount) * 200 / data.rate) - 1;
    const first = frequencies ? lastBin + 1 : trigger;
    const count = frequencies ? frequencyCount : waveCount;
    for (let channel = 0; channel < 2; channel++) {
      values[channel].textContent = Math.round(data.hz[2 * lastBin + channel]);
      ctx.strokeStyle = colors[channel];
      ctx.lineWidth = 2;
      ctx.lineJoin = 'round';
      ctx.beginPath();
      for (let j = 0; j < count; j++) {
        const v = points[2 * (first + j) + channel];
        if (frequencies && !v) continue;
        const y = frequencies ? (270 - v) / 200 : .5 - v / 1.4;
        ctx.lineTo(left + w * j / (count - 1), top + h * y);
      }
      ctx.stroke();
    }
  }

  function toggleFreeze() {
    if (!latest) return;
    frozen = frozen ? null : {...latest, history: history.slice()};
    hold.textContent = frozen ? 'Продолжить' : 'Стоп-кадр';
    draw();
  }

  function select(hz) {
    frequencies = hz;
    waveButton.setAttribute('aria-pressed', String(!hz));
    frequencyButton.setAttribute('aria-pressed', String(hz));
    graph.setAttribute('aria-label', hz ? 'Частоты двух колебаний за 4 секунды, Гц' : 'Две волны за 20 миллисекунд');
    draw();
  }

  waveButton.onclick = () => select(false);
  frequencyButton.onclick = () => select(true);
  hold.onclick = toggleFreeze;
  new ResizeObserver(draw).observe(graph);

  return {
    reset() {
      latest = frozen = null;
      hold.disabled = true;
      hold.textContent = 'Стоп-кадр';
      history.fill(0);
      for (const value of values) value.textContent = '—';
      draw();
    },
    update(data, rate) {
      history.copyWithin(0, data.hz.length);
      history.set(data.hz, history.length - data.hz.length);
      latest = {waves: data.waves, hz: data.hz, rate, history};
      hold.disabled = false;
      if (!frozen && !document.hidden) draw();
    }
  };
})();
