import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Banner } from '@/components/Banner';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { TextField } from '@/components/Field';
import { CloseIcon } from '@/components/icons';
import { LoadingState } from '@/components/states';
import { useToast } from '@/components/Toast';
import { apiRequest } from '@/lib/api/client';
import { describeError } from '@/lib/api/messages';
import type { DomainOut } from '@/lib/api/models';

/** Email domains people may use. An empty list blocks adding users (spec 4.1). */
export function DomainsCard() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [domain, setDomain] = useState('');
  const [error, setError] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ['allowed-domains'],
    queryFn: () => apiRequest<{ items: DomainOut[] }>('/allowed-domains'),
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['allowed-domains'] });
  const add = useMutation({
    mutationFn: (value: string) =>
      apiRequest('/allowed-domains', { method: 'POST', body: { domain: value } }),
    onSuccess: async () => {
      setDomain('');
      setError(null);
      toast.success('Domain added');
      await refresh();
    },
    onError: (e) => {
      setError(describeError(e, 'Could not add the domain. Try again.'));
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) => apiRequest(`/allowed-domains/${id}`, { method: 'DELETE' }),
    onSuccess: async () => {
      toast.success('Domain removed');
      await refresh();
    },
    onError: (e) => {
      toast.error(describeError(e, 'Could not remove the domain. Try again.'));
    },
  });

  return (
    <Card title="Allowed email domains" data-testid="domains-card">
      {query.isPending ? (
        <LoadingState />
      ) : query.isError ? (
        <Banner tone="danger" role="alert">
          Could not load the allowed domains.
        </Banner>
      ) : (
        <div className="flex flex-col gap-4">
          {query.data.items.length === 0 ? (
            <Banner tone="warning" data-testid="no-domains">
              Add an allowed email domain before you add users.
            </Banner>
          ) : (
            <ul className="flex flex-wrap gap-2" aria-label="Allowed domains">
              {query.data.items.map((d) => (
                <li
                  key={d.id}
                  className="inline-flex items-center gap-1 rounded-pill border border-border bg-ground pl-3 text-small"
                >
                  {d.domain}
                  <button
                    type="button"
                    aria-label={`Remove ${d.domain}`}
                    onClick={() => {
                      remove.mutate(d.id);
                    }}
                    className="flex h-touch w-touch items-center justify-center rounded-pill text-text-muted hover:text-text"
                  >
                    <CloseIcon width="16" height="16" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          <form
            noValidate
            className="flex flex-wrap items-end gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              const value = domain.trim().toLowerCase();
              if (!value) {
                setError('Enter a domain, such as example.com.');
                return;
              }
              add.mutate(value);
            }}
          >
            <div className="min-w-56 flex-1">
              <TextField
                label="Add domain"
                value={domain}
                onChange={(e) => {
                  setDomain(e.target.value);
                }}
                error={error ?? undefined}
                autoComplete="off"
                spellCheck={false}
                data-testid="domain-input"
              />
            </div>
            <Button type="submit" variant="secondary" busy={add.isPending} data-testid="domain-add">
              {add.isPending ? 'Adding' : 'Add domain'}
            </Button>
          </form>
        </div>
      )}
    </Card>
  );
}
