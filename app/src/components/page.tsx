import { Menu } from "@base-ui/react/menu";
import { Popover } from "@base-ui/react/popover";
import { CaretDownIcon, CheckIcon, DotsThreeIcon, LinkIcon, MagnifyingGlassIcon, SlidersHorizontalIcon, XIcon } from "@phosphor-icons/react";
import { useRef, useState, type ComponentProps, type KeyboardEvent, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

/**
 * The parts every screen's top is made of: big tabs (or one big title) with the search box on their right, then a row
 * of chips on the left and quiet filters on the right. It sticks to the top; see `.page-head` in index.css.
 */
export function PageHead({ children }: { children: ReactNode }) {
  return <header className="page-head sticky top-0 z-5 isolate grid gap-2.5 px-4 pt-3.5 pb-3 min-[1140px]:pr-6 min-[1140px]:pl-5">{children}</header>;
}

export function HeadRow({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("flex min-w-0 items-center gap-4", className)} {...props} />;
}

/** A screen with nothing to switch between has one title, in the tabs' type. */
export function HeadTitle({ children }: { children: ReactNode }) {
  return <h1 className="min-w-0 flex-1 truncate text-[21px] leading-[42px] font-semibold tracking-[-0.02em]">{children}</h1>;
}

export type HeadTab<T extends string> = { id: T; label: string; count?: number; dot?: string };

/** Big tabs: one source, one list or one group of settings at a time. Left and right arrows move between them. `dot`
 * marks a tab, and says why. */
export function HeadTabs<T extends string>({
  tabs,
  value,
  onChange,
  label,
}: {
  tabs: HeadTab<T>[];
  value: T;
  onChange: (id: T) => void;
  label: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const onKeyDown = (e: KeyboardEvent) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step || e.metaKey || e.ctrlKey || e.altKey) return;
    e.preventDefault();
    e.stopPropagation(); // the same arrows move between videos on the page
    const at = tabs.findIndex((x) => x.id === value);
    const next = tabs[(at + step + tabs.length) % tabs.length];
    onChange(next.id);
    box.current?.querySelector<HTMLElement>(`[data-tab="${CSS.escape(next.id)}"]`)?.focus();
  };
  return (
    <div
      ref={box}
      role="tablist"
      aria-label={label}
      onKeyDown={onKeyDown}
      className="no-scrollbar flex min-w-0 flex-1 gap-[18px] overflow-x-auto min-[1140px]:gap-[26px]"
    >
      {tabs.map((x) => {
        const on = x.id === value;
        return (
          <button
            key={x.id}
            type="button"
            role="tab"
            data-tab={x.id}
            aria-selected={on}
            tabIndex={on ? 0 : -1}
            onClick={() => onChange(x.id)}
            className={cn(
              "relative h-[42px] shrink-0 rounded-md text-[19px] leading-[42px] font-semibold tracking-[-0.02em] whitespace-nowrap transition-colors focus-visible:-outline-offset-2 min-[1140px]:text-[21px]",
              on
                ? "text-white after:absolute after:bottom-px after:left-1/2 after:-ml-[11px] after:h-[3px] after:w-[22px] after:rounded-full after:bg-ink"
                : "text-[#A4A7B4] hover:text-[#E3E4E9]",
            )}
          >
            {x.label}
            {x.count !== undefined && x.count > 0 && <span className="ml-1.5 text-sm font-medium tracking-normal text-ink-3">{x.count}</span>}
            {x.dot && <span role="img" aria-label={x.dot} title={x.dot} className="absolute top-2 -right-2 size-1.5 rounded-full bg-ink" />}
          </button>
        );
      })}
    </div>
  );
}

/** The search box of the head. `children` is a panel that hangs under it while it has the focus; a click on one of its
 * lines closes it, unless the line has `data-stay`. `wide`: the box is what the screen is for, and takes the row. */
