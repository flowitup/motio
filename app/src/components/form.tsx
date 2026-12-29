import { useId, useRef, type ReactNode } from "react";
import { FieldLabelContext } from "@/components/field-context";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";

const CONTROL = "input:not([type=hidden]):not([type=file]):not(:disabled), textarea:not(:disabled), [role=combobox], [role=switch]";

/** The control under a label (Input, Textarea, Select, Switch) takes its name from it, and a click on the label focuses it. */
function useLabel() {
  const labelId = useId();
  const box = useRef<HTMLDivElement>(null);
  return { labelId, box, focusControl: () => box.current?.querySelector<HTMLElement>(CONTROL)?.focus() };
}

/** A label above its control. */
export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  const { labelId, box, focusControl } = useLabel();
  return (
    <FieldLabelContext.Provider value={labelId}>
      <div ref={box} className="grid gap-1.5">
        <Label id={labelId} onClick={focusControl}>
          {label}
        </Label>
        {children}
        {hint && <p className="text-xs leading-[18px] text-ink-3">{hint}</p>}
      </div>
    </FieldLabelContext.Provider>
  );
}

/** One line of a settings panel: what it is on the left, its control on the right, a hairline between two lines. */
export function Row({ label, hint, children, className }: { label: string; hint?: ReactNode; children: ReactNode; className?: string }) {
  const { labelId, box, focusControl } = useLabel();
  return (
    <FieldLabelContext.Provider value={labelId}>
      <div ref={box} className={cn("flex min-h-[62px] items-center gap-6 border-t border-line py-3 first:border-t-0", className)}>
        <div className="min-w-0 flex-1">
          <Label id={labelId} onClick={focusControl} className="text-sm">
            {label}
          </Label>
          {hint && <div className="mt-0.5 max-w-[520px] text-[12.5px] leading-[18px] text-pretty text-ink-3">{hint}</div>}
        </div>
        {children}
      </div>
    </FieldLabelContext.Provider>
  );
}

/** One of a few short values, all in sight. */
export function Pills<T extends string>({ value, onChange, options, label, disabled }: { value: T; onChange: (v: T) => void; options: [T, string][]; label: string; disabled?: boolean }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex w-fit shrink-0 rounded-full bg-fill p-[3px]">
      {options.map(([k, name]) => (
        <button
          key={k}
          type="button"
          role="radio"
          aria-checked={value === k}
          disabled={disabled}
          onClick={() => onChange(k)}
          className={cn("h-8 rounded-full px-3.5 text-[13.5px] font-medium whitespace-nowrap transition-colors disabled:opacity-50", value === k ? "bg-ink text-on-primary" : "text-ink-2 hover:text-white")}
        >
          {name}
        </button>
      ))}
    </div>
  );
}

export function Choice({
  value,
  onChange,
  options,
  className,
  label,
}: {
  value: string;
  onChange: (v: string) => void;
  options: [string, string][];
  className?: string;
  label?: string; // accessible name when the Choice is not inside a Field
}) {
  return (
    <Select value={value} onValueChange={(v) => v != null && onChange(v)}>
      <SelectTrigger className={className ?? "w-full"} aria-label={label}>
        <SelectValue>{(v: string) => options.find(([k]) => k === v)?.[1] ?? v}</SelectValue>
      </SelectTrigger>
      <SelectContent>
        {options.map(([k, label]) => (
          <SelectItem key={k} value={k}>
            {label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
