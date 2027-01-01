// Oyunun bütün sesleri: dosya yok, her ses örnek örnek hesaplanır. Tarifler tarayıcısız da çalışır (sounds.test.mjs).
export const SR = 44100;
const TAU = Math.PI * 2;

let seed = 1;
const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
const noise = () => rnd() * 2 - 1;
const buffer = dur => new Float32Array(Math.ceil(dur * SR));
const lerp = (a, b, t) => a + (b - a) * t;
const smooth = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

// Zamanla frekansı değişebilen süzgeç (k = 1/Q).
class Filter {
  a = 0; b = 0; lp = 0; bp = 0; hp = 0;
  run(x, f, k = 1.4) {
    const g = Math.tan(Math.PI * Math.min(f, SR * 0.45) / SR), a1 = 1 / (1 + g * (g + k)), a2 = g * a1, v3 = x - this.b;
    const v1 = a1 * this.a + a2 * v3, v2 = this.b + a2 * this.a + g * a2 * v3;
    this.a = 2 * v1 - this.a; this.b = 2 * v2 - this.b;
    this.lp = v2; this.bp = v1 * k; this.hp = x - k * v1 - v2;
    return this;
  }
}
function finish(out, peak = 0.95, fade = 0.012) {
  const block = new Filter(), n = Math.min(out.length, Math.floor(fade * SR)); let max = 0;
  for (let i = 0; i < out.length; i++) { out[i] = block.run(out[i], 22, 1.4).hp; max = Math.max(max, Math.abs(out[i])); }
  const gain = max ? peak / max : 0;
  for (let i = 0; i < out.length; i++) out[i] *= gain * Math.min(1, i / 24) * Math.min(1, (out.length - 1 - i) / n);
  return out;
}
// Döngünün sonu başına karışır; ek yeri duyulmaz.
function loop(out, fade = 0.25) {
  const n = Math.floor(fade * SR), length = out.length - n, r = new Float32Array(length), block = new Filter(); let max = 0;
  for (let i = 0; i < out.length; i++) out[i] = block.run(out[i], 22, 1.4).hp;
  r.set(out.subarray(0, length));
  for (let i = 0; i < n; i++) { const t = i / n; r[i] = out[i] * Math.sqrt(t) + out[length + i] * Math.sqrt(1 - t); }
  for (const x of r) max = Math.max(max, Math.abs(x));
  for (let i = 0; i < length; i++) r[i] *= 0.9 / max;
  return r;
}
// Metal parça sesi: uyumsuz sönümlü titreşimler ve kısa bir sürtünme.
function clank(out, at, gain, freqs, decay, scrape = 0.5) {
  const start = Math.floor(at * SR), f = new Filter();
  for (let i = 0; i < decay * 7 * SR && start + i < out.length; i++) {
    const t = i / SR; let s = 0;
    for (let j = 0; j < freqs.length; j++) s += Math.sin(TAU * freqs[j] * t + j) * Math.exp(-t / (decay / (1 + j * 0.35))) / (1 + j * 0.5);
    s += f.run(noise(), freqs[0] * 1.3, 0.9).bp * scrape * 2 * Math.exp(-t / (decay * 0.3));
    out[start + i] += s * gain * Math.min(1, i / 12);
  }
}
function thud(out, at, gain, from, to, decay) {
  let phase = 0; const start = Math.floor(at * SR);
  for (let i = 0; i < decay * 7 * SR && start + i < out.length; i++) {
    const t = i / SR; phase += TAU * (to + (from - to) * Math.exp(-t / (decay * 0.35))) / SR;
    out[start + i] += Math.sin(phase) * gain * Math.exp(-t / decay) * Math.min(1, i / 30);
  }
}
function hiss(out, at, dur, gain, from, to, k = 1, shape = t => Math.exp(-t * 5)) {
  const f = new Filter(), start = Math.floor(at * SR), n = dur * SR;
  for (let i = 0; i < n && start + i < out.length; i++) { const t = i / n; out[start + i] += f.run(noise(), from * (to / from) ** t, k).bp * gain * shape(t); }
}
// Silah: namlu çatlaması + gövde + basınç + binalardan dönen yankı ve sokak kuyruğu.
function gun(o) {
  const out = buffer(o.dur), crack = new Filter(), body = new Filter(), air = new Filter(), far = new Filter(); let phase = 0;
  for (let i = 0; i < out.length; i++) {
    const t = i / SR, n = noise(); phase += TAU * (o.low + (o.high - o.low) * Math.exp(-t / 0.018)) / SR;
    const shot = crack.run(n, o.crackHz, 1).hp * o.crack * Math.exp(-t / o.crackT)
      + body.run(n, o.bodyHz * (0.55 + 0.45 * Math.exp(-t / 0.03)), o.bodyK).bp * o.body * 2.4 * Math.exp(-t / o.bodyT)
      + Math.sin(phase) * o.boom * Math.exp(-t / o.boomT);
    out[i] = Math.tanh(shot * o.drive);
  }
  const dry = out.slice();
  for (const [at, gain, hz] of o.echo) { const e = new Filter(), d = Math.floor(at * SR); for (let i = d; i < out.length; i++) out[i] += e.run(dry[i - d], hz, 1.4).lp * gain; }
  for (let i = 0; i < out.length; i++) { const t = i / SR; out[i] += far.run(air.run(noise(), o.tailHz * Math.exp(-t / (o.tailT * 1.4)) + 180, 1.4).lp, 90, 1.4).hp * o.tail * (1 - Math.exp(-t / 0.03)) * Math.exp(-t / o.tailT); }
  o.after?.(out);
  return finish(out, 0.95, 0.05);
}
// Gırtlak: testere dişli kaynak, hırıltı ve ağız boşluğunu taklit eden üç süzgeç.
function voice({ dur, pitch, mouth, env, breath = 0.2, rough = 0, roughHz = 30, jitter = 0.04, drive = 1.6 }) {
  const out = buffer(dur), f = [new Filter(), new Filter(), new Filter()], wobble = new Filter(), rasp = new Filter(); let phase = 0, sub = 0, growl = 0;
  for (let i = 0; i < out.length; i++) {
    const p = i / out.length, w = wobble.run(noise(), 14, 1.4).lp * 22, hz = pitch(p) * (1 + w * jitter);
    phase = (phase + hz / SR) % 1; sub = (sub + hz / 2 / SR) % 1; growl += TAU * roughHz * (1 + w * 0.5) / SR;
    const gate = 1 - rough * (0.5 + 0.5 * Math.sin(growl)), open = 1 - phase * 2;
    const source = (open + rough * 0.7 * (1 - sub * 2)) * gate + rasp.run(noise(), 2600, 1).bp * breath * 3 * (0.4 + 0.6 * phase);
    const m = mouth(p); let s = 0;
    for (let j = 0; j < 3; j++) s += f[j].run(source, m[j], [0.16, 0.13, 0.12][j]).bp * [1, 0.7, 0.35][j];
    out[i] = Math.tanh(s * drive) * env(p);
  }
  return finish(out, 0.9, 0.04);
}
const swell = (a, b) => p => smooth(0, a, p) * (1 - smooth(b, 1, p));
function rotor({ hz, blades, whine, grit, dur = 2.25 }) {
  const out = buffer(dur), air = new Filter(), low = new Filter(); let a = 0, b = 0, c = 0;
  for (let i = 0; i < out.length; i++) {
    const t = i / SR, drift = 1 + 0.012 * Math.sin(TAU * t * 1.5) + 0.006 * Math.sin(TAU * t * 3.5);
    a += TAU * hz * drift / SR; b += TAU * hz * 1.017 * drift / SR; c += TAU * whine * drift / SR;
    const chop = 0.5 + 0.5 * Math.sin(a * blades / 2);
    const s = Math.sign(Math.sin(a)) * 0.35 + Math.sin(a * 2) * 0.4 + Math.sign(Math.sin(b)) * 0.3 + Math.sin(b * 3) * 0.2;
    out[i] = low.run(s, hz * 9, 1.2).lp * (0.55 + 0.45 * chop) + Math.sin(c + Math.sin(a) * 0.6) * 0.13 + air.run(noise(), hz * 7, 1.1).bp * grit * chop;
  }
  return loop(out);
}
function blast({ dur, low, high, boomT, crackT, tailT, debris, metal = 0 }) {
  const out = buffer(dur), a = new Filter(), b = new Filter(); let phase = 0;
  for (let i = 0; i < out.length; i++) {
    const t = i / SR, n = noise(); phase += TAU * (low + (high - low) * Math.exp(-t / 0.07)) / SR;
    out[i] = Math.tanh((Math.sin(phase) * 1.5 * Math.exp(-t / boomT) + a.run(n, 2600 * Math.exp(-t / crackT) + 130, 1.2).lp * 2.6 * Math.exp(-t / tailT)) * 1.5)
      + b.run(n, 3000, 1).hp * 0.5 * Math.exp(-t / 0.012);
  }
  for (let i = 0; i < debris; i++) clank(out, 0.18 + rnd() ** 1.6 * (dur - 0.45), 0.02 + rnd() * 0.07, metal ? [700 + rnd() * 1800, 2900 + rnd() * 1500] : [300 + rnd() * 500, 1100 + rnd() * 900], metal ? 0.05 : 0.012, 1);
  return finish(out, 0.97, 0.12);
}

