import type { ComponentProps, ReactNode } from "react";
import { HeadRow, HeadTitle, PageHead } from "@/components/page";
import { Section as Block } from "@/components/section";
import { Button as BaseButton } from "@/components/ui/button";
import { Switch as BaseSwitch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";

/* The Optimize screen (pages/optimize.tsx) was written for the look before this one. These are the parts it was built
   from, under the names and props it uses, drawn with today's controls, so that it works as it did without being drawn
   again. No other screen uses them, nor the colour names at the end of the theme in index.css. */

export type ProjectStatus = "queued" | "running" | "review" | "done" | "failed";
const STATUS: Record<ProjectStatus, string> = { queued: "text-ink-3", running: "text-ink", review: "text-ink", done: "text-rise", failed: "text-danger" };

export function LedLabel({ status, children }: { status: ProjectStatus; children: ReactNode }) {
  return (
    <span className={cn("inline-flex items-center gap-2 text-xs leading-4 font-medium whitespace-nowrap", STATUS[status])}>
      <span aria-hidden className="size-2 shrink-0 rounded-full bg-current" />
      {children}
    </span>
  );
}

export const PageTitle = HeadTitle;
export const TopBar = ({ children }: { children: ReactNode }) => (
  <PageHead>
    <HeadRow>{children}</HeadRow>
  </PageHead>
);

/** A block with room above and below what it holds; one that folds sits inside another block, so it gets its own ground. */
export const Section = ({ bodyClassName, ...props }: ComponentProps<typeof Block>) => (
  <Block bodyClassName={cn("py-4", props.collapsible && "bg-white/4", bodyClassName)} {...props} />
);

export const Button = ({ variant, ...props }: Omit<ComponentProps<typeof BaseButton>, "variant"> & { variant?: "default" | "outline" | "ghost" }) => (
  <BaseButton variant={variant === "outline" ? "secondary" : variant} {...props} />
);

/** There is one size of switch now. */
export const Switch = ({ size: _size, ...props }: ComponentProps<typeof BaseSwitch> & { size?: "sm" }) => <BaseSwitch {...props} />;

export const Badge = ({ variant, children }: { variant: "outline" | "secondary"; children: ReactNode }) => (
  <span className={cn("inline-flex h-5 w-fit shrink-0 items-center rounded-full px-2 text-xs font-medium whitespace-nowrap", variant === "outline" ? "border text-ink-2" : "bg-fill")}>
    {children}
  </span>
);

export const Skeleton = ({ className }: { className: string }) => <div aria-hidden className={cn("animate-pulse bg-fill", className)} />;
