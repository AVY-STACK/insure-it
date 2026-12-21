import { lazy, Suspense } from 'react';
import type { ComponentType, LazyExoticComponent, ReactNode } from 'react';
import { NotBuiltState, LoadingState } from '@/components/states';
import { PageHeader } from '@/components/PageHeader';
import { COMPANY_USERS, GROUP_ADMINS, PLATFORM_USERS } from '@/modules/access/usersBases';
import type { UsersBase } from '@/modules/access/usersBases';
import { AcceptInvitePage } from '@/modules/auth/AcceptInvitePage';
import { ForgotPasswordPage } from '@/modules/auth/ForgotPasswordPage';
import { MfaSetupPage } from '@/modules/auth/MfaSetupPage';
import { ResetPasswordPage } from '@/modules/auth/ResetPasswordPage';
import { SignInPage } from '@/modules/auth/SignInPage';

/** Signed-in screens load on demand, so the sign-in page stays small. */
function lazyNamed<P extends object>(
  load: () => Promise<Record<string, unknown>>,
  name: string,
): LazyExoticComponent<ComponentType<P>> {
  return lazy(async () => ({ default: (await load())[name] as ComponentType<P> }));
}

const AccessTabs = lazyNamed<{ children: ReactNode }>(
  () => import('@/modules/access/AccessTabs'),
  'AccessTabs',
);
const AuditPanel = lazyNamed<object>(() => import('@/modules/access/AuditPanel'), 'AuditPanel');
const DomainsCard = lazyNamed<object>(() => import('@/modules/access/DomainsCard'), 'DomainsCard');
const PlantsPanel = lazyNamed<object>(() => import('@/modules/access/PlantsPanel'), 'PlantsPanel');
const PrivacyAdminPanel = lazyNamed<object>(
  () => import('@/modules/access/PrivacyAdminPanel'),
  'PrivacyAdminPanel',
);
const RolesPanel = lazyNamed<object>(() => import('@/modules/access/RolesPage'), 'RolesPanel');
const SupportAccessPanel = lazyNamed<object>(
  () => import('@/modules/access/SupportAccessPanel'),
  'SupportAccessPanel',
);
const UsersTable = lazyNamed<{ base: UsersBase }>(
  () => import('@/modules/access/UsersPage'),
  'UsersTable',
);
const UserFormPage = lazyNamed<{ base: UsersBase }>(
  () => import('@/modules/access/UserFormPage'),
  'UserFormPage',
);
const PrivacyPage = lazyNamed<object>(() => import('@/modules/account/PrivacyPage'), 'PrivacyPage');
const ProfilePage = lazyNamed<object>(() => import('@/modules/account/ProfilePage'), 'ProfilePage');
const CompaniesPage = lazyNamed<object>(
  () => import('@/modules/group/CompaniesPage'),
  'CompaniesPage',
);
const NewOrgPage = lazyNamed<{ kind: 'company' | 'group' }>(
  () => import('@/modules/org/NewOrgPage'),
  'NewOrgPage',
);
const ConsentNoticesPage = lazyNamed<object>(
  () => import('@/modules/platform/ConsentNoticesPage'),
  'ConsentNoticesPage',
);
const GrantsPage = lazyNamed<object>(() => import('@/modules/platform/GrantsPage'), 'GrantsPage');
const GroupsPage = lazyNamed<object>(() => import('@/modules/platform/GroupsPage'), 'GroupsPage');
const OverviewPage = lazyNamed<object>(
  () => import('@/modules/platform/OverviewPage'),
  'OverviewPage',
);
const RetentionPage = lazyNamed<object>(
  () => import('@/modules/platform/RetentionPage'),
  'RetentionPage',
);

const PoliciesPage = lazyNamed<object>(
  () => import('@/modules/policies/PoliciesPage'),
  'PoliciesPage',
);
const PolicyDetailPage = lazyNamed<object>(
  () => import('@/modules/policies/PolicyDetailPage'),
  'PolicyDetailPage',
);
const PolicyFormPage = lazyNamed<object>(
  () => import('@/modules/policies/PolicyFormPage'),
  'PolicyFormPage',
);

function Later({ children }: { children: ReactNode }) {
  return <Suspense fallback={<LoadingState label="Loading" />}>{children}</Suspense>;
}

function UsersList({ base, title }: { base: typeof COMPANY_USERS; title: string }) {
  return (
    <>
      <PageHeader title={title} />
      <UsersTable base={base} />
    </>
  );
}