export const recipes = {
  // ---- silahlar (weaponTypes sırası) ----
  gun0: () => gun({ dur: 0.75, crack: 0.8, crackHz: 2600, crackT: 0.006, body: 0.9, bodyHz: 1150, bodyK: 0.9, bodyT: 0.03, boom: 0.7, high: 260, low: 95, boomT: 0.045, drive: 1.9, echo: [[0.071, 0.16, 1700], [0.148, 0.08, 1000]], tail: 0.1, tailHz: 2200, tailT: 0.13,
    after: o => clank(o, 0.045, 0.07, [2900, 4700], 0.012) }),
  gun1: () => gun({ dur: 1.0, crack: 1.3, crackHz: 3300, crackT: 0.008, body: 1.1, bodyHz: 720, bodyK: 0.7, bodyT: 0.045, boom: 0.9, high: 190, low: 68, boomT: 0.06, drive: 2.5, echo: [[0.094, 0.2, 1500], [0.21, 0.12, 800]], tail: 0.16, tailHz: 2600, tailT: 0.2 }),
  gun2: () => gun({ dur: 1.45, crack: 0.7, crackHz: 1700, crackT: 0.012, body: 1.6, bodyHz: 400, bodyK: 1.1, bodyT: 0.095, boom: 1.5, high: 130, low: 42, boomT: 0.13, drive: 2.7, echo: [[0.11, 0.2, 900], [0.25, 0.13, 500]], tail: 0.22, tailHz: 1500, tailT: 0.27,
    after: o => { clank(o, 0.36, 0.2, [820, 1900, 3100], 0.022, 1); clank(o, 0.5, 0.25, [640, 1500, 2700], 0.028, 1); } }),
  gun3: () => gun({ dur: 0.42, crack: 0.9, crackHz: 4200, crackT: 0.004, body: 0.8, bodyHz: 1900, bodyK: 0.6, bodyT: 0.017, boom: 0.4, high: 330, low: 140, boomT: 0.022, drive: 1.6, echo: [[0.058, 0.1, 2000]], tail: 0.05, tailHz: 3000, tailT: 0.07,
    after: o => clank(o, 0.022, 0.13, [3600, 5300], 0.007) }),
  gun4: () => gun({ dur: 2.5, crack: 1.9, crackHz: 2400, crackT: 0.016, body: 1.2, bodyHz: 520, bodyK: 0.8, bodyT: 0.07, boom: 1.6, high: 165, low: 36, boomT: 0.17, drive: 3.2, echo: [[0.17, 0.3, 1600], [0.39, 0.22, 900], [0.74, 0.14, 500]], tail: 0.3, tailHz: 2400, tailT: 0.55,
    after: o => { clank(o, 0.52, 0.1, [1500, 3300], 0.02, 1); clank(o, 0.68, 0.08, [1100, 2600], 0.02, 1); clank(o, 0.86, 0.12, [1350, 2900, 4300], 0.02, 1); } }),
  gun5: () => { // kovandan çıkan hava: "tomp"
    const o = buffer(0.7); thud(o, 0, 1.2, 240, 62, 0.085); hiss(o, 0, 0.3, 1.3, 900, 240, 0.6); clank(o, 0.004, 0.16, [310, 760, 1480], 0.05, 0.4); clank(o, 0.34, 0.1, [900, 2100], 0.025, 1); return finish(o);
  },
  // ---- şarjörler: 1,2 saniyelik doldurma boyunca ----
  reload0: () => { const o = buffer(1.15); clank(o, 0.06, 0.4, [1700, 3900], 0.014, 1); hiss(o, 0.1, 0.14, 0.25, 2200, 900); clank(o, 0.6, 0.6, [900, 2300, 4100], 0.018, 1); hiss(o, 0.88, 0.09, 0.5, 2600, 3900, 0.8, t => t); clank(o, 0.97, 0.9, [1400, 3100, 5200], 0.02, 1); return finish(o, 0.8); },
  reload1: () => { const o = buffer(1.15); clank(o, 0.05, 0.5, [950, 2100], 0.02, 1); hiss(o, 0.1, 0.2, 0.35, 1500, 600); clank(o, 0.55, 0.9, [520, 1300, 2600], 0.03, 1); hiss(o, 0.8, 0.1, 0.6, 1500, 2600, 0.8, t => t); clank(o, 0.9, 0.7, [1000, 2400], 0.02, 1); clank(o, 1, 1, [780, 1900, 3600], 0.024, 1); return finish(o, 0.85); },
  reload2: () => { const o = buffer(1.15); for (let i = 0; i < 4; i++) { hiss(o, 0.04 + i * 0.2, 0.06, 0.4, 1000, 1900, 0.9, t => t); clank(o, 0.1 + i * 0.2, 0.6, [700 + i * 25, 1650, 2500], 0.02, 1); } clank(o, 0.88, 0.8, [820, 1900, 3100], 0.022, 1); clank(o, 1.0, 1, [640, 1500, 2700], 0.028, 1); return finish(o, 0.85); },
  reload3: () => { const o = buffer(1.15); clank(o, 0.05, 0.5, [2300, 4600], 0.01, 1); clank(o, 0.42, 0.7, [1500, 3300], 0.014, 1); clank(o, 0.5, 0.3, [2600], 0.01, 1); clank(o, 0.76, 0.6, [1900, 4200], 0.012, 1); clank(o, 0.84, 0.9, [1700, 3900, 5600], 0.014, 1); return finish(o, 0.75); },
  reload4: () => { const o = buffer(1.15); clank(o, 0.06, 0.6, [1500, 3300], 0.022, 1); hiss(o, 0.12, 0.16, 0.5, 1700, 3000, 0.7, t => 1 - t); clank(o, 0.5, 0.9, [430, 1050, 2200], 0.035, 1); hiss(o, 0.8, 0.16, 0.5, 3000, 1600, 0.7, t => t); clank(o, 0.98, 1, [1150, 2700, 4300], 0.03, 1); return finish(o, 0.85); },
  reload5: () => { const o = buffer(1.15); clank(o, 0.05, 0.8, [380, 900, 1900], 0.045, 1); for (let i = 0; i < 2; i++) { thud(o, 0.38 + i * 0.24, 0.8, 170, 90, 0.03); clank(o, 0.38 + i * 0.24, 0.4, [520, 1250], 0.03, 1); } clank(o, 1.0, 1, [340, 820, 1700], 0.05, 1); return finish(o, 0.9); },
  empty: () => { const o = buffer(0.09); clank(o, 0, 1, [2400, 4300], 0.007, 1); return finish(o, 0.7); },
  // ---- isabetler ve patlamalar ----
  hitMetal: () => { const o = buffer(0.3); clank(o, 0, 1, [1250, 2730, 4410, 6100], 0.045, 0.8); return finish(o, 0.8); },
  hitFlesh: () => { const o = buffer(0.24); thud(o, 0, 1, 210, 80, 0.03); hiss(o, 0.002, 0.16, 1.5, 1300, 320, 0.7); return finish(o, 0.85); },
  hitStone: () => { const o = buffer(0.28); hiss(o, 0, 0.09, 1.6, 3600, 1300, 0.8); for (let i = 0; i < 6; i++) clank(o, 0.03 + rnd() * 0.17, 0.2, [1600 + rnd() * 1500], 0.006, 1); return finish(o, 0.7); },
  critical: () => { const o = buffer(0.35); clank(o, 0, 1, [1760, 2640, 5280], 0.07, 0.15); return finish(o, 0.6); },
  wreck: () => blast({ dur: 1.2, low: 48, high: 190, boomT: 0.13, crackT: 0.1, tailT: 0.2, debris: 14, metal: 1 }),
  grenade: () => blast({ dur: 2.3, low: 30, high: 125, boomT: 0.33, crackT: 0.16, tailT: 0.48, debris: 26 }),
hurt0: () => { const o = buffer(0.5); o.set(voice({ dur: 0.42, pitch: p => 165 - 60 * p, mouth: p => [620 - 150 * p, 1150, 2500], env: swell(0.05, 0.3), breath: 0.35, rough: 0.3, roughHz: 55 })); thud(o, 0, 0.9, 150, 55, 0.07); return finish(o); },
  hurt1: () => { const o = buffer(0.6); o.set(voice({ dur: 0.52, pitch: p => 205 - 85 * p ** 0.6, mouth: p => [740 - 260 * p, 1290 - 200 * p, 2600], env: swell(0.04, 0.35), breath: 0.5, rough: 0.35, roughHz: 48 })); hiss(o, 0, 0.14, 0.9, 900, 2600, 0.6); thud(o, 0.02, 0.8, 170, 60, 0.05); return finish(o); },
  death: () => { const o = buffer(1.9); o.set(voice({ dur: 1.5, pitch: p => 175 * (1 - 0.5 * p), mouth: p => [680 - 380 * p, 1100 - 300 * p, 2400], env: swell(0.04, 0.3), breath: 0.9, rough: 0.5, roughHz: 31, jitter: 0.07 })); thud(o, 1.05, 1.3, 95, 40, 0.1); return finish(o); },
  bandage: () => { // yırtılan paket, koldan dönen beş tur sargı, sıkma
    const o = buffer(1.6); hiss(o, 0, 0.16, 1.3, 1800, 5200, 0.7, t => t * (0.6 + 0.4 * Math.sin(t * 160)));
    for (let i = 0; i < 5; i++) hiss(o, 0.2 + i * 0.23, 0.2, 0.55 + 0.07 * i, 900 + i * 60, 2100, 0.8, t => Math.sin(Math.PI * t) ** 2);
    hiss(o, 1.38, 0.13, 1, 1200, 3200, 0.5, t => Math.sin(Math.PI * t)); thud(o, 1.47, 0.3, 160, 90, 0.02); return finish(o, 0.75); },
  chest: () => { const o = buffer(0.95); clank(o, 0, 0.9, [1150, 2600, 4200], 0.016, 1); clank(o, 0.1, 0.8, [980, 2300, 3900], 0.016, 1); hiss(o, 0.2, 0.42, 0.5, 420, 980, 0.08, t => Math.sin(Math.PI * t) * (0.5 + 0.5 * Math.sin(t * 70))); thud(o, 0.66, 0.8, 190, 95, 0.04); clank(o, 0.66, 0.4, [340, 890], 0.04, 1); return finish(o, 0.85); },
  ammoUp: () => { const o = buffer(0.5); for (let i = 0; i < 6; i++) clank(o, i * 0.035 + rnd() * 0.02, 0.45, [2500 + rnd() * 1900, 5600], 0.02, 0.4); clank(o, 0.27, 0.9, [860, 2100, 3700], 0.02, 1); return finish(o, 0.7); },
  pickup: () => { const o = buffer(0.5); clank(o, 0, 0.6, [880, 1760], 0.07, 0.05); clank(o, 0.09, 0.7, [1320, 2640], 0.08, 0.05); return finish(o, 0.6); },
  rescued: () => { const o = buffer(0.9); [523, 659, 784].forEach((f, i) => clank(o, i * 0.11, 0.6, [f, f * 2], 0.13, 0.03)); return finish(o, 0.6); },
  // ---- robotlar ve dronlar ----
  drone0: () => rotor({ hz: 92, blades: 4, whine: 1480, grit: 0.35 }),
  drone1: () => rotor({ hz: 168, blades: 2, whine: 3120, grit: 0.22 }),
  drone2: () => rotor({ hz: 50, blades: 6, whine: 620, grit: 0.7 }),
  ship: () => { const o = buffer(3.25), f = new Filter(); let a = 0; for (let i = 0; i < o.length; i++) { const t = i / SR; a += TAU * 38 / SR; o[i] = Math.sin(a) + 0.6 * Math.sin(a * 1.5 + Math.sin(TAU * t * 0.66)) + 0.4 * Math.sin(a * 4.02) * (0.5 + 0.5 * Math.sin(TAU * t * 2.33)) + f.run(noise(), 320, 1).bp * 0.6; } return loop(o); },
  snake: () => { const o = buffer(2.25), f = new Filter(); for (let i = 0; i < o.length; i++) { const t = i / SR, k = (t * 9) % 1; o[i] = f.run(noise(), 700 + 900 * k, 0.35).bp * Math.exp(-k * 4) * 1.6 + Math.sin(TAU * 74 * t) * 0.3; } for (let i = 0; i < 18; i++) clank(o, i / 9, 0.18, [520 + (i % 3) * 140, 1330], 0.03, 1); return loop(o); },
  droneShot: () => { const o = buffer(0.36); let a = 0; for (let i = 0; i < o.length; i++) { const t = i / SR; a += TAU * (420 + 1900 * Math.exp(-t / 0.05)) / SR; o[i] = Math.sin(a + 2.2 * Math.sin(a * 1.41)) * Math.exp(-t / 0.075); } return finish(o, 0.8); },
  robotShot: () => { const o = buffer(0.5); let a = 0; for (let i = 0; i < o.length; i++) { const t = i / SR; a += TAU * (110 + 620 * Math.exp(-t / 0.06)) / SR; o[i] = Math.tanh(2.2 * Math.sin(a + 1.3 * Math.sin(a * 0.5))) * Math.exp(-t / 0.1); } hiss(o, 0, 0.2, 0.7, 2600, 500); return finish(o, 0.85); },
  rocket: () => { const o = buffer(1.3); thud(o, 0, 0.9, 150, 50, 0.1); hiss(o, 0, 1.25, 1.6, 500, 1900, 0.9, t => smooth(0, 0.08, t) * (1 - t) ** 1.5); return finish(o, 0.9); },
  robotStep: () => { const o = buffer(0.34); thud(o, 0, 0.9, 120, 58, 0.045); clank(o, 0.004, 0.35, [410, 980, 2150], 0.03, 0.8); hiss(o, 0.12, 0.18, 0.25, 900, 1900, 0.3, t => Math.sin(Math.PI * t)); return finish(o, 0.8); },
  mechStep: () => { const o = buffer(1.0); thud(o, 0, 1.4, 90, 31, 0.16); clank(o, 0.01, 0.4, [170, 410, 930], 0.09, 1); hiss(o, 0, 0.5, 0.7, 700, 150); hiss(o, 0.4, 0.5, 0.25, 420, 980, 0.25, t => Math.sin(Math.PI * t)); return finish(o, 0.95); },
  alarm: () => { const o = buffer(2.6), f = new Filter(); let a = 0; for (let i = 0; i < o.length; i++) { const p = i / o.length; a += TAU * (68 + 9 * smooth(0.1, 0.4, p) - 22 * smooth(0.6, 1, p)) / SR; let s = 0; for (let h = 1; h < 7; h++) s += Math.sin(a * h * (1 + 0.0015 * h)) / h; o[i] = f.run(Math.tanh(s * 1.8), 260 + 1500 * Math.sin(Math.PI * p), 0.5).lp * swell(0.1, 0.55)(p); } return finish(o, 0.95, 0.1); },
  // ---- zombi, sivil, yaratıklar ----
  zombie0: () => voice({ dur: 1.9, pitch: p => 74 + 20 * Math.sin(Math.PI * p) - 12 * p, mouth: p => [330 + 280 * Math.sin(Math.PI * p), 860 + 130 * p, 2200], env: swell(0.16, 0.55), breath: 0.3, rough: 0.75, roughHz: 27, jitter: 0.07 }),
  zombie1: () => voice({ dur: 1.35, pitch: p => 96 - 34 * p, mouth: p => [560 - 210 * p, 1180 - 260 * p, 2400], env: p => swell(0.08, 0.4)(p) * (0.7 + 0.3 * Math.sin(p * 21)), breath: 0.5, rough: 0.85, roughHz: 38, jitter: 0.09 }),
  zombie2: () => voice({ dur: 2.3, pitch: p => 62 + 8 * Math.sin(p * 9), mouth: p => [280 + 90 * Math.sin(p * 7), 720, 2050], env: swell(0.25, 0.6), breath: 0.8, rough: 0.6, roughHz: 21, jitter: 0.08 }),
  zombieRage: () => voice({ dur: 1.1, pitch: p => 125 + 95 * Math.sin(Math.PI * p ** 0.7), mouth: p => [720 + 160 * Math.sin(Math.PI * p), 1350, 2650], env: swell(0.06, 0.5), breath: 0.55, rough: 0.8, roughHz: 44, jitter: 0.08, drive: 2.6 }),
  zombieDie: () => voice({ dur: 1.5, pitch: p => 128 * (1 - 0.62 * p), mouth: p => [640 - 380 * p, 1150 - 400 * p, 2300], env: swell(0.03, 0.3), breath: 0.9, rough: 0.85, roughHz: 24, jitter: 0.11, drive: 2 }),
  bite: () => { const o = buffer(0.5); hiss(o, 0, 0.16, 1, 700, 2300, 0.5, t => Math.sin(Math.PI * t)); thud(o, 0.14, 1, 190, 70, 0.045); for (let i = 0; i < 5; i++) clank(o, 0.15 + i * 0.035 + rnd() * 0.02, 0.35, [900 + rnd() * 900], 0.006, 1); return finish(o, 0.9); },
  shuffle: () => { const o = buffer(0.4); hiss(o, 0, 0.3, 1, 750, 420, 0.9, t => Math.sin(Math.PI * t) ** 2); thud(o, 0.24, 0.5, 110, 65, 0.025); return finish(o, 0.6); },
  screamA: () => voice({ dur: 1.15, pitch: p => (560 + 260 * smooth(0, 0.25, p) - 190 * smooth(0.6, 1, p)) * (1 + 0.025 * Math.sin(p * 44)), mouth: () => [930, 1650, 3100], env: swell(0.06, 0.65), breath: 0.16, rough: 0.16, roughHz: 71, jitter: 0.02, drive: 2.2 }),
  screamB: () => voice({ dur: 0.95, pitch: p => (265 + 130 * smooth(0, 0.3, p) - 90 * smooth(0.6, 1, p)) * (1 + 0.02 * Math.sin(p * 35)), mouth: () => [760, 1230, 2600], env: swell(0.05, 0.6), breath: 0.25, rough: 0.28, roughHz: 62, jitter: 0.03, drive: 2.2 }),
  sobA: () => voice({ dur: 1.4, pitch: p => 340 - 60 * p, mouth: () => [420, 1500, 2700], env: p => swell(0.1, 0.7)(p) * Math.max(0, Math.sin(p * 22)) ** 2, breath: 0.6, jitter: 0.04 }),
  sobB: () => voice({ dur: 1.4, pitch: p => 168 - 30 * p, mouth: () => [390, 1150, 2400], env: p => swell(0.1, 0.7)(p) * Math.max(0, Math.sin(p * 19)) ** 2, breath: 0.7, jitter: 0.04 }),
  clicks: () => { // uzun yaratık: gırtlaktan gelen, hızlanıp yavaşlayan tıkırtı
    const o = buffer(1.8); for (let t = 0.02; t < 1.6;) { const p = t / 1.6; clank(o, t, 0.35 + 0.65 * Math.sin(Math.PI * p), [520 + 260 * Math.sin(p * 5), 1240, 2380], 0.009, 0.7); thud(o, t, 0.3, 150, 90, 0.012); t += lerp(0.085, 0.026, Math.sin(Math.PI * p)) * (0.85 + rnd() * 0.3); } return finish(o, 0.8);
  },
  stalkerRage: () => { const v = voice({ dur: 1.7, pitch: p => 210 + 420 * Math.sin(Math.PI * p ** 0.6) * (1 + 0.05 * Math.sin(p * 90)), mouth: p => [500 + 800 * Math.sin(Math.PI * p), 1900, 3500], env: swell(0.08, 0.6), breath: 0.5, rough: 0.6, roughHz: 83, jitter: 0.06, drive: 3 }), o = buffer(1.75); o.set(v); thud(o, 0, 0.7, 75, 38, 0.3); return finish(o); },
  chitter: () => { const o = buffer(0.9); for (let t = 0; t < 0.8; t += 0.018 + rnd() * 0.03) clank(o, t, 0.3 + rnd() * 0.7, [2300 + rnd() * 1700, 5100], 0.006, 0.8); return finish(o, 0.6); },
  scare: () => { // ani korkutma: uyumsuz yaylılar + çığlık + basınç
    const o = buffer(1.6); for (const f of [311, 330, 466, 494, 698, 740, 1109]) { let a = rnd() * 6, l = new Filter(); for (let i = 0; i < o.length; i++) { const t = i / SR; a += TAU * f * (1 + 0.05 * Math.min(1, t * 2) + 0.006 * Math.sin(TAU * 7 * t + f)) / SR; o[i] += l.run(((a / TAU) % 1) * 2 - 1, 4200, 1.2).lp * 0.17 * Math.exp(-t / 0.5); } }
    const v = voice({ dur: 1.1, pitch: p => 620 + 520 * Math.sin(Math.PI * p ** 0.5), mouth: () => [1100, 2100, 3600], env: swell(0.03, 0.4), breath: 0.5, rough: 0.55, roughHz: 95, drive: 3 });
    for (let i = 0; i < v.length; i++) o[i] += v[i] * 0.7; thud(o, 0, 1.6, 95, 33, 0.25); return finish(o, 0.97, 0.2);
  },
  knock: () => { const o = buffer(1.1); for (let i = 0; i < 3; i++) { thud(o, 0.05 + i * 0.3, 1, 150, 95, 0.045); clank(o, 0.05 + i * 0.3, 0.25, [260, 610], 0.03, 1); } return finish(o, 0.7); },
  whisper: () => { const o = buffer(1.8), a = new Filter(), b = new Filter(); for (let i = 0; i < o.length; i++) { const p = i / o.length, n = noise(), syl = Math.max(0, Math.sin(p * 31 + Math.sin(p * 13) * 2)) ** 1.5; o[i] = (a.run(n, 1100 + 700 * Math.sin(p * 17), 0.25).bp + b.run(n, 3100 + 500 * Math.sin(p * 23), 0.3).bp * 0.8) * syl * Math.sin(Math.PI * p); } return finish(o, 0.6); },
  heart: () => { const o = buffer(0.55); thud(o, 0, 1, 78, 42, 0.05); thud(o, 0.19, 0.7, 68, 38, 0.06); return finish(o, 0.8); },
  // ---- ortam ----
  stepDry: () => { const o = buffer(0.2); thud(o, 0, 0.7, 130, 70, 0.018); hiss(o, 0.004, 0.13, 1, 1500, 650, 0.9); return finish(o, 0.6); },
  stepWet: () => { const o = buffer(0.34); thud(o, 0, 0.6, 125, 70, 0.018); hiss(o, 0, 0.3, 1.2, 1100, 3300, 0.8, t => Math.sin(Math.PI * t ** 0.5) ** 2); for (let i = 0; i < 5; i++) hiss(o, 0.08 + rnd() * 0.18, 0.02, 0.5, 2400 + rnd() * 1500, 4300, 0.2); return finish(o, 0.6); },
  rain: () => rainLoop(),
  wind: () => { const o = buffer(6.5), a = new Filter(), b = new Filter(); for (let i = 0; i < o.length; i++) { const t = i / SR, n = noise(), g = 0.55 + 0.3 * Math.sin(TAU * t / 6) + 0.15 * Math.sin(TAU * t / 2 + 1); o[i] = a.run(n, 190 + 260 * g, 0.7).bp * g + b.run(n, 620 + 420 * g, 0.12).bp * 0.16 * g * g; } return loop(o, 0.5); },
  dread: () => { const o = buffer(6.5), f = new Filter(); for (let i = 0; i < o.length; i++) { const t = i / SR; o[i] = Math.sin(TAU * 44 * t) + Math.sin(TAU * 46.5 * t) * 0.8 + Math.sin(TAU * 93 * t + 2 * Math.sin(TAU * t / 3)) * 0.25 + f.run(noise(), 210, 0.2).bp * 0.5; } return loop(o, 0.5); },
  thunder: () => { const o = buffer(5), a = new Filter(), b = new Filter(); let g = 0, target = 1; for (let i = 0; i < o.length; i++) { const t = i / SR; if (i % 3300 === 0) target = 0.25 + rnd() * 0.9; g += (target - g) * 0.0006; o[i] = a.run(noise(), 90 + 420 * Math.exp(-t / 0.5), 1.1).lp * 3 * g * Math.min(1, t / 0.12) * Math.exp(-t / 1.5) + b.run(noise(), 1500, 1).bp * 0.5 * Math.exp(-t / 0.09) * Math.min(1, t / 0.01); } return finish(o, 0.95, 0.6); },
  siren: () => { const o = buffer(7), f = new Filter(), d = Math.floor(0.31 * SR); let a = 0; for (let i = 0; i < o.length; i++) { const t = i / SR, p = i / o.length; a += TAU * (610 + 260 * Math.sin(TAU * t / 3.4)) / SR; o[i] = f.run(Math.sin(a) + 0.3 * Math.sin(a * 3), 900, 1.2).lp * swell(0.25, 0.6)(p) + (i > d ? o[i - d] * 0.4 : 0); } return finish(o, 0.7, 0.3); },
};
function rainLoop() {
  const o = buffer(4.4), a = new Filter(), b = new Filter(), c = new Filter();
  for (let i = 0; i < o.length; i++) { const n = noise(); o[i] = a.run(n, 5200, 1.3).bp * 0.5 + b.run(n, 1300, 1.2).bp * 0.33 + c.run(noise(), 260, 1).lp * 0.3; }
  // Yakındaki tek tek damlalar: yağmuru düz hışırtıdan ayıran şey.
  for (let j = 0; j < 420; j++) { const start = Math.floor(rnd() * (o.length - 900)), f = 1400 + rnd() * 4200, g = 0.1 + rnd() ** 4 * 0.7; for (let i = 0; i < 700; i++) o[start + i] += Math.sin(TAU * f * (1 + i / 4000) * i / SR) * g * Math.exp(-i / 110) * Math.min(1, i / 8); }
  return loop(o);
}
export function render(name) { seed = 1; for (const c of name) seed = (seed * 31 + c.charCodeAt(0)) >>> 0; return recipes[name](); }
export const loops = new Set(['drone0', 'drone1', 'drone2', 'ship', 'snake', 'rain', 'wind', 'dread']);

