import type { ReactNode } from 'react';
import { PageHeader } from '@/components/PageHeader';
import { TabNav } from '@/components/TabNav';

const TABS = [
  { to: '/access/users', label: 'Users' },
  { to: '/access/roles', label: 'Roles' },
  { to: '/access/plants', label: 'Plants' },
  { to: '/access/support', label: 'Support access' },
  { to: '/access/audit', label: 'Audit log' },
  { to: '/access/email', label: 'Email' },
  { to: '/access/privacy', label: 'Privacy and consent' },
];

/** Users and access: one page title, seven tabs, each with its own URL. */
export function AccessTabs({ children }: { children: ReactNode }) {
  return (
    <>
      <PageHeader title="Users and access" />
      <TabNav label="Users and access" tabs={TABS}>
        {children}
      </TabNav>
    </>
  );
}
