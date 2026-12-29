// One mono render path. Send only 5 ms mean squares, never raw samples.
class WalleMeter extends AudioWorkletProcessor {
  constructor() {
    super();
    this.power = 0;
    this.count = 0;
    this.bins = [];
    this.valid = true;
    this.phase = 0;
  }
  process(inputs, outputs) {
    const input = inputs[0]?.[0], output = outputs[0][0];
    if (input) output.set(input);
    for (let i = 0; i < output.length; i++) {
      if (!input) this.valid = false;
      this.power += output[i] * output[i];
      this.count++;
      // Fractional samples per window are carried over at e.g. 44.1 kHz.
      this.phase += 200;
      if (this.phase < sampleRate) continue;
      this.phase -= sampleRate;
      this.bins.push(this.valid ? this.power / this.count : -1);
      this.power = this.count = 0;
      this.valid = true;
      if (this.bins.length === 4) {
        this.port.postMessage({end: currentFrame + i + 1, bins: this.bins});
        this.bins = [];
      }
    }
    return true;
  }
}
registerProcessor('walle-meter', WalleMeter);
