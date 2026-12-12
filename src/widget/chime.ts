/**
 * A short two-note notification chime, synthesized with WebAudio (no audio file).
 *
 * Browsers block audio until the visitor has interacted with the page, so a chime
 * before any click simply does not play. Failures are always silent.
 */
type AudioCtor = typeof AudioContext;

let ctx: AudioContext | null = null;

function getContext(): AudioContext | null {
  if (ctx) return ctx;
  const w = window as unknown as { AudioContext?: AudioCtor; webkitAudioContext?: AudioCtor };
  const Ctor = w.AudioContext || w.webkitAudioContext;
  if (!Ctor) return null;
  try {
    ctx = new Ctor();
  } catch {
    ctx = null;
  }
  return ctx;
}

export function playChime(): void {
  try {
    const audio = getContext();
    if (!audio) return;
    const play = () => {
      const start = audio.currentTime + 0.01;
      [880, 1318.5].forEach((freq, i) => {
        const osc = audio.createOscillator();
        const gain = audio.createGain();
        const t = start + i * 0.12;
        osc.type = 'sine';
        osc.frequency.setValueAtTime(freq, t);
        gain.gain.setValueAtTime(0.0001, t);
        gain.gain.exponentialRampToValueAtTime(0.08, t + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.35);
        osc.connect(gain).connect(audio.destination);
        osc.start(t);
        osc.stop(t + 0.4);
      });
    };
    if (audio.state === 'suspended') {
      audio.resume().then(play).catch(() => undefined);
    } else {
      play();
    }
  } catch {
    // Never let a notification sound break the widget.
  }
}
