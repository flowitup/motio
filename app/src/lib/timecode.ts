/** Times of a film: 75.5 → "1:15", 3725 → "1:02:05"; and back from what a person types. */
export function clock(sec: number | null | undefined, tenths = false): string {
  if (sec == null || !Number.isFinite(sec)) return "—";
  const s = Math.max(0, sec);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rest = s % 60;
  const ss = tenths ? rest.toFixed(1).padStart(4, "0") : String(Math.floor(rest)).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

/** "1:15", "1:02:05", "75" or "75.5" → seconds; null when it is not a time. */
export function parseClock(text: string): number | null {
  const v = text.trim().replace(",", ".");
  if (!v) return null;
  if (/^\d+(\.\d+)?$/.test(v)) return Number(v);
  const m = /^(?:(\d+):)?(\d{1,2}):(\d{1,2}(?:\.\d+)?)$/.exec(v);
  if (!m) return null;
  const [h, mm, ss] = [Number(m[1] ?? 0), Number(m[2]), Number(m[3])];
  if (mm >= 60 && m[1] !== undefined) return null;
  if (ss >= 60) return null;
  return h * 3600 + mm * 60 + ss;
}
