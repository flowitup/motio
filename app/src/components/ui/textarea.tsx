import * as React from "react"
import { cn } from "cn"
import { useFieldLabel } from "@/components/field-context"

function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  const labelledBy = useFieldLabel(props)
  return (
    <textarea
      data-slot="textarea"
      aria-labelledby={labelledBy}
      className={cn(
        "flex field-sizing-content min-h-16 w-full rounded-[10px] bg-fill px-3 py-2.5 text-sm transition-colors placeholder:text-ink-3 hover:bg-white/11 focus-visible:bg-white/11 focus-visible:outline-offset-0 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:outline-2 aria-invalid:outline-offset-0 aria-invalid:outline-danger",
        className
      )}
      {...props}
    />
  )
}

export { Textarea }
