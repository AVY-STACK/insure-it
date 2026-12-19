import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/lib/api/problem';
import { Button } from './Button';
import { DataTable } from './DataTable';
import { Dialog } from './Dialog';
import { PasswordField, SelectField, TextField } from './Field';
import { StatusChip } from './StatusChip';
import { ToastProvider, useToast } from './Toast';
import { EmptyState, ErrorState, LoadingState, NotBuiltState } from './states';
import { useClientTable } from './table-state';
import type { Column, TableFilter } from './table-state';

describe('Button', () => {
  it('ignores clicks while busy and says so to assistive tech', async () => {
    const onClick = vi.fn();
    render(
      <Button busy onClick={onClick}>
        Saving
      </Button>,
    );
    const button = screen.getByRole('button', { name: 'Saving' });
    expect(button).toHaveAttribute('aria-disabled', 'true');
    await userEvent.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });
  it('runs onClick when idle', async () => {
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Save policy</Button>);
    await userEvent.click(screen.getByRole('button', { name: 'Save policy' }));
    expect(onClick).toHaveBeenCalledOnce();
  });
});

describe('fields', () => {
  it('links label, hint and error to the control', () => {
    render(<TextField label="Email" hint="Work address" error="Enter a valid email address." />);
    const input = screen.getByLabelText('Email');
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(input).toHaveAccessibleDescription('Work address Enter a valid email address.');
  });
  it('marks optional fields in words', () => {
    render(<TextField label="Broker" optional />);
    expect(screen.getByText('(optional)')).toBeInTheDocument();
  });
  it('shows and hides a password with an accessible toggle that keeps the value', async () => {
    render(<PasswordField label="Password" defaultValue="s3cret" />);
    const input = screen.getByLabelText('Password');
    const toggle = screen.getByRole('button', { name: 'Show password' });
    expect(input).toHaveAttribute('type', 'password');
    expect(toggle).toHaveAttribute('aria-pressed', 'false');
    await userEvent.click(toggle);
    const hide = screen.getByRole('button', { name: 'Hide password' });
    expect(hide).toHaveAttribute('aria-pressed', 'true');
    expect(input).toHaveAttribute('type', 'text');
    expect(input).toHaveValue('s3cret');
  });
  it('renders select options', () => {
    render(
      <SelectField
        label="Sign in as"
        options={[
          { value: 'company', label: 'Company' },
          { value: 'group', label: 'Group' },
        ]}
      />,
    );
    expect(within(screen.getByLabelText('Sign in as')).getAllByRole('option')).toHaveLength(2);
  });
});

