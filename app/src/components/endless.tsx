import { Loader2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { t } from "@/i18n";

/** What one "load more" gave: how many videos came, and whether the source has no more. */
export type MoreResult = { added: number; end?: boolean };
export type Endless = { busy: boolean; end: boolean; idle: boolean; error: string | null; run: () => void };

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
  const running = useRef(false);
  const latest = useRef(more);
  latest.current = more;
  useEffect(() => {
    setEnd(false);
    setIdle(false);
    setError(null);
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
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => {
        running.current = false;
        setBusy(false);
      });
  }, []);
  return { busy, end, idle, error, run };
}

/** The bottom of an endless list: loads more when it comes into view (600 px before), or on a click. */
export function EndlessFooter({ endless }: { endless: Endless }) {
  const ref = useRef<HTMLDivElement>(null);
  const { busy, end, idle, error, run } = endless;
  const auto = !busy && !end && !idle && !error;
  useEffect(() => {
    const el = ref.current;
    if (!el || !auto) return;
    const io = new IntersectionObserver((seen) => seen.some((e) => e.isIntersecting) && run(), { rootMargin: "600px 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, [auto, run]);
  return (
    <div ref={ref} className="flex min-h-16 flex-col items-center justify-center gap-2 py-4 text-sm text-muted-foreground">
      {busy ? (
        <span className="flex items-center gap-2">
          <Loader2 className="size-4 animate-spin" />
          {t.endless.loading}
        </span>
      ) : end ? (
        <span>{t.endless.end}</span>
      ) : (
        <>
          {error && <span className="text-destructive">{error}</span>}
          {idle && !error && <span>{t.endless.nothingNew}</span>}
          <Button variant="outline" size="sm" onClick={run}>
            {t.endless.more}
          </Button>
        </>
      )}
    </div>
  );
}
