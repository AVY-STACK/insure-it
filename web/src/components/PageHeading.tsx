import { useEffect, useRef } from 'react';
import type { ReactNode } from 'react';

/** The page h1. It takes focus on mount so screen reader users hear where they landed. */
export function PageHeading({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    ref.current?.focus({ preventScroll: true });
  }, []);
  return (
    <h1
      ref={ref}
      tabIndex={-1}
      className={`text-title font-medium tracking-tight text-text outline-none ${className}`}
    >
      {children}
    </h1>
  );
}
