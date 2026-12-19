/**
 * Route table for every screen in spec section 12, by tier. Screens with `built: false` render an
 * honest "not built yet" state. Flip `built` and register the page in router.tsx when one lands.
 * Screen IDs (P1, C1, G1, A1 ...) are those of docs/design/screens.md.
 */
export type Area = 'public' | 'company' | 'group' | 'platform';
export type IconKey =
  'home' | 'shield' | 'alert' | 'clipboard' | 'file' | 'database' | 'users' | 'building' | 'user';

export interface RouteDef {
  id: string;
  path: string;
  title: string;
  area: Area;
  built: boolean;
  nav?: { label: string; icon: IconKey; section?: string };
  /** Any one of these shows the item. Company Admins see everything in their scope. */
  anyPermission?: string[];
  adminOnly?: boolean;
}

const r = (def: RouteDef): RouteDef => def;

export const publicRoutes: RouteDef[] = [
  r({ id: 'P1', path: '/sign-in', title: 'Sign in', area: 'public', built: true }),
  r({
    id: 'P2',
    path: '/mfa-setup',
    title: 'Set up two-step sign-in',
    area: 'public',
    built: true,
  }),
  r({
    id: 'P3a',
    path: '/forgot-password',
    title: 'Reset your password',
    area: 'public',
    built: true,
  }),
  r({
    id: 'P3b',
    path: '/reset-password',
    title: 'Set a new password',
    area: 'public',
    built: true,
  }),
  r({
    id: 'P4',
    path: '/accept-invite',
    title: 'Welcome to Insure-IT',
    area: 'public',
    built: true,
  }),
  r({ id: 'P5', path: '/secure-link', title: 'Secure link', area: 'public', built: false }),
  r({ id: 'P6', path: '/surveyor-upload', title: 'Surveyor upload', area: 'public', built: false }),
];

export const companyRoutes: RouteDef[] = [
  r({
    id: 'C1',
    path: '/',
    title: 'Dashboard',
    area: 'company',
    built: false,
    nav: { label: 'Dashboard', icon: 'home' },
  }),
  r({
    id: 'C2',
    path: '/policies',
    title: 'Policies',
    area: 'company',
    built: false,
    nav: { label: 'Policies', icon: 'shield' },
    anyPermission: ['policies.view'],
  }),
  r({
    id: 'C4a',
    path: '/policies/new',
    title: 'Add policy',
    area: 'company',
    built: false,
    anyPermission: ['policies.edit'],
  }),
  r({
    id: 'C3',
    path: '/policies/:policyId',
    title: 'Policy',
    area: 'company',
    built: false,
    anyPermission: ['policies.view'],
  }),
  r({
    id: 'C4b',
    path: '/policies/:policyId/edit',
    title: 'Edit policy',
    area: 'company',
    built: false,
    anyPermission: ['policies.edit'],
  }),
  r({
    id: 'C5',
    path: '/incidents',
    title: 'Incidents',
    area: 'company',
    built: false,
    nav: { label: 'Incidents', icon: 'alert' },
    anyPermission: ['incidents.report', 'incidents.review'],
  }),
  r({
    id: 'C6',
    path: '/incidents/report',
    title: 'Report incident',
    area: 'company',
    built: false,
    anyPermission: ['incidents.report'],
  }),
  r({
    id: 'C7',
    path: '/incidents/:incidentId/review',
    title: 'Review incident',
    area: 'company',
    built: false,
    anyPermission: ['incidents.review'],
  }),
  r({
    id: 'C8',
    path: '/claims',
    title: 'Claims',
    area: 'company',
    built: false,
    nav: { label: 'Claims', icon: 'clipboard' },
    anyPermission: [
      'claims.work',
      'claims.email',
      'claims.approve_submission',
      'claims.confirm_settlement',
      'incidents.review',
    ],
  }),
  r({ id: 'C9', path: '/claims/:claimId', title: 'Claim', area: 'company', built: false }),
  r({
    id: 'C10',
    path: '/claims/:claimId/status',
    title: 'Claim status',
    area: 'company',
    built: false,
  }),
  r({
    id: 'C11',
    path: '/templates',
    title: 'Templates',
    area: 'company',
    built: false,
    nav: { label: 'Templates', icon: 'file' },
    anyPermission: ['policies.view'],
  }),
  r({
    id: 'C12',
    path: '/data-sources',
    title: 'Data sources',
    area: 'company',
    built: false,
    nav: { label: 'Data sources', icon: 'database' },
    anyPermission: ['data.upload'],
  }),
  r({
    id: 'C12b',
    path: '/data-sources/:feed/upload',
    title: 'Upload file',
    area: 'company',
    built: false,
    anyPermission: ['data.upload'],
  }),
  r({
    id: 'C17',
    path: '/documents',
    title: 'Company documents',
    area: 'company',
    built: false,
    nav: { label: 'Company documents', icon: 'file' },
    anyPermission: ['documents.upload', 'policies.view'],
  }),
  r({
    id: 'C13a',
    path: '/access/users',
    title: 'Users',
    area: 'company',
    built: true,
    nav: { label: 'Users and access', icon: 'users' },
    adminOnly: true,
  }),
  r({
    id: 'C13b',
    path: '/access/roles',
    title: 'Roles',
    area: 'company',
    built: true,
    adminOnly: true,
  }),
  r({
    id: 'C13c',
    path: '/access/support',
    title: 'Support access',
    area: 'company',
    built: true,
    adminOnly: true,
  }),
  r({
    id: 'C13d',
    path: '/access/audit',
    title: 'Audit log',
    area: 'company',
    built: true,
    adminOnly: true,
  }),
  r({
    id: 'C13e',
    path: '/access/email',
    title: 'Email',
    area: 'company',
    built: true,
    adminOnly: true,
  }),
  r({
    id: 'C13f',
    path: '/access/privacy',
    title: 'Privacy and consent',
    area: 'company',
    built: true,
    adminOnly: true,
  }),
  r({
    id: 'C13g',
    path: '/access/plants',
    title: 'Plants',
    area: 'company',
    built: true,
    adminOnly: true,
  }),
  r({
    id: 'C14a',
    path: '/access/users/new',
    title: 'Add user',
    area: 'company',
    built: true,
    adminOnly: true,
  }),
  r({
    id: 'C14b',
    path: '/access/users/:userId/edit',
    title: 'Edit user',
    area: 'company',
    built: true,
    adminOnly: true,
  }),
];

