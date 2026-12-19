import { useCallback, useState } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { initialTableState } from '@/components/table-state';
import type { TableState } from '@/components/table-state';
import { apiRequest } from './client';

export interface Page<T> {
  items: T[];
  next_cursor?: string | null;
}

const MAX_PAGE = 100;
const MAX_PAGES = 50;

/** Fetches every page of a small list (companies, groups, plants). The API pages by cursor, 100 at most. */
export function useAllPages<T>(
  key: readonly unknown[],
  path: string,
  query: Record<string, string> = {},
  enabled = true,
) {
  return useQuery({
    enabled,
    queryKey: [...key, query],
    queryFn: async () => {
      const all: T[] = [];
      let cursor: string | undefined;
      for (let i = 0; i < MAX_PAGES; i++) {
        const page = await apiRequest<Page<T>>(path, {
          query: { ...query, limit: MAX_PAGE, cursor },
        });
        all.push(...page.items);
        if (!page.next_cursor) break;
        cursor = page.next_cursor;
      }
      return all;
    },
  });
}

interface ServerListInput<T> {
  key: readonly unknown[];
  fetchPage: (cursor: string | null, state: TableState) => Promise<Page<T>>;
}

/**
 * One page at a time from a cursor API. Previous and Next only, as the design asks: the cursors of
 * pages already visited are remembered so Previous works. Changing search or a filter starts over.
 */
export function useServerList<T>({ key, fetchPage }: ServerListInput<T>) {
  const [state, setRawState] = useState<TableState>(initialTableState);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const cursor = cursors[state.page] ?? null;

  const query = useQuery({
    queryKey: [...key, state.search, state.filters, cursor],
    queryFn: () => fetchPage(cursor, state),
    placeholderData: keepPreviousData,
  });
  const next = query.data?.next_cursor ?? null;

  const setState = useCallback(
    (to: TableState) => {
      const restart =
        to.search !== state.search || JSON.stringify(to.filters) !== JSON.stringify(state.filters);
      if (restart) {
        setCursors([null]);
        setRawState({ ...to, page: 0 });
      } else {
        if (to.page > state.page && next) setCursors((c) => [...c.slice(0, to.page), next]);
        setRawState(to);
      }
    },
    [state, next],
  );

  return {
    state,
    setState,
    rows: query.data?.items ?? [],
    hasPrev: state.page > 0,
    hasNext: next !== null,
    loading: query.isFetching,
    error: query.error,
    refetch: () => void query.refetch(),
  };
}
