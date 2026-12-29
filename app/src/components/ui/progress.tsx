"use client"

import { Progress as ProgressPrimitive } from "@base-ui/react/progress"
import { cn } from "cn"

/** A thin white bar on a faint track. */
function Progress({ className, value, ...props }: ProgressPrimitive.Root.Props) {
  return (
    <ProgressPrimitive.Root value={value} data-slot="progress" className={cn("w-full", className)} {...props}>
      <ProgressPrimitive.Track className="relative flex h-1 w-full items-center overflow-hidden rounded-full bg-fill-2">
        <ProgressPrimitive.Indicator className="h-full rounded-full bg-primary transition-all" />
      </ProgressPrimitive.Track>
    </ProgressPrimitive.Root>
  )
}

export { Progress }
