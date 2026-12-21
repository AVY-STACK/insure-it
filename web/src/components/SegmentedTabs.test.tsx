import { useState } from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { SegmentedTabs } from './SegmentedTabs';
import type { TabVariant } from './SegmentedTabs';

const ITEMS = [
  { id: 'a', label: 'One', icon: <svg data-testid="icon-a" /> },
  { id: 'b', label: 'Two', icon: <svg data-testid="icon-b" /> },
  { id: 'c', label: 'Three', icon: <svg data-testid="icon-c" /> },
];

function Harness({ variant }: { variant: TabVariant }) {
  const [value, setValue] = useState('a');
  return (
    <SegmentedTabs
      label="Sections"
      items={ITEMS}
      value={value}
      onChange={setValue}
      variant={variant}
    />
  );
}

describe('SegmentedTabs', () => {
  it('marks one tab selected and makes it the only tab stop', () => {
    render(<Harness variant="pill" />);
    const tabs = screen.getAllByRole('tab');
    expect(tabs.map((t) => t.getAttribute('aria-selected'))).toEqual(['true', 'false', 'false']);
    expect(tabs.map((t) => t.getAttribute('tabindex'))).toEqual(['0', '-1', '-1']);
  });

  it('moves and selects with the arrow keys, wrapping round', async () => {
    const user = userEvent.setup();
    render(<Harness variant="liquid" />);
    screen.getByRole('tab', { name: 'One' }).focus();
    await user.keyboard('{ArrowLeft}');
    expect(screen.getByRole('tab', { name: 'Three' })).toHaveAttribute('aria-selected', 'true');
    await user.keyboard('{ArrowRight}');
    expect(screen.getByRole('tab', { name: 'One' })).toHaveAttribute('aria-selected', 'true');
  });

  it('shows the label only on the active tab in the expanding style, but keeps every tab named', async () => {
    const user = userEvent.setup();
    render(<Harness variant="expanding" />);
    expect(screen.queryByText('Two')).toBeNull();
    expect(screen.getByRole('tab', { name: 'Two' })).toBeInTheDocument(); // named by aria-label
    await user.click(screen.getByRole('tab', { name: 'Two' }));
    expect(screen.getByText('Two')).toBeInTheDocument();
    expect(screen.queryByText('One')).toBeNull();
  });
});