export function SearchBox({
  id,
  value,
  onChange,
  onSubmit,
  placeholder,
  label,
  children,
  wide,
  icon = "search",
  autoFocus,
}: {
  id?: string;
  value: string;
  onChange: (v: string) => void;
  onSubmit?: () => void;
  placeholder: string;
  label: string;
  children?: ReactNode;
  wide?: boolean;
  icon?: "search" | "link";
  autoFocus?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  return (
    <div
      className={cn("relative", wide ? "max-w-[660px] min-w-0 flex-1" : "w-[220px] shrink-0 min-[1140px]:w-[300px]")}
      onFocus={() => setOpen(true)}
      onBlur={(e) => !e.currentTarget.contains(e.relatedTarget) && setOpen(false)}
      onKeyDown={(e) => {
        if (e.key !== "Escape") return;
        e.stopPropagation();
        if (value) onChange("");
        else input.current?.blur();
      }}
    >
      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          onSubmit?.();
        }}
        className={cn(
          "flex items-center gap-[9px] rounded-[10px] bg-white/9 pr-1.5 pl-3 text-[#B4B7C2] transition-colors focus-within:bg-white/13 focus-within:shadow-[0_0_0_2px_rgb(255_255_255/0.85)] hover:bg-white/13",
          wide ? "h-[42px]" : "h-[38px]",
        )}
      >
        {icon === "link" ? <LinkIcon className="size-[18px] shrink-0" /> : <MagnifyingGlassIcon className="size-[18px] shrink-0" />}
        <input
          ref={input}
          id={id}
          type="text"
          value={value}
          onChange={(e) => {
            setOpen(true);
            onChange(e.target.value);
          }}
          placeholder={placeholder}
          aria-label={label}
          autoFocus={autoFocus}
          spellCheck={false}
          autoComplete="off"
          className={cn("min-w-0 flex-1 bg-transparent text-white outline-none placeholder:text-[#A9ACB8]", wide ? "text-[15px]" : "text-sm")}
        />
        {value && (
          <button
            type="button"
            aria-label={t.page.clear}
            onClick={() => {
              onChange("");
              input.current?.focus();
            }}
            className="grid size-7 place-items-center rounded-md hover:bg-fill hover:text-white"
          >
            <XIcon weight="bold" className="size-3.5" />
          </button>
        )}
      </form>
      {open && children && (
        <div
          // the focus stays in the input: macOS gives a clicked button none, and the panel would close before the click
          onMouseDown={(e) => e.preventDefault()}
          onClick={(e) => {
            const line = (e.target as HTMLElement).closest("button");
            if (!line || line.hasAttribute("data-stay")) return;
            setOpen(false);
            input.current?.blur();
          }}
          className={cn("absolute right-0 z-9 animate-fade overflow-hidden rounded-[14px] bg-menu p-1.5 shadow-float", wide ? "top-[50px] left-0" : "top-[46px] w-[340px]")}
        >
          {children}
        </div>
      )}
    </div>
  );
}

/** One line of the panel under the search box, or of a menu made by hand. */
export function PanelItem({ className, ...props }: ComponentProps<"button">) {
  return (
    <button
      type="button"
      className={cn(
        "flex min-h-[38px] w-full items-center gap-2.5 rounded-[9px] px-3 py-2 text-left text-sm font-medium transition-colors hover:bg-fill focus-visible:-outline-offset-2 disabled:opacity-50 [&_svg]:size-[18px] [&_svg]:shrink-0",
        className,
      )}
      {...props}
    />
  );
}
export const PanelTitle = ({ children }: { children: ReactNode }) => <p className="px-3 pt-2 pb-1.5 text-[12.5px] leading-4 text-ink-3">{children}</p>;

/** Chips scroll sideways and fade out where they go on. */
export function ChipRow({ children, label }: { children: ReactNode; label: string }) {
  return (
    <div role="group" aria-label={label} className="no-scrollbar fade-right -my-1 flex min-w-0 flex-1 gap-2 overflow-x-auto py-1 pr-7">
      {children}
    </div>
  );
}

