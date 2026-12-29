import { CaretRightIcon } from "@phosphor-icons/react";
import { useId, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * A block of a long form: its title above, the panel under it. The first block of a tab needs no title. `aside` is a
 * short readout at the title's right. `collapsible` folds the panel behind the title.
 */
export function Section({
  id,
  title,
  aside,
  children,
  collapsible,
  defaultOpen = true,
  bodyClassName,
}: {
  id?: string;
  title?: string;
  aside?: ReactNode;
  children: ReactNode;
  collapsible?: boolean;
  defaultOpen?: boolean;
  bodyClassName?: string;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const body = useId();
  const shown = !collapsible || open;
  return (
    <section id={id} className="scroll-mt-32">
      {title && (
        <div className="mb-2.5 flex items-center gap-3 pr-1 pl-1">
          <h2 className="text-[15px] leading-6 font-semibold tracking-[-0.01em]">
            {collapsible ? (
              <button type="button" aria-expanded={open} aria-controls={body} onClick={() => setOpen((o) => !o)} className="flex items-center gap-1.5 rounded-md hover:text-white">
                {title}
                <CaretRightIcon aria-hidden weight="bold" className={cn("size-3.5 text-ink-3 transition-transform", open && "rotate-90")} />
              </button>
            ) : (
              title
            )}
          </h2>
          {aside && <div className="ml-auto min-w-0 truncate text-[13px] text-ink-3">{aside}</div>}
        </div>
      )}
      <div id={body} hidden={!shown} className={cn("rounded-[18px] bg-panel px-4", bodyClassName)}>
        {children}
      </div>
    </section>
  );
}
