import { useState } from 'react';
import { render, renderHook, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import {
  createMemoryRouter,
  Link,
  MemoryRouter,
  RouterProvider,
  useLocation,
} from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/lib/api/problem';
import { describeError } from '@/lib/api/messages';
import { currentNotice, useConsent } from '@/lib/useConsent';
import { json, mockApi } from '@/test/utils';
import { Banner } from './Banner';
import { CheckboxGroup } from './CheckboxGroup';
import { ConfirmDialog } from './ConfirmDialog';
import { ConsentBox } from './ConsentBox';
import { PageHeader } from './PageHeader';
import { TabNav } from './TabNav';
import { UnsavedChangesDialog, useUnsavedChangesGuard } from './unsaved';

const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    {children}
  </QueryClientProvider>
);

const notice = (over: Record<string, unknown> = {}) => ({
  id: 'n1',
  purpose: 'run_insurance_claims',
  version: 1,
  text: 'We use your details to run claims.',
  published: true,
  effective_from: '2020-01-01',
  ...over,
});

describe('describeError', () => {
  it('maps known codes to plain words', () => {
    expect(describeError(new ApiError(400, { code: 'consent_required' }))).toMatch(/consent box/);
    expect(describeError(new ApiError(409, { code: 'last_admin' }))).toMatch(/only active admin/);
  });
  it('falls back by status', () => {
    expect(describeError(new ApiError(0))).toMatch(/Could not reach/);
    expect(describeError(new ApiError(429, {}, { retryAfterSeconds: 30 }))).toMatch(/Too many/);
    expect(describeError(new ApiError(403))).toMatch(/do not have access/);
    expect(describeError(new ApiError(404))).toMatch(/could not find/);
    expect(describeError(new ApiError(500), 'fallback')).toBe('fallback');
    expect(describeError(new ApiError(422, { detail: 'Plain detail.' }))).toBe('Plain detail.');
    expect(describeError(new Error('x'), 'fallback')).toBe('fallback');
  });
});

describe('currentNotice', () => {
  it('takes the newest published notice already in force for the purpose', () => {
    const items = [
      notice({ version: 1 }),
      notice({ version: 2 }),
      notice({ version: 3, published: false }),
      notice({ version: 4, effective_from: '2999-01-01' }),
      notice({ version: 5, purpose: 'other' }),
    ] as never[];
    expect(currentNotice(items, 'run_insurance_claims', '2026-01-01')?.version).toBe(2);
    expect(currentNotice([], 'run_insurance_claims', '2026-01-01')).toBeNull();
  });
});

describe('useConsent', () => {
  it('starts unticked and gives a payload only after the tick', async () => {
    mockApi({ 'GET /consent-notices': () => ({ items: [notice()] }) });
    const { result } = renderHook(() => useConsent(), { wrapper });
    expect(result.current.state).toBe('loading');
    await waitFor(() => {
      expect(result.current.state).toBe('ready');
    });
    expect(result.current.payload).toBeUndefined();
    expect(result.current.blockReason).toMatch(/Tick/);
    await waitFor(() => {
      result.current.setChecked(true);
    });
    await waitFor(() => {
      expect(result.current.payload).toEqual({
        notice_version: 1,
        purpose: 'run_insurance_claims',
      });
    });
    expect(result.current.blockReason).toBeNull();
    result.current.reset();
    await waitFor(() => {
      expect(result.current.checked).toBe(false);
    });
  });
  it('says so when no notice is published, and when loading fails', async () => {
    mockApi({ 'GET /consent-notices': () => ({ items: [] }) });
    const missing = renderHook(() => useConsent(), { wrapper });
    await waitFor(() => {
      expect(missing.result.current.state).toBe('missing');
    });
    expect(missing.result.current.blockReason).toMatch(/cannot be saved/);
    mockApi({ 'GET /consent-notices': () => json({ title: 'x' }, 500) });
    const failed = renderHook(() => useConsent(), { wrapper });
    await waitFor(() => {
      expect(failed.result.current.state).toBe('error');
    });
  });
});

