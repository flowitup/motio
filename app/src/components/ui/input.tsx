import * as React from "react"
import { Input as InputPrimitive } from "@base-ui/react/input"
import { cn } from "cn"
import { useFieldLabel } from "@/components/field-context"

function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  const labelledBy = useFieldLabel(props)
  return (
    <InputPrimitive
      type={type}
      aria-labelledby={labelledBy}
      data-slot="input"
      className={cn(
        "h-10 w-full min-w-0 rounded-[10px] bg-fill px-3 text-sm transition-colors file:inline-flex file:h-6 file:border-0 file:bg-transparent file:text-sm file:font-medium file:text-ink placeholder:text-ink-3 hover:bg-white/11 focus-visible:bg-white/11 focus-visible:outline-offset-0 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:outline-2 aria-invalid:outline-offset-0 aria-invalid:outline-danger",
        className
      )}
      {...props}
    />
  )
}

export { Input }
