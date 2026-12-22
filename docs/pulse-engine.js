// 005 in silence. Keep the 50 ms Euler step independent of the audio and display rates.
const tau = 2 * Math.PI;
const pairs = [[0,1], [1,2], [2,0]];
const names = ['До','До♯','Ре','Ре♯','Ми','Фа','Фа♯','Соль','Соль♯','Ля','Ля♯','Си'];
class Pulse extends AudioWorkletProcessor {
  constructor({processorOptions}) {
    super();
    this.coupled = processorOptions.coupled;
    this.port.onmessage = () => { this.active = false; };
    this.phase = [0,2,4];
    this.links = [.08,.08,.08];
    this.energy = .20;
    this.age = Infinity;
    this.steps = this.frame = 0;
    this.next = Math.round(sampleRate / 20);
  }

  advance() {
    const p = this.phase;
    const speeds = [.17,.23,.31].map(f => tau * f);
    pairs.forEach(([i,j], k) => {
      const delta = p[j] - p[i];
      this.links[k] += .05 * .12 * (.08 + .04*Math.cos(delta) - this.links[k]);
      const pull = this.coupled ? this.links[k] * Math.sin(delta) : 0;
      speeds[i] += pull;
      speeds[j] -= pull;
    });
    for (let i=0; i<3; i++) p[i] = (p[i] + .05*speeds[i]) % tau;
    const [a,b,c] = p;
    const sync = Math.hypot(Math.cos(a)+Math.cos(b)+Math.cos(c),
                            Math.sin(a)+Math.sin(b)+Math.sin(c)) / 3;
    this.energy += .05 * .28 * (.32 + .60*sync - this.energy);
    this.age += .05;
    const state = {time: ++this.steps / 20, phase:p, sync, energy:this.energy};
    if (this.energy >= .65 && sync >= .73 && this.age >= 4) {
      const midi = 48 + Math.round(18 * (1 + Math.sin(a)));
      const hz = 440 * 2 ** ((midi - 69) / 12);
      const duration = .12 + .54 * (1 + Math.cos(b));
      this.voice = {i:0, count:Math.round(duration*sampleRate), omega:tau*hz/sampleRate,
        bright:.5+.5*Math.cos(a+c), amplitude:.005+.0075*(1+Math.sin(c+b)),
        attack:.04+.18*(1+Math.sin(b+c+a))};
      state.note = {hz, duration, name:names[midi%12] + (Math.floor(midi/12)-1)};
      this.energy *= .55;
      this.age = 0;
    }
    this.port.postMessage(state);
  }

  process(inputs, outputs) {
    const out = outputs[0][0];
    for (let i=0; i<out.length; i++) {
      if (this.frame++ === this.next) {
        this.advance();
        this.next = Math.round((this.steps+1)*sampleRate/20);
      }
      const v = this.voice;
      if (!v) continue;
      const x = v.i / (v.count-1);
      const ramp = x < v.attack ? x/v.attack : (1-x)/(1-v.attack);
      const angle = v.omega * v.i;
      const tone = (1-.45*v.bright)*Math.sin(angle) + .30*v.bright*Math.sin(2*angle)
                   + .15*v.bright*Math.sin(3*angle);
      out[i] = Math.round(32767 * v.amplitude * Math.sin(Math.PI/2*ramp)**2 * tone)/32768;
      if (++v.i >= v.count) this.voice = null;
    }
    return this.active !== false;
  }
}
registerProcessor('pulse-005', Pulse);