/** Every signed-in tier. Not in the nav; reached from the user menu. */
export const accountRoutes: RouteDef[] = [
  r({ id: 'C15', path: '/profile', title: 'My profile', area: 'company', built: true }),
  r({ id: 'C16', path: '/privacy', title: 'My privacy', area: 'company', built: true }),
];

export const groupRoutes: RouteDef[] = [
  r({
    id: 'G1',
    path: '/group',
    title: 'Group overview',
    area: 'group',
    built: true,
    nav: { label: 'Overview', icon: 'home' },
  }),
  r({
    id: 'G2',
    path: '/group/companies',
    title: 'Companies',
    area: 'group',
    built: true,
    nav: { label: 'Companies', icon: 'building' },
  }),
  r({
    id: 'G3',
    path: '/group/admins',
    title: 'Group admins',
    area: 'group',
    built: true,
    nav: { label: 'Group admins', icon: 'users' },
  }),
];

export const groupExtraRoutes: RouteDef[] = [
  r({
    id: 'G1b',
    path: '/group/support',
    title: 'Support access',
    area: 'group',
    built: true,
    nav: { label: 'Support access', icon: 'shield' },
  }),
  r({ id: 'G2b', path: '/group/companies/new', title: 'Add company', area: 'group', built: true }),
  r({ id: 'G3a', path: '/group/admins/new', title: 'Add Group Admin', area: 'group', built: true }),
  r({
    id: 'G3b',
    path: '/group/admins/:userId/edit',
    title: 'Edit Group Admin',
    area: 'group',
    built: true,
  }),
];

export const platformExtraRoutes: RouteDef[] = [
  r({ id: 'A2b', path: '/platform/groups/new', title: 'Add group', area: 'platform', built: true }),
  r({
    id: 'A11a',
    path: '/platform/users/new',
    title: 'Add Platform user',
    area: 'platform',
    built: true,
  }),
  r({
    id: 'A11b',
    path: '/platform/users/:userId/edit',
    title: 'Edit Platform user',
    area: 'platform',
    built: true,
  }),
];

export const platformRoutes: RouteDef[] = [
  r({
    id: 'A1',
    path: '/platform',
    title: 'Platform overview',
    area: 'platform',
    built: true,
    nav: { label: 'Overview', icon: 'home' },
  }),
  r({
    id: 'A2',
    path: '/platform/groups',
    title: 'Groups and subscriptions',
    area: 'platform',
    built: true,
    nav: { label: 'Groups and subscriptions', icon: 'building' },
  }),
  r({
    id: 'A3',
    path: '/platform/template-approvals',
    title: 'Template approvals',
    area: 'platform',
    built: true,
    nav: { label: 'Template approvals', icon: 'clipboard' },
  }),
  r({
    id: 'A4',
    path: '/platform/support-grants',
    title: 'Support grants',
    area: 'platform',
    built: true,
    nav: { label: 'Support grants', icon: 'shield' },
  }),
  r({
    id: 'A5',
    path: '/platform/insurers',
    title: 'Insurers',
    area: 'platform',
    built: false,
    nav: { label: 'Insurers', icon: 'building', section: 'Setup' },
  }),
  r({
    id: 'A6',
    path: '/platform/policy-types',
    title: 'Policy types and timeline defaults',
    area: 'platform',
    built: false,
    nav: { label: 'Policy types', icon: 'shield', section: 'Setup' },
  }),
  r({
    id: 'A7',
    path: '/platform/checklist-items',
    title: 'Checklist items',
    area: 'platform',
    built: false,
    nav: { label: 'Checklist items', icon: 'clipboard', section: 'Setup' },
  }),
  r({
    id: 'A8',
    path: '/platform/letter-templates',
    title: 'Letter templates',
    area: 'platform',
    built: false,
    nav: { label: 'Letter templates', icon: 'file', section: 'Setup' },
  }),
  r({
    id: 'A9',
    path: '/platform/consent-notices',
    title: 'Consent notices',
    area: 'platform',
    built: true,
    nav: { label: 'Consent notices', icon: 'file', section: 'Setup' },
  }),
  r({
    id: 'A10',
    path: '/platform/retention-rules',
    title: 'Retention rules',
    area: 'platform',
    built: true,
    nav: { label: 'Retention rules', icon: 'database', section: 'Setup' },
  }),
  r({
    id: 'A11',
    path: '/platform/users',
    title: 'Platform users',
    area: 'platform',
    built: true,
    nav: { label: 'Platform users', icon: 'users' },
  }),
  r({
    id: 'A12',
    path: '/platform/audit-log',
    title: 'Audit log',
    area: 'platform',
    built: true,
    nav: { label: 'Audit log', icon: 'clipboard' },
  }),
];

export const signedInRoutes: RouteDef[] = [
  ...companyRoutes,
  ...accountRoutes,
  ...groupRoutes,
  ...groupExtraRoutes,
  ...platformRoutes,
  ...platformExtraRoutes,
];

export const HOME_BY_TIER = { company: '/', group: '/group', platform: '/platform' } as const;
