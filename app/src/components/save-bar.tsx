import { CheckIcon, CircleNotchIcon } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { t } from "@/i18n";

/** What was changed and not saved yet, at the bottom of what holds it. `saved` says so for a moment; else nothing shows. */
export function SaveBar({ n, pending, error, saved, onSave, onDiscard }: { n: number; pending: boolean; error?: string; saved?: boolean; onSave: () => void; onDiscard: () => void }) {
  if (!n && !error && !saved) return null;
  return (
    <div role="status" className="pointer-events-none sticky bottom-[22px] z-4 mt-5 flex justify-center">
      <div className="pointer-events-auto flex max-w-full animate-rise-in items-center gap-1.5 rounded-full bg-raised p-1.5 shadow-float">
        {error && <span className="max-w-[46ch] truncate pr-1 pl-3 text-[13.5px] text-danger" title={error}>{error}</span>}
        {!n && !error ? (
          <span className="flex h-[38px] items-center gap-2 px-4 text-sm font-semibold">
            <CheckIcon weight="bold" className="size-4 text-rise" />
            {t.common.saved}
          </span>
        ) : (
          <>
            <Button onClick={onSave} disabled={!n || pending}>
              {pending && <CircleNotchIcon className="animate-spin" />}
              {t.common.saveChanges(n)}
            </Button>
            <Button variant="ghost" onClick={onDiscard} disabled={pending}>
              {t.common.discard}
            </Button>
          </>
        )}
      </div>
    </div>
  );
}
