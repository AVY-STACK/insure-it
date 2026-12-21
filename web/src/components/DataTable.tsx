import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Button } from './Button';
import { EmptyState, ErrorState, LoadingState } from './states';
import { ChevronLeftIcon, ChevronRightIcon, SortIcon } from './icons';
import type { Column, TableFilter, TableState } from './table-state';
import type { ApiError } from '@/lib/api/problem';
import { controlClass } from './Field';

interface DataTableProps<T> {
  /** Plural noun used in copy: "policies". */
  noun: string;
  /** Used when the total is exactly 1: "policy". */
  nounSingular?: string;
  columns: Column<T>[];
  /** The rows of the current page only. */
  rows: T[];
  rowKey: (row: T) => string;
  state: TableState;
  onStateChange: (next: TableState) => void;
  filters?: TableFilter<T>[];
  /** Total across all pages when the API gives one. */
  total?: number;
  hasPrev: boolean;
  hasNext: boolean;
  loading?: boolean;
  error?: ApiError | Error | null;
  onRetry?: () => void;
  /** Omit when the list has nothing to search. */
  searchPlaceholder?: string;
  empty: { title: string; description?: string; action?: ReactNode };
  /** Export to Excel and other list-level actions. */
  actions?: ReactNode;
  testId?: string;
}

const SEARCH_DELAY_MS = 300;

function CardActions({ children }: { children: ReactNode }) {
  return children ? <div className="mt-2">{children}</div> : null;
}

