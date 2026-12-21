import { forwardRef } from 'react';
import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { SpinnerIcon } from './icons';

type Variant = 'primary' | 'secondary' | 'quiet' | 'destructive';

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  /** Busy keeps the width, shows a spinner and ignores clicks. Pass the busy label as children. */
  busy?: boolean;
  fullWidth?: boolean;
  children: ReactNode;
}

const base =
  'inline-flex min-h-touch items-center justify-center gap-2 rounded-control px-4 font-medium transition-colors duration-(--ii-duration) disabled:cursor-not-allowed disabled:bg-border disabled:text-text-muted disabled:border-transparent aria-disabled:cursor-not-allowed';

const variants: Record<Variant, string> = {
  primary: 'bg-brand text-on-brand shadow-soft-sm hover:bg-brand-hover active:shadow-pressed',
  secondary:
    'border border-control-border bg-surface text-brand shadow-soft-sm hover:bg-brand-subtle active:shadow-pressed',
  quiet: 'bg-transparent text-brand hover:bg-brand-subtle',
  destructive: 'bg-danger-text text-on-danger hover:underline',
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  {
    variant = 'primary',
    busy = false,
    fullWidth = false,
    className = '',
    children,
    onClick,
    type = 'button',
    ...rest
  },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      aria-disabled={busy || undefined}
      onClick={(event) => {
        if (busy) {
          event.preventDefault();
          return;
        }
        onClick?.(event);
      }}
      className={`${base} ${variants[variant]} ${fullWidth ? 'w-full' : ''} ${className}`}
      {...rest}
    >
      {busy && <SpinnerIcon />}
      {children}
    </button>
  );
});
