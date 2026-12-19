import type { ReactNode } from 'react';
import { ThemeToggle } from '@/app/ThemeToggle';
import { Logo, ProfessorSure } from '@/components/brand';

/** 1440: Professor Sure on the nav colour at the left, the form at the right. 390: logo, then form. */
export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-screen bg-surface text-text">
      <aside
        data-surface="nav"
        className="hidden w-1/2 items-center justify-center bg-nav md:flex"
        aria-hidden="true"
      >
        <ProfessorSure className="h-60" />
      </aside>
      <main
        id="main"
        className="relative flex flex-1 flex-col items-center px-4 py-6 md:justify-center md:py-12"
      >
        <div className="absolute right-2 top-2">
          <ThemeToggle />
        </div>
        <div className="flex w-full max-w-100 flex-col gap-6">
          <Logo className="mt-10 text-heading md:mt-0" />
          {children}
        </div>
      </main>
    </div>
  );
}
