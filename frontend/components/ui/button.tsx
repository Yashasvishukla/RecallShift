import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";

const variants = cva("button inline-flex items-center justify-center gap-2", {
  variants: {
    variant: {
      default: "primary",
      secondary: "secondary",
      quiet: "quiet",
      light: "light",
    },
  },
  defaultVariants: { variant: "default" },
});

export function Button({
  asChild,
  variant,
  className = "",
  ...props
}: ComponentProps<"button"> &
  VariantProps<typeof variants> & { asChild?: boolean }) {
  const Component = asChild ? Slot : "button";
  return (
    <Component
      data-slot="button"
      className={variants({ variant, className })}
      {...props}
    />
  );
}