export function Chip({ on, picture, children, className, ...props }: ComponentProps<"button"> & { on?: boolean; picture?: string | null }) {
  return (
    <button
      type="button"
      aria-pressed={!!on}
      className={cn(
        "flex h-[34px] shrink-0 items-center gap-[7px] rounded-full px-[13px] text-[13.5px] leading-5 font-medium whitespace-nowrap transition-colors",
        on ? "bg-ink text-on-primary" : "bg-fill text-[#E9EAEE] hover:bg-fill-2",
        className,
      )}
      {...props}
    >
      {picture && <img src={picture} alt="" referrerPolicy="no-referrer" className="-ml-[9px] size-[26px] rounded-full object-cover" />}
      {children}
    </button>
  );
}

/** The filters of a screen, quiet, at the right end of the second row. */
export const Filters = ({ children }: { children: ReactNode }) => <div className="ml-auto flex shrink-0 items-center gap-0.5">{children}</div>;

const FILTER =
  "relative flex h-[34px] items-center gap-1.5 rounded-[9px] px-2.5 text-[13.5px] font-medium whitespace-nowrap text-ink-2 transition-colors hover:bg-fill hover:text-white disabled:opacity-50 data-popup-open:bg-fill data-popup-open:text-white";

/** A filter that is one button (read again, hide what is seen). */
export function FilterButton({ on, className, ...props }: ComponentProps<"button"> & { on?: boolean }) {
  return <button type="button" className={cn(FILTER, on && "bg-fill text-white", className)} {...props} />;
}

const POPUP =
  "max-h-(--available-height) origin-(--transform-origin) overflow-y-auto rounded-[14px] bg-menu text-[#E9EAEE] shadow-float outline-none data-open:animate-in data-open:fade-in-0 data-open:zoom-in-97";
const ITEM = "flex min-h-[38px] w-full cursor-default items-center gap-2.5 rounded-[9px] px-3 text-sm font-medium whitespace-nowrap outline-none select-none data-highlighted:bg-fill data-disabled:opacity-45 [&_svg]:size-[18px] [&_svg]:shrink-0";
const RULE = "relative mt-[11px] before:absolute before:inset-x-1 before:-top-1.5 before:h-px before:bg-line";

export type Check = { label: string; on: boolean; onChange: (on: boolean) => void };

