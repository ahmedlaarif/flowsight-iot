/**
 * Web Audio API clinical alert chime generator (zero external audio files).
 */

let audioCtx = null;

function ensureContext() {
  if (typeof window === "undefined") return null;
  const Ctx = window.AudioContext || window.webkitAudioContext;
  if (!Ctx) return null;
  if (!audioCtx) {
    audioCtx = new Ctx();
  }
  if (audioCtx.state === "suspended") {
    audioCtx.resume().catch(() => {});
  }
  return audioCtx;
}

export function playAlertChime(severity = "warning") {
  const ctx = ensureContext();
  if (!ctx) return;

  const now = ctx.currentTime;
  const notes =
    severity === "critical"
      ? [
          { freq: 880, start: 0, dur: 0.14 },
          { freq: 660, start: 0.17, dur: 0.14 },
          { freq: 880, start: 0.34, dur: 0.22 },
        ]
      : [
          { freq: 587.33, start: 0, dur: 0.16 },
          { freq: 783.99, start: 0.2, dur: 0.2 },
        ];

  notes.forEach(({ freq, start, dur }) => {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = severity === "critical" ? "triangle" : "sine";
    osc.frequency.setValueAtTime(freq, now + start);

    gain.gain.setValueAtTime(0.001, now + start);
    gain.gain.exponentialRampToValueAtTime(0.14, now + start + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.001, now + start + dur);

    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now + start);
    osc.stop(now + start + dur + 0.02);
  });
}
