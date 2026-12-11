import * as React from 'react'

export type AlertVariant =
  | 'default'
  | 'info'
  | 'success'
  | 'warning'
  | 'destructive'
  | 'error'

export interface AlertProps extends React.HTMLAttributes<HTMLDivElement> {
  variant?: AlertVariant
}

function parts(base: string, className?: string): string {
  return [base, className ?? ''].filter(Boolean).join(' ')
}

/** Kit alert: the React half of the `qs_alert` partial family. */
export function Alert({ className, variant = 'default', ...props }: AlertProps) {
  return <div role="alert" className={parts(`qs-alert qs-alert-${variant}`, className)} {...props} />
}

export function AlertTitle({ className, ...props }: React.HTMLAttributes<HTMLHeadingElement>) {
  return <h4 className={parts('qs-alert-title', className)} {...props} />
}

export function AlertDescription({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={parts('qs-alert-description', className)} {...props} />
}
