import { useRef } from 'react';
import type { KeyboardEvent, ReactNode } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';

export interface TabDef {
  to: string;
  label: string;
}

/**
 * ARIA tabs where every tab has its own URL. Arrow keys move between tabs, Enter or Space opens.
 * With six or more tabs a phone gets a labelled select instead of a scrolling row.
 */
export function TabNav({
  label,
  tabs,
  children,
}: {
  label: string;
  tabs: TabDef[];
  children: ReactNode;
}) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const refs = useRef<(HTMLAnchorElement | null)[]>([]);
  const activeIndex = Math.max(
    0,
    tabs.findIndex((t) => pathname === t.to || pathname.startsWith(`${t.to}/`)),
  );

  const onKeyDown = (event: KeyboardEvent<HTMLElement>, index: number) => {
    const move = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (move === undefined) return;
    event.preventDefault();
    const target = (index + move + tabs.length) % tabs.length;
    refs.current[target]?.focus();
  };

  return (
    <div className="flex flex-col gap-4">
      {tabs.length >= 6 && (
        <div className="md:hidden">
          <label htmlFor="tab-select" className="mb-1 block text-small font-medium">
            {label}
          </label>
          <select
            id="tab-select"
            value={tabs[activeIndex]?.to}
            onChange={(e) => void navigate(e.target.value)}
            data-testid="tab-select"
            className="min-h-touch w-full rounded-control border border-control-border bg-surface px-3 text-body"
          >
            {tabs.map((t) => (
              <option key={t.to} value={t.to}>
                {t.label}
              </option>
            ))}
          </select>
        </div>
      )}
      <div
        role="tablist"
        aria-label={label}
        className={`flex gap-1 overflow-x-auto border-b border-border ${tabs.length >= 6 ? 'hidden md:flex' : ''}`}
      >
        {tabs.map((t, i) => (
          <NavLink
            key={t.to}
            to={t.to}
            role="tab"
            ref={(el) => {
              refs.current[i] = el;
            }}
            aria-selected={i === activeIndex}
            tabIndex={i === activeIndex ? 0 : -1}
            onKeyDown={(e) => {
              onKeyDown(e, i);
            }}
            data-testid={`tab-${t.to.split('/').pop() ?? ''}`}
            className={`-mb-px flex min-h-touch items-center whitespace-nowrap border-b-2 px-4 text-small font-medium ${
              i === activeIndex
                ? 'border-brand text-brand'
                : 'border-transparent text-text-muted hover:text-text'
            }`}
          >
            {t.label}
          </NavLink>
        ))}
      </div>
      <div role="tabpanel" aria-label={tabs[activeIndex]?.label}>
        {children}
      </div>
    </div>
  );
}