function GroupSupport() {
  return (
    <>
      <PageHeader
        title="Support access"
        intro="Who from AVY can see your companies' data, and until when."
      />
      <SupportAccessPanel />
    </>
  );
}

function PlatformAudit() {
  return (
    <>
      <PageHeader title="Audit log" />
      <AuditPanel />
    </>
  );
}

/**
 * Screens that exist, by route id (see routes.ts). A route whose id is not here shows the "not
 * built yet" state however its `built` flag is set.
 */
export const builtPages: Record<string, () => ReactNode> = {
  P1: () => <SignInPage />,
  P2: () => <MfaSetupPage />,
  P3a: () => <ForgotPasswordPage />,
  P3b: () => <ResetPasswordPage />,
  P4: () => <AcceptInvitePage />,

  C2: () => (
    <Later>
      <PoliciesPage />
    </Later>
  ),
  C3: () => (
    <Later>
      <PolicyDetailPage />
    </Later>
  ),
  C4a: () => (
    <Later>
      <PolicyFormPage />
    </Later>
  ),
  C4b: () => (
    <Later>
      <PolicyFormPage />
    </Later>
  ),

  C13a: () => (
    <Later>
      <AccessTabs>
        <div className="flex flex-col gap-6">
          <DomainsCard />
          <UsersTable base={COMPANY_USERS} />
        </div>
      </AccessTabs>
    </Later>
  ),
  C13b: () => (
    <Later>
      <AccessTabs>
        <RolesPanel />
      </AccessTabs>
    </Later>
  ),
  C13c: () => (
    <Later>
      <AccessTabs>
        <SupportAccessPanel />
      </AccessTabs>
    </Later>
  ),
  C13d: () => (
    <Later>
      <AccessTabs>
        <AuditPanel />
      </AccessTabs>
    </Later>
  ),
  C13e: () => (
    <Later>
      <AccessTabs>
        <NotBuiltState title="Email settings" />
      </AccessTabs>
    </Later>
  ),
  C13f: () => (
    <Later>
      <AccessTabs>
        <PrivacyAdminPanel />
      </AccessTabs>
    </Later>
  ),
  C13g: () => (
    <Later>
      <AccessTabs>
        <PlantsPanel />
      </AccessTabs>
    </Later>
  ),
  C14a: () => (
    <Later>
      <UserFormPage base={COMPANY_USERS} />
    </Later>
  ),
  C14b: () => (
    <Later>
      <UserFormPage base={COMPANY_USERS} />
    </Later>
  ),
  C15: () => (
    <Later>
      <ProfilePage />
    </Later>
  ),
  C16: () => (
    <Later>
      <PrivacyPage />
    </Later>
  ),

  G1b: () => (
    <Later>
      <GroupSupport />
    </Later>
  ),
  G2: () => (
    <Later>
      <CompaniesPage />
    </Later>
  ),
  G2b: () => (
    <Later>
      <NewOrgPage kind="company" />
    </Later>
  ),
  G3: () => (
    <Later>
      <UsersList base={GROUP_ADMINS} title="Group admins" />
    </Later>
  ),
  G3a: () => (
    <Later>
      <UserFormPage base={GROUP_ADMINS} />
    </Later>
  ),
  G3b: () => (
    <Later>
      <UserFormPage base={GROUP_ADMINS} />
    </Later>
  ),

  A1: () => (
    <Later>
      <OverviewPage />
    </Later>
  ),
  A2: () => (
    <Later>
      <GroupsPage />
    </Later>
  ),
  A2b: () => (
    <Later>
      <NewOrgPage kind="group" />
    </Later>
  ),
  A4: () => (
    <Later>
      <GrantsPage />
    </Later>
  ),
  A9: () => (
    <Later>
      <ConsentNoticesPage />
    </Later>
  ),
  A10: () => (
    <Later>
      <RetentionPage />
    </Later>
  ),
  A11: () => (
    <Later>
      <UsersList base={PLATFORM_USERS} title="Platform users" />
    </Later>
  ),
  A11a: () => (
    <Later>
      <UserFormPage base={PLATFORM_USERS} />
    </Later>
  ),
  A11b: () => (
    <Later>
      <UserFormPage base={PLATFORM_USERS} />
    </Later>
  ),
  A12: () => (
    <Later>
      <PlatformAudit />
    </Later>
  ),
};