describe('ConsentBox', () => {
  function Harness() {
    const consent = useConsent();
    return <ConsentBox consent={consent} />;
  }
  it('shows the notice text and an unticked box', async () => {
    mockApi({ 'GET /consent-notices': () => ({ items: [notice()] }) });
    render(<Harness />, { wrapper });
    expect(await screen.findByTestId('consent-text')).toHaveTextContent('run claims');
    expect(screen.getByTestId('consent-checkbox')).not.toBeChecked();
    await userEvent.click(screen.getByTestId('consent-checkbox'));
    expect(screen.getByTestId('consent-checkbox')).toBeChecked();
  });
  it('warns when there is no published notice', async () => {
    mockApi({ 'GET /consent-notices': () => ({ items: [] }) });
    render(<Harness />, { wrapper });
    expect(await screen.findByTestId('consent-missing')).toBeInTheDocument();
  });
  it('offers a retry when the notice cannot be loaded', async () => {
    let fail = true;
    mockApi({
      'GET /consent-notices': () => (fail ? json({ title: 'x' }, 500) : { items: [notice()] }),
    });
    render(<Harness />, { wrapper });
    const retry = await screen.findByRole('button', { name: 'Try again' });
    fail = false;
    await userEvent.click(retry);
    expect(await screen.findByTestId('consent-checkbox')).toBeInTheDocument();
  });
  it('renders nothing when hidden', () => {
    mockApi({ 'GET /consent-notices': () => ({ items: [] }) });
    function Hidden() {
      return <ConsentBox consent={useConsent()} visible={false} />;
    }
    render(<Hidden />, { wrapper });
    expect(screen.queryByTestId('consent-box')).toBeNull();
  });
});

describe('CheckboxGroup', () => {
  it('toggles values, shows hints, errors and the empty text', async () => {
    const onChange = vi.fn();
    const { rerender } = render(
      <CheckboxGroup
        legend="Roles"
        options={[
          { value: 'a', label: 'Alpha', hint: 'First' },
          { value: 'b', label: 'Beta' },
        ]}
        value={['a']}
        onChange={onChange}
        error="Pick one"
        data-testid="roles"
      />,
    );
    expect(screen.getByRole('group', { name: 'Roles' })).toBeInTheDocument();
    expect(screen.getByText('Pick one')).toBeInTheDocument();
    await userEvent.click(screen.getByTestId('roles-b'));
    expect(onChange).toHaveBeenLastCalledWith(['a', 'b']);
    await userEvent.click(screen.getByTestId('roles-a'));
    expect(onChange).toHaveBeenLastCalledWith([]);
    rerender(
      <CheckboxGroup
        legend="Plants"
        options={[]}
        value={[]}
        onChange={onChange}
        emptyText="None yet"
        hint="Optional"
      />,
    );
    expect(screen.getByText('None yet')).toBeInTheDocument();
    expect(screen.getByText('Optional')).toBeInTheDocument();
  });
});

describe('ConfirmDialog, Banner and PageHeader', () => {
  it('confirms, cancels and shows a busy label and an error', async () => {
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    const { rerender } = render(
      <ConfirmDialog
        open
        title="Remove?"
        confirmLabel="Remove"
        busyLabel="Removing"
        onConfirm={onConfirm}
        onCancel={onCancel}
        error="It failed"
      >
        Body
      </ConfirmDialog>,
    );
    expect(screen.getByTestId('confirm-error')).toHaveTextContent('It failed');
    await userEvent.click(screen.getByTestId('confirm-ok'));
    await userEvent.click(screen.getByTestId('confirm-cancel'));
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(onCancel).toHaveBeenCalledTimes(1);
    rerender(
      <ConfirmDialog
        open
        busy
        title="Remove?"
        confirmLabel="Remove"
        busyLabel="Removing"
        onConfirm={onConfirm}
        onCancel={onCancel}
      >
        Body
      </ConfirmDialog>,
    );
    expect(screen.getByTestId('confirm-ok')).toHaveTextContent('Removing');
  });
  it('renders banners in every tone and a header with actions', () => {
    render(
      <>
        {(['info', 'warning', 'danger', 'success'] as const).map((t) => (
          <Banner key={t} tone={t} action={<button type="button">Act {t}</button>}>
            Message {t}
          </Banner>
        ))}
        <PageHeader title="Title" actions={<button type="button">Do it</button>} />
      </>,
    );
    expect(screen.getByText('Message success')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Title' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Do it' })).toBeInTheDocument();
  });
});

