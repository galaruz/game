// Sesleri çalmadan denetler: node sounds.test.mjs
import assert from 'node:assert/strict';
import { recipes, render, loops, SR } from './sounds.js';

// Beş bant enerjisi (dB) ve sönme süresi: iki sesin kulağa benzeyip benzemediğinin kaba ölçüsü.
function print(x) {
  const edges = [0, 150, 500, 1500, 4000, 16000], bands = [0, 0, 0, 0, 0], N = 2048;
  for (let s = 0; s + N <= Math.min(x.length, SR * 0.3); s += N) for (let b = 0; b < 5; b++) for (let j = 0; j < 8; j++) {
    const f = edges[b] + (edges[b + 1] - edges[b]) * (j + 0.5) / 8; let re = 0, im = 0;
    for (let i = 0; i < N; i++) { const w = x[s + i] * (0.5 - 0.5 * Math.cos(2 * Math.PI * i / N)); re += w * Math.cos(2 * Math.PI * f * i / SR); im += w * Math.sin(2 * Math.PI * f * i / SR); }
    bands[b] += re * re + im * im;
  }
  const total = bands.reduce((a, b) => a + b), energy = x.reduce((a, b) => a + b * b, 0); let sum = 0, i = 0;
  while (sum < energy * 0.9) sum += x[i] * x[i++];
  return [...bands.map(b => 10 * Math.log10(b / total + 1e-5)), 12 * Math.log2(i / SR)];
}
const distance = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));
const prints = {}, started = performance.now();
for (const name in recipes) {
  const x = render(name); let peak = 0, mean = 0;
  for (const v of x) { assert(Number.isFinite(v), name + ' sayı değil'); peak = Math.max(peak, Math.abs(v)); mean += v; }
  assert(peak > 0.4 && peak <= 1, `${name} tepe ${peak}`);
  assert(Math.abs(mean / x.length) < 0.02, `${name} kayma ${mean / x.length}`);
  if (loops.has(name)) { let step = 0; for (let i = 1; i < x.length; i++) step = Math.max(step, Math.abs(x[i] - x[i - 1])); assert(Math.abs(x[0] - x.at(-1)) <= step, name + ' döngü eki tıklıyor'); }
  else assert(Math.abs(x[0]) < 0.01 && Math.abs(x.at(-1)) < 0.01, name + ' başı/sonu tıklıyor');
  prints[name] = print(x);
}
const ms = performance.now() - started;
for (const group of [/^gun/, /^reload/, /^drone\d/, /^(zombie\d|clicks|chitter|stalkerRage|screamA|screamB)$/, /^(rain|wind|dread)$/]) {
  const names = Object.keys(prints).filter(n => group.test(n)); let worst = [Infinity];
  names.forEach((a, i) => names.slice(i + 1).forEach(b => { const d = distance(prints[a], prints[b]); if (d < worst[0]) worst = [d, a, b]; }));
  console.log(String(group), 'en yakın çift', worst[1], worst[2], worst[0].toFixed(1));
  assert(worst[0] > 3, `${worst[1]} ve ${worst[2]} birbirine çok benziyor`);
}
console.log(`GEÇTİ ${Object.keys(recipes).length} ses, ${ms.toFixed(0)} ms (ölçüm dahil)`);
