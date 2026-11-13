import * as React from 'react'

export type BadgeVariant = 'primary' | 'secondary' | 'destructive' | 'outline'

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant
}

const variantClass: Record<BadgeVariant, string> = {
  primary: 'qs-badge-primary',
  secondary: 'qs-badge-secondary',
  destructive: 'qs-badge-destructive',
  outline: 'qs-badge-outline',
}

function badgeClassName(variant: BadgeVariant = 'primary', className?: string): string {
  return ['qs-badge', variantClass[variant], className ?? ''].filter(Boolean).join(' ')
}

/** Kit badge: the React half of the `qs_badge` partial. */
export function Badge({ className, variant = 'primary', ...props }: BadgeProps) {
  return <span className={badgeClassName(variant, className)} {...props} />
}