describe('TabNav', () => {
  const few = [
    { to: '/a', label: 'Alpha' },
    { to: '/b', label: 'Beta' },
  ];
  const many = Array.from({ length: 6 }, (_, i) => ({
    to: `/t${String(i)}`,
    label: `Tab ${String(i)}`,
  }));
  function Where() {
    return <p data-testid="where">{useLocation().pathname}</p>;
  }
  it('marks the active tab and moves focus with the arrow keys', async () => {
    render(
      <MemoryRouter initialEntries={['/b']}>
        <TabNav label="Sections" tabs={few}>
          <Where />
        </TabNav>
      </MemoryRouter>,
    );
    expect(screen.getByRole('tab', { name: 'Beta' })).toHaveAttribute('aria-selected', 'true');
    screen.getByRole('tab', { name: 'Beta' }).focus();
    await userEvent.keyboard('{ArrowRight}');
    expect(screen.getByRole('tab', { name: 'Alpha' })).toHaveFocus();
    await userEvent.keyboard('{ArrowLeft}');
    expect(screen.getByRole('tab', { name: 'Beta' })).toHaveFocus();
    await userEvent.keyboard('a');
    expect(screen.queryByTestId('tab-select')).toBeNull();
  });
  it('offers a select for phones when there are six tabs or more', async () => {
    render(
      <MemoryRouter initialEntries={['/t2']}>
        <TabNav label="Sections" tabs={many}>
          <Where />
        </TabNav>
      </MemoryRouter>,
    );
    await userEvent.selectOptions(screen.getByTestId('tab-select'), '/t4');
    expect(screen.getByTestId('where')).toHaveTextContent('/t4');
  });
});

describe('unsaved changes guard', () => {
  function Form({ dirty }: { dirty: boolean }) {
    const { blocker, leaveNow } = useUnsavedChangesGuard(dirty);
    const [n, setN] = useState(0);
    return (
      <div>
        <Link to="/other" data-testid="go">
          Go
        </Link>
        <Link
          to="/other"
          data-testid="go-saved"
          onClick={() => {
            leaveNow();
            setN(n + 1);
          }}
        >
          Go saved
        </Link>
        <UnsavedChangesDialog blocker={blocker} />
      </div>
    );
  }
  const routerFor = (dirty: boolean) =>
    createMemoryRouter(
      [
        { path: '/', element: <Form dirty={dirty} /> },
        { path: '/other', element: <p>Other page</p> },
      ],
      { initialEntries: ['/'] },
    );
  it('asks first, lets the person stay or leave', async () => {
    render(<RouterProvider router={routerFor(true)} />);
    await userEvent.click(screen.getByTestId('go'));
    expect(await screen.findByTestId('unsaved-dialog')).toBeInTheDocument();
    await userEvent.click(screen.getByTestId('unsaved-keep'));
    expect(screen.queryByText('Other page')).toBeNull();
    await userEvent.click(screen.getByTestId('go'));
    await userEvent.click(await screen.findByTestId('unsaved-leave'));
    expect(await screen.findByText('Other page')).toBeInTheDocument();
  });
  it('does not ask when nothing changed, or right after a save', async () => {
    const clean = render(<RouterProvider router={routerFor(false)} />);
    await userEvent.click(screen.getByTestId('go'));
    expect(await screen.findByText('Other page')).toBeInTheDocument();
    clean.unmount();
    render(<RouterProvider router={routerFor(true)} />);
    await userEvent.click(screen.getByTestId('go-saved'));
    expect(await screen.findByText('Other page')).toBeInTheDocument();
  });
  it('sets a beforeunload prompt only while dirty', () => {
    const add = vi.spyOn(window, 'addEventListener');
    render(<RouterProvider router={routerFor(true)} />);
    expect(add).toHaveBeenCalledWith('beforeunload', expect.any(Function));
    add.mockRestore();
  });
});
