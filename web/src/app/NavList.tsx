import { NavLink } from 'react-router-dom';
import {
  AlertIcon,
  BuildingIcon,
  ClipboardIcon,
  DatabaseIcon,
  FileIcon,
  HomeIcon,
  ShieldIcon,
  UserIcon,
  UsersIcon,
} from '@/components/icons';
import type { IconKey } from './routes';
import type { NavSection } from './navModel';

const icons: Record<IconKey, typeof HomeIcon> = {
  home: HomeIcon,
  shield: ShieldIcon,
  alert: AlertIcon,
  clipboard: ClipboardIcon,
  file: FileIcon,
  database: DatabaseIcon,
  users: UsersIcon,
  building: BuildingIcon,
  user: UserIcon,
};

export function NavList({
  sections,
  collapsed = false,
  onNavigate,
}: {
  sections: NavSection[];
  collapsed?: boolean;
  onNavigate?: () => void;
}) {
  return (
    <nav aria-label="Main" className="flex flex-col gap-4 overflow-y-auto px-2 py-3">
      {sections.map((section, index) => (
        <div key={section.label ?? `s${String(index)}`} className="flex flex-col gap-1">
          {section.label && !collapsed && (
            <p className="px-3 pb-1 text-caption font-medium uppercase text-nav-text-muted">
              {section.label}
            </p>
          )}
          {section.items.map((item) => {
            const Icon = icons[item.icon];
            return (
              <NavLink
                key={item.path}
                to={item.path}
                end={item.path === '/' || item.path === '/group' || item.path === '/platform'}
                title={collapsed ? item.label : undefined}
                aria-label={collapsed ? item.label : undefined}
                onClick={onNavigate}
                data-testid={`nav-${item.path === '/' ? 'dashboard' : item.path.slice(1).replace(/\//g, '-')}`}
                className={({ isActive }) =>
                  `flex min-h-touch items-center gap-3 rounded-control border-l-[3px] px-3 text-small font-medium text-nav-text hover:bg-nav-active ${
                    isActive
                      ? 'border-nav-marker bg-nav-active shadow-soft-sm'
                      : 'border-transparent'
                  } ${collapsed ? 'justify-center' : ''}`
                }
              >
                <Icon className="shrink-0" />
                {!collapsed && <span>{item.label}</span>}
              </NavLink>
            );
          })}
        </div>
      ))}
    </nav>
  );
}
