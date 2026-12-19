import type { CurrentUser } from '@/lib/api/models';
import { companyRoutes, groupRoutes, platformRoutes } from './routes';
import type { IconKey, RouteDef } from './routes';

export interface NavItem {
  path: string;
  label: string;
  icon: IconKey;
}

export interface NavSection {
  label: string | null;
  items: NavItem[];
}

/** Hides what the person may not open. Only a convenience: the API decides. */
export function canSee(route: RouteDef, user: CurrentUser): boolean {
  if (route.adminOnly) return user.is_admin;
  if (!route.anyPermission || user.is_admin) return true;
  return route.anyPermission.some((p) => user.permissions.includes(p));
}

/** Company screens open for company users, for a Group Admin who has chosen a company, and for Platform inside a grant. */
export function companyScreensAvailable(user: CurrentUser, hasActiveCompany: boolean): boolean {
  if (user.tier === 'company') return true;
  if (user.tier === 'group') return hasActiveCompany;
  return user.support_session !== null;
}

function sections(routes: RouteDef[], user: CurrentUser): NavSection[] {
  const out: NavSection[] = [];
  for (const route of routes) {
    if (!route.nav || !canSee(route, user)) continue;
    const label = route.nav.section ?? null;
    const last = out[out.length - 1];
    const item = { path: route.path, label: route.nav.label, icon: route.nav.icon };
    if (last?.label === label) last.items.push(item);
    else out.push({ label, items: [item] });
  }
  return out;
}

export function buildNav(user: CurrentUser, activeCompany: { name: string } | null): NavSection[] {
  const company = companyScreensAvailable(user, activeCompany !== null)
    ? sections(companyRoutes, user)
    : [];
  if (user.tier === 'company') return company;
  if (user.tier === 'platform') {
    return [
      ...sections(platformRoutes, user),
      ...company.map((s) => ({ ...s, label: s.label ?? 'Support session' })),
    ];
  }
  const group = sections(groupRoutes, user);
  const name = activeCompany?.name;
  return [
    ...group,
    ...company.map((s, i) => (i === 0 && name ? { ...s, label: s.label ?? name } : s)),
  ];
}

/** "Group A › Company A", "Group A", or "Platform". */
export function scopeLabel(user: CurrentUser, activeCompany: { name: string } | null): string {
  if (user.tier === 'platform') return 'Platform';
  const group = user.group?.name;
  const company = activeCompany?.name;
  return (
    [group, company].filter(Boolean).join(' › ') || (user.tier === 'group' ? 'Group' : 'Company')
  );
}