describe('Dialog', () => {
  function Harness({ onClose }: { onClose: () => void }) {
    const [open, setOpen] = useState(true);
    return (
      <Dialog
        open={open}
        title="Pause Company A?"
        onClose={() => {
          setOpen(false);
          onClose();
        }}
        actions={
          <Button
            onClick={() => {
              setOpen(false);
            }}
          >
            Cancel
          </Button>
        }
      >
        Nothing is deleted.
      </Dialog>
    );
  }
  it('is named by its title and closes from its own button', async () => {
    const onClose = vi.fn();
    render(<Harness onClose={onClose} />);
    expect(screen.getByRole('dialog', { name: 'Pause Company A?' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).toBeNull();
    });
    // Closing it from code is not the person closing it, so onClose is not called for that.
    expect(onClose).not.toHaveBeenCalled();
  });
  it('tells the parent when the person closes it, as Escape does', () => {
    const onClose = vi.fn();
    render(
      <Dialog open title="Add user" onClose={onClose}>
        form
      </Dialog>,
    );
    screen.getByRole('dialog').dispatchEvent(new Event('close'));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
  it('does not close on a backdrop click when it holds typed input', async () => {
    const onClose = vi.fn();
    render(
      <Dialog open title="Add user" onClose={onClose} closeOnBackdrop={false}>
        form
      </Dialog>,
    );
    await userEvent.click(screen.getByRole('dialog', { hidden: true }));
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe('Toast', () => {
  function Trigger() {
    const toast = useToast();
    return (
      <>
        <button
          type="button"
          onClick={() => {
            toast.success('Policy saved');
          }}
        >
          ok
        </button>
        <button
          type="button"
          onClick={() => {
            toast.error('Could not save. Your changes are still here. Try again.');
          }}
        >
          fail
        </button>
      </>
    );
  }
  it('announces in a status region, auto-dismisses success but keeps errors', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );
    await userEvent.click(screen.getByText('ok'));
    await userEvent.click(screen.getByText('fail'));
    expect(screen.getAllByTestId('toast')).toHaveLength(2);
    act(() => {
      vi.advanceTimersByTime(6100);
    });
    expect(screen.getAllByTestId('toast')).toHaveLength(1);
    expect(screen.getByText(/Could not save/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Close message' }));
    expect(screen.queryByTestId('toast')).toBeNull();
    vi.useRealTimers();
  });
  it('keeps at most three', async () => {
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );
    for (let i = 0; i < 5; i++) await userEvent.click(screen.getByText('fail'));
    expect(screen.getAllByTestId('toast')).toHaveLength(3);
  });
});

describe('StatusChip and states', () => {
  it('chips carry their meaning as words', () => {
    render(<StatusChip tone="danger">Under-insured</StatusChip>);
    expect(screen.getByText('Under-insured')).toBeInTheDocument();
  });
  it('empty state shows Professor Sure as decoration with the text carrying the meaning', () => {
    render(<EmptyState title="No open claims. Nice and safe!" />);
    expect(
      screen.getByRole('heading', { name: 'No open claims. Nice and safe!' }),
    ).toBeInTheDocument();
    expect(document.querySelector('img[src="/brand/professor-sure.svg"]')).toHaveAttribute(
      'alt',
      '',
    );
  });
  it('error state is an alert, offers retry, shows the reference and has no owl', async () => {
    const retry = vi.fn();
    render(
      <ErrorState
        message="Could not load policies."
        error={new ApiError(500, {}, { requestId: 'req-7' })}
        onRetry={retry}
      />,
    );
    expect(screen.getByRole('alert')).toHaveTextContent('Reference: req-7');
    expect(document.querySelector('img')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(retry).toHaveBeenCalledOnce();
  });
  it('loading state is a busy status', () => {
    render(<LoadingState label="Loading policies" />);
    expect(screen.getByRole('status')).toHaveAttribute('aria-busy', 'true');
  });
  it('not-built state says so and invents nothing', () => {
    render(<NotBuiltState title="Policies" />);
    expect(screen.getByText('Policies is not built yet')).toBeInTheDocument();
    expect(screen.queryByRole('table')).toBeNull();
  });
});

interface Row {
  id: string;
  no: string;
  type: string;
  sum: number;
}
const data: Row[] = Array.from({ length: 30 }, (_, i) => ({
  id: String(i),
  no: `POL-${String(i + 1).padStart(3, '0')}`,
  type: i % 2 === 0 ? 'Fire' : 'Stock',
  sum: (i + 1) * 1000,
}));
const columns: Column<Row>[] = [
  {
    id: 'no',
    header: 'Policy no.',
    cell: (r) => r.no,
    sortValue: (r) => r.no,
    searchText: (r) => r.no,
  },
  { id: 'type', header: 'Type', cell: (r) => r.type, searchText: (r) => r.type },
  { id: 'sum', header: 'Sum insured', cell: (r) => r.sum, align: 'right', sortValue: (r) => r.sum },
];
const filters: TableFilter<Row>[] = [
  {
    id: 'type',
    label: 'Type',
    options: [
      { value: 'Fire', label: 'Fire' },
      { value: 'Stock', label: 'Stock' },
    ],
    match: (r, v) => r.type === v,
  },
];

function TableHarness({
  rows = data,
  loading = false,
  error = null,
}: {
  rows?: Row[];
  loading?: boolean;
  error?: Error | null;
}) {
  const table = useClientTable({ rows, columns, filters, pageSize: 10 });
  return (
    <DataTable
      noun="policies"
      nounSingular="policy"
      columns={columns}
      rows={table.pageRows}
      rowKey={(r) => r.id}
      state={table.state}
      onStateChange={table.setState}
      filters={filters}
      total={table.total}
      hasPrev={table.hasPrev}
      hasNext={table.hasNext}
      loading={loading}
      error={error}
      searchPlaceholder="Search by policy no."
      empty={{ title: 'No policies yet', description: 'Add a policy to track its cover.' }}
    />
  );
}

describe('DataTable', () => {
  it('shows the first page and a result line', () => {
    render(<TableHarness />);
    expect(screen.getByTestId('data-table-result')).toHaveTextContent('30 policies');
    expect(within(screen.getByRole('table')).getAllByRole('row')).toHaveLength(11);
  });
  it('pages with Previous and Next and moves focus to the result line', async () => {
    render(<TableHarness />);
    expect(screen.getByTestId('data-table-prev')).toBeDisabled();
    await userEvent.click(screen.getByTestId('data-table-next'));
    expect(within(screen.getByRole('table')).getByText('POL-011')).toBeInTheDocument();
    expect(screen.getByTestId('data-table-result')).toHaveFocus();
    await userEvent.click(screen.getByTestId('data-table-next'));
    await userEvent.click(screen.getByTestId('data-table-next'));
    expect(screen.getByTestId('data-table-next')).toBeDisabled();
  });
  it('sorts by a column and sets aria-sort', async () => {
    render(<TableHarness />);
    await userEvent.click(screen.getByTestId('data-table-sort-sum'));
    await userEvent.click(screen.getByTestId('data-table-sort-sum'));
    const header = screen.getByRole('columnheader', { name: /Sum insured/ });
    expect(header).toHaveAttribute('aria-sort', 'descending');
    expect(within(screen.getByRole('table')).getAllByRole('row')[1]).toHaveTextContent('POL-030');
  });
  it('searches after a short pause', async () => {
    render(<TableHarness />);
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search policies' }), 'POL-007');
    await waitFor(() => {
      expect(screen.getByTestId('data-table-result')).toHaveTextContent('1 policy');
    });
  });
  it('filters, and offers to clear when nothing matches', async () => {
    render(<TableHarness />);
    await userEvent.selectOptions(screen.getByTestId('data-table-filter-type'), 'Stock');
    expect(screen.getByTestId('data-table-result')).toHaveTextContent('15 policies');
    await userEvent.type(screen.getByRole('searchbox'), 'zzz');
    await screen.findByTestId('data-table-no-match');
    expect(screen.getByText('No results match these filters.')).toBeInTheDocument();
    expect(document.querySelector('img[src="/brand/professor-sure.svg"]')).toBeNull();
    await userEvent.click(screen.getByTestId('data-table-clear'));
    expect(screen.getByTestId('data-table-result')).toHaveTextContent('30 policies');
  });
  it('shows Professor Sure when the list is truly empty', () => {
    render(<TableHarness rows={[]} />);
    expect(screen.getByText('No policies yet')).toBeInTheDocument();
    expect(screen.getByTestId('empty-state')).toBeInTheDocument();
  });
  it('shows loading and error states', () => {
    const { rerender } = render(<TableHarness rows={[]} loading />);
    expect(screen.getByTestId('loading-state')).toBeInTheDocument();
    rerender(<TableHarness rows={[]} error={new Error('x')} />);
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Could not load policies. Check your connection and try again.',
    );
  });
  it('renders cards for phones alongside the table', () => {
    render(<TableHarness />);
    expect(within(screen.getByTestId('data-table-cards')).getAllByRole('listitem')).toHaveLength(
      10,
    );
  });
});
