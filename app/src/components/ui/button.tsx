import { Button as ButtonPrimitive } from "@base-ui/react/button"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"

/* Every button is a pill. White is the one thing to do; the rest is a quiet fill, `glass` sits on a picture. */
const buttonVariants = cva(
  "group/button inline-flex shrink-0 items-center justify-center rounded-full text-sm font-semibold whitespace-nowrap transition-colors select-none disabled:cursor-not-allowed disabled:opacity-45 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        default: "bg-primary text-on-primary not-disabled:hover:bg-[#E9EAEE]",
        secondary: "bg-fill text-ink not-disabled:hover:bg-fill-2 aria-expanded:bg-fill-2",
        glass: "bg-white/17 text-white backdrop-blur-md not-disabled:hover:bg-white/27",
        ghost: "text-ink-2 not-disabled:hover:bg-fill not-disabled:hover:text-ink aria-expanded:bg-fill aria-expanded:text-ink",
        destructive: "bg-danger/12 text-danger not-disabled:hover:bg-danger/20",
        link: "rounded-md text-ink underline decoration-ink-3 underline-offset-4 not-disabled:hover:decoration-ink",
      },
      size: {
        default: "h-[38px] gap-[7px] px-4 has-[>svg:first-child]:pl-3.5",
        xs: "h-7 gap-1 px-2.5 text-[12.5px] [&_svg:not([class*='size-'])]:size-3.5",
        sm: "h-[34px] gap-1.5 px-3.5 text-[13.5px] has-[>svg:first-child]:pl-3",
        icon: "size-[38px]",
        "icon-sm": "size-[34px]",
        "icon-xs": "size-[30px]",
        text: "h-auto gap-1 p-0",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

function Button({
  className,
  variant = "default",
  size = "default",
  ...props
}: ButtonPrimitive.Props & VariantProps<typeof buttonVariants>) {
  return (
    <ButtonPrimitive
      data-slot="button"
      data-variant={variant}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
