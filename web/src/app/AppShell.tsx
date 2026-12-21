import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, Outlet, useLocation } from 'react-router-dom';
import { Logo, LogoMark } from '@/components/brand';
import { CloseIcon, MenuIcon, SidebarIcon } from '@/components/icons';
import { useAuth } from '@/modules/auth/AuthProvider';
import { CompanySwitcher } from './CompanySwitcher';
import { buildNav, scopeLabel } from './navModel';
import { NavList } from './NavList';
import { NotificationBell } from './NotificationBell';
import { SupportBanner } from './SupportBanner';
import { ThemeToggle } from './ThemeToggle';
import { UserMenu, UserMenuItems } from './UserMenu';

const COLLAPSE_KEY = 'insureit.navCollapsed';

function initialCollapsed(): boolean {
  try {
    const saved = window.localStorage.getItem(COLLAPSE_KEY);
    if (saved !== null) return saved === '1';
  } catch {
    /* storage blocked */
  }
  return window.innerWidth < 1024;
}

function MobileMenu({
  open,
  onClose,
  children,
}: {
  open: boolean;
  onClose: () => void;
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return (
    // The dialog handles Escape itself. The click handler only adds backdrop dismissal.
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions, jsx-a11y/click-events-have-key-events
    <dialog
      ref={ref}
      aria-label="Menu"
      data-surface="nav"
      data-testid="mobile-menu"
      onClose={onClose}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      className="m-0 h-full max-h-none w-72 max-w-[85vw] bg-nav p-0 text-nav-text backdrop:bg-scrim"
    >
      {open && children}
    </dialog>
  );
}

export function AppShell() {
  const { user, activeCompany } = useAuth();
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(initialCollapsed);
  // The menu is open for one path only, so navigating closes it without an effect.
  const [openAt, setOpenAt] = useState<string | null>(null);
  const menuOpen = openAt === location.pathname;
  const setMenuOpen = (open: boolean) => {
    setOpenAt(open ? location.pathname : null);
  };

  const sections = useMemo(
    () => (user ? buildNav(user, activeCompany) : []),
    [user, activeCompany],
  );
  if (!user) return null;
  const scope = scopeLabel(user, activeCompany);

  const toggleCollapsed = () => {
    setCollapsed((c) => {
      try {
        window.localStorage.setItem(COLLAPSE_KEY, c ? '0' : '1');
      } catch {
        /* storage blocked */
      }
      return !c;
    });
  };

  return (
    <div className="flex min-h-screen flex-col bg-ground text-text">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:rounded-control focus:bg-surface focus:px-4 focus:py-2"
      >
        Skip to main content
      </a>
      <SupportBanner />
      <div className="flex flex-1">
        <aside
          data-surface="nav"
          data-testid="side-nav"
          className={`sticky top-0 hidden h-screen shrink-0 flex-col bg-nav text-nav-text md:flex ${collapsed ? 'w-16' : 'w-60'}`}
        >
          <div className={`flex h-16 items-center ${collapsed ? 'justify-center' : 'px-4'}`}>
            {collapsed ? <LogoMark className="h-8 w-8" /> : <Logo className="text-heading" />}
          </div>
          <div className="flex-1 overflow-y-auto">
            <NavList sections={sections} collapsed={collapsed} />
          </div>
          <button
            type="button"
            onClick={toggleCollapsed}
            aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'}
            aria-pressed={collapsed}
            data-testid="nav-collapse"
            className="m-2 flex min-h-touch items-center justify-center gap-2 rounded-control text-small text-nav-text-muted hover:bg-nav-active"
          >
            <SidebarIcon />
            {!collapsed && <span>Collapse</span>}
          </button>
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-20 flex h-16 items-center gap-2 border-b border-border/60 bg-ground px-4 md:px-8">
            <button
              type="button"
              aria-label="Open menu"
              data-testid="open-menu"
              onClick={() => {
                setMenuOpen(true);
              }}
              className="-ml-2 flex h-touch w-touch items-center justify-center rounded-control text-text hover:bg-brand-subtle md:hidden"
            >
              <MenuIcon />
            </button>
            <Link to="/" className="flex items-center md:hidden" aria-label="Insure-IT home">
              <LogoMark className="h-8 w-8" />
            </Link>
            <p
              className="hidden min-w-0 truncate text-small font-medium md:block"
              data-testid="scope-label"
            >
              {scope}
            </p>
            <div className="hidden md:block">
              <CompanySwitcher />
            </div>
            <div className="ml-auto flex items-center gap-1">
              <NotificationBell />
              <span className="hidden md:inline-flex">
                <ThemeToggle />
              </span>
              <span className="hidden md:inline-flex">
                <UserMenu />
              </span>
            </div>
          </header>

          <main
            id="main"
            tabIndex={-1}
            className="mx-auto w-full max-w-300 flex-1 p-4 outline-none md:p-8"
          >
            <Outlet />
          </main>
        </div>
      </div>

      <MobileMenu
        open={menuOpen}
        onClose={() => {
          setMenuOpen(false);
        }}
      >
        <div className="flex h-full flex-col overflow-y-auto">
          <div className="flex h-16 items-center justify-between px-4">
            <Logo className="text-heading" />
            <button
              type="button"
              aria-label="Close menu"
              data-testid="close-menu"
              onClick={() => {
                setMenuOpen(false);
              }}
              className="flex h-touch w-touch items-center justify-center rounded-control hover:bg-nav-active"
            >
              <CloseIcon />
            </button>
          </div>
          <p className="px-4 pb-2 text-small text-nav-text-muted" data-testid="scope-label-mobile">
            {scope}
          </p>
          {user.tier === 'group' && (
            <div className="px-4 pb-2">
              <CompanySwitcher />
            </div>
          )}
          <NavList
            sections={sections}
            onNavigate={() => {
              setMenuOpen(false);
            }}
          />
          <div className="mt-auto flex flex-col gap-1 border-t border-nav-active p-2">
            <div className="flex items-center justify-between px-2 text-small">
              <span>{user.name}</span>
              <ThemeToggle className="text-nav-text hover:bg-nav-active" />
            </div>
            <div className="[&_a]:text-nav-text [&_a:hover]:bg-nav-active [&_button]:text-nav-text [&_button:hover]:bg-nav-active">
              <UserMenuItems
                onDone={() => {
                  setMenuOpen(false);
                }}
              />
            </div>
          </div>
        </div>
      </MobileMenu>
    </div>
  );
}
