import * as React from 'react'
import { Slot } from '@radix-ui/react-slot'

export type ButtonVariant =
  | 'primary'
  | 'secondary'
  | 'destructive'
  | 'outline'
  | 'ghost'
  | 'link'

export type ButtonSize = 'sm' | 'lg' | 'icon'

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
  asChild?: boolean
}

const variantClass: Record<ButtonVariant, string> = {
  primary: 'qs-btn-primary',
  secondary: 'qs-btn-secondary',
  destructive: 'qs-btn-destructive',
  outline: 'qs-btn-outline',
  ghost: 'qs-btn-ghost',
  link: 'qs-btn-link',
}

const sizeClass: Record<ButtonSize, string> = {
  sm: 'qs-btn-sm',
  lg: 'qs-btn-lg',
  icon: 'qs-btn-icon',
}

/**
 * Kit button: the React half of the `qs_button` partial.
 *
 * The component writes the kit component classes, never shadcn utilities, so
 * an island and a Django template share one look and the kit stylesheet stays
 * the source of truth.
 */
function buttonClassName(
  variant: ButtonVariant = 'primary',
  size?: ButtonSize,
  className?: string,
): string {
  return ['qs-btn', variantClass[variant], size ? sizeClass[size] : '', className ?? '']
    .filter(Boolean)
    .join(' ')
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    { className, variant = 'primary', size, asChild = false, type = 'button', ...props },
    ref,
  ) => {
    const Comp = asChild ? Slot : 'button'
    return (
      <Comp
        ref={ref}
        type={asChild ? undefined : type}
        className={buttonClassName(variant, size, className)}
        {...props}
      />
    )
  },
)
Button.displayName = 'Button'
