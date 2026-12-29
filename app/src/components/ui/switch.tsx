"use client"

import { Switch as SwitchPrimitive } from "@base-ui/react/switch"
import { cn } from "cn"
import { useFieldLabel } from "@/components/field-context"

function Switch({ className, ...props }: SwitchPrimitive.Root.Props) {
  const labelledBy = useFieldLabel(props)
  return (
    <SwitchPrimitive.Root
      data-slot="switch"
      aria-labelledby={labelledBy}
      className={cn(
        "peer relative inline-flex h-6 w-10 shrink-0 items-center rounded-full transition-colors after:absolute after:-inset-x-2 after:-inset-y-2 data-checked:bg-primary data-unchecked:bg-white/20 data-disabled:cursor-not-allowed data-disabled:opacity-50",
        className
      )}
      {...props}
    >
      <SwitchPrimitive.Thumb
        data-slot="switch-thumb"
        className="pointer-events-none ml-[3px] block size-[18px] rounded-full transition-transform data-checked:translate-x-4 data-checked:bg-on-primary data-unchecked:translate-x-0 data-unchecked:bg-ink"
      />
    </SwitchPrimitive.Root>
  )
}

export { Switch }
