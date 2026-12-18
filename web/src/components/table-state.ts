import { useMemo, useState } from 'react';
import type { ReactNode } from 'react';

export type SortDir = 'asc' | 'desc';

export interface TableState {
  search: string;
  filters: Record<string, string>;
  sort: { id: string; dir: SortDir } | null;
  page: number;
}

export interface Column<T> {
  id: string;
  header: string;
  cell: (row: T) => ReactNode;
  align?: 'right';
  /** Present means the column is sortable. The client table sorts by it. */
  sortValue?: (row: T) => string | number | null;
  /** Text the search box matches against. */
  searchText?: (row: T) => string;
}

export interface TableFilter<T> {
  id: string;
  label: string;
  options: { value: string; label: string }[];
  match: (row: T, value: string) => boolean;
}

export const initialTableState: TableState = { search: '', filters: {}, sort: null, page: 0 };

function compare(a: string | number | null, b: string | number | null): number {
  if (a === b) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  return String(a).localeCompare(String(b), 'en-IN', { numeric: true });
}

interface ClientTableInput<T> {
  rows: T[];
  columns: Column<T>[];
  filters?: TableFilter<T>[];
  pageSize?: number;
  initialSort?: TableState['sort'];
}

/** Search, filter, sort and page a small in-memory list. Server-driven lists keep TableState and call the API instead. */
export function useClientTable<T>({
  rows,
  columns,
  filters = [],
  pageSize = 25,
  initialSort = null,
}: ClientTableInput<T>) {
  const [state, setState] = useState<TableState>({ ...initialTableState, sort: initialSort });

  const processed = useMemo(() => {
    const needle = state.search.trim().toLowerCase();
    let out = rows.filter((row) => {
      if (needle && !columns.some((c) => c.searchText?.(row).toLowerCase().includes(needle))) {
        return false;
      }
      return filters.every((f) => {
        const value = state.filters[f.id];
        return !value || f.match(row, value);
      });
    });
    const sort = state.sort;
    const column = sort ? columns.find((c) => c.id === sort.id) : undefined;
    if (sort && column?.sortValue) {
      const get = column.sortValue;
      const sign = sort.dir === 'asc' ? 1 : -1;
      out = [...out].sort((a, b) => sign * compare(get(a), get(b)));
    }
    return out;
  }, [rows, columns, filters, state.search, state.filters, state.sort]);

  const start = state.page * pageSize;
  return {
    state,
    setState,
    pageRows: processed.slice(start, start + pageSize),
    total: processed.length,
    hasPrev: state.page > 0,
    hasNext: start + pageSize < processed.length,
    pageSize,
  };
}
