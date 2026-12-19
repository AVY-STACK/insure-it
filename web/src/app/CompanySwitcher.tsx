import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { ChevronDownIcon } from '@/components/icons';
import { apiRequest } from '@/lib/api/client';
import { endpoints } from '@/lib/api/endpoints';
import type { CompanyOption } from '@/lib/api/models';
import { useAuth } from '@/modules/auth/AuthProvider';

/** Group Admins only. "All companies" returns to the group tier. */
export function CompanySwitcher() {
  const { user, activeCompany, setActiveCompany } = useAuth();
  const navigate = useNavigate();
  const query = useQuery({
    queryKey: ['group-companies'],
    queryFn: () => apiRequest<{ items: CompanyOption[] }>(endpoints.groupCompanies),
    enabled: user?.tier === 'group',
  });
  if (user?.tier !== 'group') return null;
  const companies = query.data?.items ?? [];
  return (
    <div className="relative">
      <label htmlFor="company-switcher" className="sr-only">
        Company
      </label>
      <select
        id="company-switcher"
        data-testid="company-switcher"
        value={activeCompany?.id ?? ''}
        disabled={query.isPending}
        onChange={(event) => {
          const chosen = companies.find((c) => c.id === event.target.value);
          setActiveCompany(chosen ? { id: chosen.id, name: chosen.name } : null);
          void navigate(chosen ? '/' : '/group');
        }}
        className="min-h-touch max-w-56 appearance-none rounded-control border border-control-border bg-surface pl-3 pr-9 text-small text-text"
      >
        <option value="">{query.isError ? 'Could not load companies' : 'All companies'}</option>
        {companies.map((c) => (
          <option key={c.id} value={c.id}>
            {c.name}
          </option>
        ))}
      </select>
      <ChevronDownIcon className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-text-muted" />
    </div>
  );
}