export function DataTable<T>({
  noun,
  nounSingular = noun,
  columns,
  rows,
  rowKey,
  state,
  onStateChange,
  filters = [],
  total,
  hasPrev,
  hasNext,
  loading = false,
  error,
  onRetry,
  searchPlaceholder,
  empty,
  actions,
  testId = 'data-table',
}: DataTableProps<T>) {
  const [searchText, setSearchText] = useState(state.search);
  const resultRef = useRef<HTMLParagraphElement>(null);
  const focusResult = useRef(false);
  const stateRef = useRef(state);
  useEffect(() => {
    stateRef.current = state;
  });

  useEffect(() => {
    if (searchText === stateRef.current.search) return;
    const timer = window.setTimeout(() => {
      onStateChange({ ...stateRef.current, search: searchText, page: 0 });
    }, SEARCH_DELAY_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [searchText, onStateChange]);

  useEffect(() => {
    if (focusResult.current) {
      resultRef.current?.focus();
      focusResult.current = false;
    }
  }, [state.page]);

  const filtered = state.search !== '' || Object.values(state.filters).some(Boolean);
  const [first, ...others] = columns;
  const rest = others.filter((c) => c.id !== 'actions');
  const rowActions = others.find((c) => c.id === 'actions');

  const toggleSort = (id: string) => {
    const current = state.sort;
    const dir = current?.id === id && current.dir === 'asc' ? 'desc' : 'asc';
    onStateChange({ ...state, sort: { id, dir }, page: 0 });
  };
  const goToPage = (page: number) => {
    focusResult.current = true;
    onStateChange({ ...state, page });
  };
  const clear = () => {
    setSearchText('');
    onStateChange({ ...state, search: '', filters: {}, page: 0 });
  };

  const resultLine =
    total === undefined
      ? `Showing ${String(rows.length)}`
      : `${String(total)} ${total === 1 ? nounSingular : noun}`;

  return (
    <div className="flex flex-col gap-4" data-testid={testId}>
      <div className="flex flex-wrap items-end gap-3">
        {searchPlaceholder !== undefined && (
          <div className="min-w-0 flex-1 basis-64">
            <label htmlFor={`${testId}-search`} className="sr-only">
              Search {noun}
            </label>
            <input
              id={`${testId}-search`}
              type="search"
              value={searchText}
              placeholder={searchPlaceholder}
              onChange={(event) => {
                setSearchText(event.target.value);
              }}
              className={controlClass}
              data-testid={`${testId}-search`}
              autoComplete="off"
            />
          </div>
        )}
        {filters.map((f) => (
          <div key={f.id} className="min-w-40">
            <label htmlFor={`${testId}-filter-${f.id}`} className="sr-only">
              {f.label}
            </label>
            <select
              id={`${testId}-filter-${f.id}`}
              value={state.filters[f.id] ?? ''}
              onChange={(event) => {
                onStateChange({
                  ...state,
                  filters: { ...state.filters, [f.id]: event.target.value },
                  page: 0,
                });
              }}
              className={controlClass}
              data-testid={`${testId}-filter-${f.id}`}
            >
              <option value="">{f.label}: all</option>
              {f.options.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </div>
        ))}
        {actions}
      </div>

      <p
        ref={resultRef}
        tabIndex={-1}
        role="status"
        className="text-small text-text-muted"
        data-testid={`${testId}-result`}
      >
        {loading ? `Loading ${noun}` : resultLine}
      </p>

      {error ? (
        <ErrorState
          message={`Could not load ${noun}. Check your connection and try again.`}
          error={error}
          onRetry={onRetry}
        />
      ) : loading && rows.length === 0 ? (
        <LoadingState label={`Loading ${noun}`} />
      ) : rows.length === 0 ? (
        filtered ? (
          <div className="p-8 text-center" data-testid={`${testId}-no-match`}>
            <p className="text-body text-text">No results match these filters.</p>
            <Button variant="quiet" onClick={clear} data-testid={`${testId}-clear`}>
              Clear filters
            </Button>
          </div>
        ) : (
          <EmptyState {...empty} />
        )
      ) : (
        <>
          <div
            className="hidden overflow-x-auto rounded-card border border-[rgb(255_255_255/0.6)] bg-surface shadow-pressed md:block dark:border-border"
            aria-busy={loading}
          >
            <table className="w-full border-collapse text-left text-small text-text">
              <caption className="sr-only">{noun}</caption>
              <thead className="bg-ground">
                <tr>
                  {columns.map((c) => {
                    const sorted = state.sort?.id === c.id ? state.sort.dir : null;
                    return (
                      <th
                        key={c.id}
                        scope="col"
                        aria-sort={
                          sorted === 'asc'
                            ? 'ascending'
                            : sorted === 'desc'
                              ? 'descending'
                              : undefined
                        }
                        className={`border-b border-border px-4 py-2 font-medium ${c.align === 'right' ? 'text-right' : ''}`}
                      >
                        {c.sortValue ? (
                          <button
                            type="button"
                            onClick={() => {
                              toggleSort(c.id);
                            }}
                            data-testid={`${testId}-sort-${c.id}`}
                            className="inline-flex min-h-touch items-center gap-1 font-medium"
                          >
                            {c.header}
                            <SortIcon />
                          </button>
                        ) : (
                          c.header
                        )}
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={rowKey(row)} className="border-b border-border last:border-b-0">
                    {columns.map((c) => (
                      <td
                        key={c.id}
                        className={`px-4 py-3 align-middle ${c.align === 'right' ? 'text-right tabular-nums' : ''}`}
                      >
                        {c.cell(row)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <ul className="flex flex-col gap-3 md:hidden" data-testid={`${testId}-cards`}>
            {rows.map((row) => (
              <li
                key={rowKey(row)}
                className="rounded-card border border-border bg-surface p-4 text-small text-text"
              >
                {first && <div className="mb-2 text-body font-medium">{first.cell(row)}</div>}
                <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
                  {rest.slice(0, 4).map((c) => (
                    <div key={c.id} className="contents">
                      <dt className="text-text-muted">{c.header}</dt>
                      <dd>{c.cell(row)}</dd>
                    </div>
                  ))}
                </dl>
                {rowActions && <CardActions>{rowActions.cell(row)}</CardActions>}
              </li>
            ))}
          </ul>

          <nav aria-label={`${noun} pages`} className="flex items-center justify-end gap-2">
            <Button
              variant="secondary"
              disabled={!hasPrev}
              onClick={() => {
                goToPage(state.page - 1);
              }}
              data-testid={`${testId}-prev`}
            >
              <ChevronLeftIcon />
              Previous
            </Button>
            <Button
              variant="secondary"
              disabled={!hasNext}
              onClick={() => {
                goToPage(state.page + 1);
              }}
              data-testid={`${testId}-next`}
            >
              Next
              <ChevronRightIcon />
            </Button>
          </nav>
        </>
      )}
    </div>
  );
}