/** One choice from a list, as quiet text with a caret. `checks` adds yes/no lines under the list. */
export function FilterMenu<T extends string>({
  value,
  onChange,
  options,
  label,
  text,
  checks,
  className,
}: {
  value: T;
  onChange: (v: T) => void;
  options: [T, string][];
  label: string; // what the filter is, for a screen reader and the tooltip
  text?: string; // what the button says, when it is not the chosen option's name
  checks?: Check[];
  className?: string;
}) {
  const shown = text ?? options.find(([k]) => k === value)?.[1] ?? value;
  return (
    <Menu.Root>
      <Menu.Trigger aria-label={`${label}: ${shown}`} title={label} className={cn(FILTER, className)}>
        <span className="max-w-44 truncate">{shown}</span>
        <CaretDownIcon weight="bold" className="size-3" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner sideOffset={6} align="end" className="isolate z-50">
          <Menu.Popup className={cn(POPUP, "min-w-[212px] p-1.5")}>
            <Menu.RadioGroup value={value} onValueChange={(v) => onChange(v as T)}>
              {options.map(([k, name]) => (
                <Menu.RadioItem key={k} value={k} closeOnClick className={cn(ITEM, "justify-between gap-3.5")}>
                  <span>{name}</span>
                  <Menu.RadioItemIndicator>
                    <CheckIcon weight="bold" className="size-4" />
                  </Menu.RadioItemIndicator>
                </Menu.RadioItem>
              ))}
            </Menu.RadioGroup>
            {checks?.map((c, i) => (
              <Menu.CheckboxItem key={c.label} checked={c.on} onCheckedChange={c.onChange} className={cn(ITEM, "justify-between gap-3.5", i === 0 && options.length > 0 && RULE)}>
                <span>{c.label}</span>
                <Menu.CheckboxItemIndicator>
                  <CheckIcon weight="bold" className="size-4" />
                </Menu.CheckboxItemIndicator>
              </Menu.CheckboxItem>
            ))}
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}

export type FilterGroup = { label: string; hint?: string; value: string; options: [string, string][]; onChange: (v: string) => void };

/** The filters used less often, together behind one button: a line of chips for each. `children` go under them. */
export function FilterPanel({ groups, changed, onReset, children }: { groups: FilterGroup[]; changed: number; onReset: () => void; children?: ReactNode }) {
  return (
    <Popover.Root>
      <Popover.Trigger className={cn(FILTER, changed > 0 && "text-white")}>
        <SlidersHorizontalIcon className="size-[18px]" />
        {t.page.filters}
        {changed > 0 && <b className="grid size-[18px] place-items-center rounded-full bg-ink text-xs font-semibold text-on-primary">{changed}</b>}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={6} align="end" className="isolate z-50">
          <Popover.Popup data-filters className={cn(POPUP, "grid w-[400px] gap-4 p-4")}>
            {groups.map((g) => (
              <div key={g.label} role="radiogroup" aria-label={g.label} title={g.hint}>
                <p className="mb-2 text-[12.5px] leading-4 text-ink-3">{g.label}</p>
                <div className="flex flex-wrap gap-1.5">
                  {g.options.map(([k, name]) => (
                    <button
                      key={k}
                      type="button"
                      role="radio"
                      aria-checked={g.value === k}
                      onClick={() => g.onChange(k)}
                      className={cn("h-[30px] rounded-full px-3 text-[13px] font-medium whitespace-nowrap transition-colors", g.value === k ? "bg-ink text-on-primary" : "bg-fill text-[#E9EAEE] hover:bg-fill-2")}
                    >
                      {name}
                    </button>
                  ))}
                </div>
              </div>
            ))}
            {children}
            {changed > 0 && (
              <button type="button" onClick={onReset} className="justify-self-start rounded-md text-[13px] font-medium text-ink-2 underline decoration-ink-3 underline-offset-4 hover:text-white">
                {t.page.resetFilters}
              </button>
            )}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}

/** What can be done with one thing, or with all that is shown, behind three dots. */
export function ActionMenu({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <Menu.Root>
      <Menu.Trigger aria-label={label} title={label} className={cn(FILTER, "px-2", className)}>
        <DotsThreeIcon weight="bold" className="size-5" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner sideOffset={6} align="end" className="isolate z-50">
          <Menu.Popup className={cn(POPUP, "min-w-[212px] p-1.5")}>{children}</Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}
export function ActionItem({ danger, rule, className, ...props }: Menu.Item.Props & { danger?: boolean; rule?: boolean }) {
  return <Menu.Item className={cn(ITEM, danger && "text-danger", rule && RULE, className as string)} {...props} />;
}

/** A quiet notice in the page: something is missing, failed, or worth knowing. */
export function Notice({ tone = "plain", icon, children, action }: { tone?: "plain" | "danger"; icon?: ReactNode; children: ReactNode; action?: ReactNode }) {
  return (
    <div
      role={tone === "danger" ? "alert" : undefined}
      className={cn(
        "flex flex-wrap items-center gap-x-4 gap-y-2.5 rounded-[14px] px-4 py-3 text-sm [&_svg]:shrink-0",
        tone === "danger" ? "bg-danger/10 text-danger" : "bg-fill text-ink-2",
      )}
    >
      {icon}
      <div className="min-w-0 flex-1 basis-60 text-pretty">{children}</div>
      {action}
    </div>
  );
}

/** Nothing to show: what this screen is for, and the one thing to do about it. */
export function Empty({ icon, title, children, action }: { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="mx-auto flex max-w-[660px] flex-col items-center gap-2 px-6 py-[12vh] text-center">
      {icon && <span className="mb-3 text-ink-3 [&_svg]:size-10">{icon}</span>}
      <h2 className="text-xl leading-7 font-semibold tracking-[-0.02em] text-balance">{title}</h2>
      {children && <div className="text-sm text-pretty text-ink-2 [&>p]:mx-auto [&>p]:max-w-[420px]">{typeof children === "string" ? <p>{children}</p> : children}</div>}
      {action && <div className="mt-4 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  );
}