// ---- çalar ----
export function createSound(silent) {
  let ctx, master, roof, offline, active = 0; const ready = new Map(), ambient = {}, near = new Map();
  // given: testlerin verdiği, hoparlöre bağlı olmayan bağlam.
  function open(given) {
    if (!ctx && silent && !given) return null;
    if (!ctx) {
      ctx = given ?? new AudioContext(); offline = !!given; master = ctx.createGain(); roof = ctx.createBiquadFilter(); roof.type = 'lowpass'; roof.frequency.value = 18000;
      const limit = ctx.createDynamicsCompressor(); limit.threshold.value = -12; limit.ratio.value = 8; limit.attack.value = 0.002; limit.release.value = 0.16;
      roof.connect(master); const trim = ctx.createGain(); trim.gain.value = 0.55; // sıkıştırıcı sesi kendiliğinden ~6 dB yükseltir
      master.connect(limit).connect(trim).connect(ctx.destination); master.gain.value = 0.8;
      document.addEventListener('visibilitychange', () => { if (!offline) document.hidden ? ctx.suspend() : ctx.resume(); });
      // Hepsini tek seferde hesaplamak oyunu dondurur; her seferinde bir ses.
      const names = Object.keys(recipes); (function next() { const n = names.shift(); if (!n) return; get(n); setTimeout(next, 25); })();
    }
    if (!offline && ctx.state === 'suspended' && !document.hidden) ctx.resume();
    return ctx;
  }
  function get(name) {
    let b = ready.get(name);
    if (!b) { const data = render(name); b = ctx.createBuffer(1, data.length, SR); b.copyToChannel(data, 0); ready.set(name, b); }
    return b;
  }
  function place(p, at) { if (p.positionX) { p.positionX.value = at.x; p.positionY.value = at.y; p.positionZ.value = at.z; } else p.setPosition(at.x, at.y, at.z); }
  function panner(at) {
    const p = ctx.createPanner(); p.panningModel = 'HRTF'; p.distanceModel = 'inverse'; p.refDistance = 2.5; p.rolloffFactor = 1.15; place(p, at); return p;
  }
  // at verilirse ses o noktadan gelir; verilmezse oyuncunun kendi sesidir.
  function play(name, { at, gain = 1, rate = 1, vary = 0.05, delay = 0 } = {}) {
    if (!ctx || active > 40) return; // bağlamı yalnız oyuncunun ilk dokunuşu açar
    const s = ctx.createBufferSource(), g = ctx.createGain(), p = at && panner(at); s.buffer = get(name);
    s.playbackRate.value = rate * (1 + (Math.random() * 2 - 1) * vary); g.gain.value = gain;
    if (p) s.connect(g).connect(p).connect(master); else s.connect(g).connect(master);
    active++; s.onended = () => { active--; s.disconnect(); g.disconnect(); p?.disconnect(); };
    s.start(ctx.currentTime + delay);
  }
  function startLoop(name, at, rate = 1) {
    const s = ctx.createBufferSource(), g = ctx.createGain(), p = at && panner(at); s.buffer = get(name); s.loop = true; s.playbackRate.value = rate; g.gain.value = 0;
    if (p) s.connect(g).connect(p).connect(master); else s.connect(g).connect(name === 'dread' ? master : roof);
    s.start(0, Math.random() * s.buffer.duration); return { s, g, p };
  }
  function stopLoop(l) { l.g.gain.setTargetAtTime(0, ctx.currentTime, 0.08); l.s.stop(ctx.currentTime + 0.5); l.s.onended = () => { l.s.disconnect(); l.g.disconnect(); l.p?.disconnect(); }; }
  return {
    open, play,
    get context() { return ctx; },
    toggle() { if (!open()) return false; const on = master.gain.value < 0.1; master.gain.value = on ? 0.8 : 0; return on; },
    listener(at, forward, up) {
      if (!ctx) return; const l = ctx.listener;
      if (l.positionX) { l.positionX.value = at.x; l.positionY.value = at.y; l.positionZ.value = at.z; l.forwardX.value = forward.x; l.forwardY.value = forward.y; l.forwardZ.value = forward.z; l.upX.value = up.x; l.upY.value = up.y; l.upZ.value = up.z; }
      else { l.setPosition(at.x, at.y, at.z); l.setOrientation(forward.x, forward.y, forward.z, up.x, up.y, up.z); }
    },
    // Ses düzeyleri 0-1; çatı altında dışarısı boğuk duyulur.
    ambience(levels, covered) {
      if (!ctx) return;
      for (const name in levels) { ambient[name] ??= startLoop(name); ambient[name].g.gain.setTargetAtTime(levels[name] * (covered && name !== 'dread' ? 0.55 : 1), ctx.currentTime, 0.4); }
      roof.frequency.setTargetAtTime(covered ? 750 : 18000, ctx.currentTime, 0.15);
    },
    // list: [{key, name, at, gain, rate}] şu an duyulması gereken motorlar.
    engines(list) {
      if (!ctx) return;
      for (const e of list) { let l = near.get(e.key); if (!l) near.set(e.key, l = startLoop(e.name, e.at, e.rate)); place(l.p, e.at); l.g.gain.setTargetAtTime(e.gain, ctx.currentTime, 0.1); }
      for (const [key, l] of near) if (!list.some(e => e.key === key)) { stopLoop(l); near.delete(key); }
    },
  };
}
