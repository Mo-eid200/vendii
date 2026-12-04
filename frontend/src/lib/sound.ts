/**
 * Notification sounds, synthesised with Web Audio: no files to download, crisp at any volume,
 * and soft by design (sine tones with quick attack and gentle decay).
 * Browsers only allow sound after the person has interacted with the page; `unlock()` runs on the first tap.
 */
type Kind = "message" | "notification" | "sent";

let ctx: AudioContext | null = null;
let muted = false;
let last = 0;

export function setMuted(v: boolean) {
  muted = v;
}

export function unlock() {
  if (typeof window === "undefined") return;
  const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AC) return;
  ctx ??= new AC();
  if (ctx.state === "suspended") void ctx.resume();
}

function tone(freq: number, start: number, dur: number, gain: number) {
  if (!ctx) return;
  const osc = ctx.createOscillator();
  const g = ctx.createGain();
  osc.type = "sine";
  osc.frequency.setValueAtTime(freq, start);
  g.gain.setValueAtTime(0, start);
  g.gain.linearRampToValueAtTime(gain, start + 0.012);
  g.gain.exponentialRampToValueAtTime(0.0001, start + dur);
  osc.connect(g).connect(ctx.destination);
  osc.start(start);
  osc.stop(start + dur + 0.02);
}

/** message: two rising notes · notification: a single bell with a soft overtone · sent: a tiny tick */
export function play(kind: Kind) {
  if (muted || !ctx || ctx.state !== "running") return;
  const now = ctx.currentTime;
  if (performance.now() - last < 700 && kind !== "sent") return; // a burst of events makes one sound
  last = performance.now();
  if (kind === "message") {
    tone(880, now, 0.18, 0.09);
    tone(1318.5, now + 0.09, 0.26, 0.08);
  } else if (kind === "notification") {
    tone(987.8, now, 0.5, 0.08);
    tone(1975.5, now, 0.32, 0.025);
  } else {
    tone(1568, now, 0.07, 0.04);
  }
}
