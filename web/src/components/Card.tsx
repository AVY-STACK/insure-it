import type { HTMLAttributes, ReactNode } from 'react';

interface CardProps extends Omit<HTMLAttributes<HTMLElement>, 'title'> {
  title?: ReactNode;
  action?: ReactNode;
}

export function Card({ title, action, children, className = '', ...rest }: CardProps) {
  return (
    <section
      className={`rounded-card border border-border bg-surface p-4 text-text md:p-6 ${className}`}
      {...rest}
    >
      {(title ?? action) && (
        <div className="mb-4 flex items-center justify-between gap-3">
          {title && <h2 className="text-heading font-semibold">{title}</h2>}
          {action}
        </div>
      )}
      {children}
    </section>
  );
}
