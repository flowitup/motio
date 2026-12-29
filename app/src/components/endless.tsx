import { CircleNotchIcon } from "@phosphor-icons/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { t } from "@/i18n";

/** What one "load more" gave: how many videos came, and whether the source has no more. */
export type MoreResult = { added: number; end?: boolean; note?: string };
/** `note`: the source's own words on why it has no more (Douyin without the owner's cookies, say). */
export type Endless = { busy: boolean; end: boolean; idle: boolean; error: string | null; note: string | null; run: () => void };

/**
 * Endless scroll (owner, 2026-12-29: "tôi cần cứ kéo xuống (scroll down) thì load liên tục như douyin top pick"):
 * `more` loads the next videos. After a load that brought none (and the source may have more), it waits for a click,
 * so a source with nothing new is not asked again and again. `reset` starts over (another account, list, tab).
 */
export function useEndless(more: () => Promise<MoreResult>, reset: string): Endless {
  const [busy, setBusy] = useState(false);
  const [end, setEnd] = useState(false);
  const [idle, setIdle] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const running = useRef(false);
  const latest = useRef(more);
  latest.current = more;
  useEffect(() => {
    setEnd(false);
    setIdle(false);
    setError(null);
    setNote(null);
  }, [reset]);
  const run = useCallback(() => {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError(null);
    latest
      .current()
      .then((r) => {
        setEnd(!!r.end);
        setIdle(!r.end && r.added === 0);
        setNote(r.note ?? null);
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => {
        running.current = false;
        setBusy(false);
      });
  }, []);
  return { busy, end, idle, error, note, run };
}

/** The bottom of an endless list: loads more 600 px before it comes into view, or on a click. */
export function EndlessFooter({ endless, endText }: { endless: Endless; endText?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const { busy, end, idle, error, note, run } = endless;
  const auto = !busy && !end && !idle && !error;
  useEffect(() => {
    const el = ref.current;
    if (!el || !auto) return;
    // the page scrolls inside <main>, so the margin has to be counted from it, not from the window
    const io = new IntersectionObserver((seen) => seen.some((e) => e.isIntersecting) && run(), { root: el.closest("main"), rootMargin: "600px 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, [auto, run]);
  return (
    <div ref={ref} aria-live="polite" className="flex min-h-24 flex-col items-center justify-center gap-3 px-6 pt-1 pb-11 text-center text-[13.5px] text-ink-3">
      {busy ? (
        <span className="flex items-center gap-2">
          <CircleNotchIcon className="size-4 animate-spin" />
          {t.endless.loading}
        </span>
      ) : end ? (
        <span className="max-w-[46ch] text-pretty">{note ?? endText ?? t.endless.end}</span>
      ) : (
        <>
          {error && <span className="text-danger">{error}</span>}
          {idle && !error && <span>{t.endless.nothingNew}</span>}
          {(error || idle) && (
            <Button variant="secondary" size="sm" onClick={run}>
              {t.endless.more}
            </Button>
          )}
        </>
      )}
    </div>
  );
}
