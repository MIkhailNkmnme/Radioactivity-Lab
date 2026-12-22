// Experiment 001. Keep phase and time across every audio render block.
class Breath extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = 0;
    this.a = this.b = this.peak = 0;
    this.meterStep = Math.round(sampleRate / 20);
    this.waves = new Float32Array(this.meterStep * 2);
    this.hz = new Float32Array(20);
    this.bin = 0;
  }

  process(inputs, outputs) {
    const out = outputs[0][0];
    const step = 2 * Math.PI / sampleRate;
    for (let i = 0; i < out.length; i++) {
      const t = this.frame / sampleRate;
      const f1 = 125 + 38 * Math.sin(.41 * t + Math.sin(.07 * t));
      const f2 = 190 + 57 * Math.sin(.23 * t + .08 * this.a);
      this.a += step * f1;
      this.b += step * f2;
      // 25 cycles of a are exactly 2 cycles of .08 * a in f2.
      if (this.a >= 50 * Math.PI) this.a -= 50 * Math.PI;
      if (this.b >= 2 * Math.PI) this.b -= 2 * Math.PI;
      const activity = (1 + Math.sin(.9 * t + Math.sin(.17 * t))) / 2;
      const gain = .015 + .09 * activity ** 3;
      const first = .65 * Math.sin(this.a);
      const second = .3 * Math.sin(this.b);
      const sample = first + second + .05 * (2 * Math.random() - 1);
      out[i] = Math.trunc(32767 * gain * sample) / 32768;

      this.peak = Math.max(this.peak, Math.abs(out[i]));
      // Capture both components before mixing. Send 10 frequency pairs per
      // meter update so the faster modulation remains visible at 200 Hz.
      const k = this.frame % this.meterStep;
      this.waves[2 * k] = first;
      this.waves[2 * k + 1] = second;
      if (10 * (k + 1) >= (this.bin + 1) * this.meterStep) {
        this.hz[2 * this.bin] = f1;
        this.hz[2 * this.bin + 1] = f2;
        this.bin++;
      }
      this.frame++;
      if (k + 1 === this.meterStep) {
        this.port.postMessage({seconds: this.frame / sampleRate, peak: this.peak,
                               waves: this.waves, hz: this.hz});
        this.bin = 0;
        this.peak = 0;
      }
    }
    return true;
  }
}

registerProcessor('breath-001', Breath);
