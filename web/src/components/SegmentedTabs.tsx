import { useLayoutEffect, useRef, useState } from 'react';
import type { KeyboardEvent, ReactNode } from 'react';

export type TabVariant = 'pill' | 'expanding' | 'liquid';

export interface SegmentItem {
  id: string;
  label: string;
  icon?: ReactNode;
}

/**
 * Controlled tabs with a moving indicator. Same keyboard model as TabNav: arrows move, the active tab is the
 * only tab stop. `pill` slides a raised pill, `liquid` slides it with an overshoot, `expanding` shows the
 * label only on the active tab (icons required). Motion stops under prefers-reduced-motion.
 */
export function SegmentedTabs({
  label,
  items,
  value,
  onChange,
  variant = 'pill',
}: {
  label: string;
  items: SegmentItem[];
  value: string;
  onChange: (id: string) => void;
  variant?: TabVariant;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const [box, setBox] = useState<{ left: number; width: number } | null>(null);
  const active = Math.max(
    0,
    items.findIndex((i) => i.id === value),
  );

  useLayoutEffect(() => {
    const measure = () => {
      const el = refs.current[active];
      if (el) setBox({ left: el.offsetLeft, width: el.offsetWidth });
    };
    measure();
    // The expanding label changes widths while it animates, so follow the active tab until it settles.
    const el = refs.current[active];
    if (!el || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => {
      observer.disconnect();
    };
  }, [active, items, variant]);

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const move = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (move === undefined) return;
    event.preventDefault();
    const target = (index + move + items.length) % items.length;
    refs.current[target]?.focus();
    const next = items[target];
    if (next) onChange(next.id);
  };

  const indicator =
    variant === 'expanding'
      ? 'bg-brand'
      : variant === 'liquid'
        ? 'bg-surface dark:bg-border shadow-[0_6px_16px_rgb(15_26_36/0.18)] [transition-timing-function:cubic-bezier(0.5,1.7,0.4,0.9)] motion-safe:duration-500'
        : 'bg-brand-subtle [transition-timing-function:cubic-bezier(0.34,1.3,0.64,1)] motion-safe:duration-300';

  return (
    <div
      role="tablist"
      aria-label={label}
      data-variant={variant}
      className="relative inline-flex max-w-full items-center gap-1 overflow-x-auto rounded-full border border-[rgb(255_255_255/0.6)] bg-surface p-1 shadow-pressed dark:border-border"
    >
      {box && (
        <span
          aria-hidden="true"
          data-testid="tab-indicator"
          className={`absolute top-1 bottom-1 rounded-full motion-safe:transition-[left,width] ${indicator}`}
          style={{ left: box.left, width: box.width }}
        />
      )}
      {items.map((item, i) => {
        const selected = i === active;
        const showLabel = variant !== 'expanding' || selected || !item.icon;
        return (
          <button
            key={item.id}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-label={showLabel ? undefined : item.label}
            tabIndex={selected ? 0 : -1}
            onClick={() => {
              onChange(item.id);
            }}
            onKeyDown={(e) => {
              onKeyDown(e, i);
            }}
            className={`relative z-10 flex min-h-touch items-center gap-2 whitespace-nowrap rounded-full px-4 text-small font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${
              selected
                ? variant === 'expanding'
                  ? 'text-on-brand'
                  : 'text-brand'
                : 'text-text-muted hover:text-text'
            }`}
          >
            {item.icon}
            {showLabel && <span>{item.label}</span>}
          </button>
        );
      })}
    </div>
  );
}
