import { useState } from 'react';
import { PageHeader } from '@/components/PageHeader';
import { Card } from '@/components/Card';
import { SegmentedTabs } from '@/components/SegmentedTabs';
import type { SegmentItem, TabVariant } from '@/components/SegmentedTabs';
import { BuildingIcon, HomeIcon, ShieldIcon, UserIcon, UsersIcon } from '@/components/icons';

const ICONED: SegmentItem[] = [
  { id: 'home', label: 'Home', icon: <HomeIcon /> },
  { id: 'policies', label: 'Policies', icon: <ShieldIcon /> },
  { id: 'sites', label: 'Plants', icon: <BuildingIcon /> },
  { id: 'people', label: 'People', icon: <UsersIcon /> },
  { id: 'me', label: 'Profile', icon: <UserIcon /> },
];
const TEXT: SegmentItem[] = ['Users', 'Roles', 'Plants', 'Support'].map((label) => ({
  id: label.toLowerCase(),
  label,
}));

const VARIANTS: { variant: TabVariant; name: string; note: string; items: SegmentItem[] }[] = [
  {
    variant: 'pill',
    name: 'Sliding pill',
    note: 'A pill springs to the chosen tab. Good for page sections.',
    items: TEXT,
  },
  {
    variant: 'liquid',
    name: 'Liquid swell',
    note: 'The same slide with an overshoot and a raised shadow.',
    items: TEXT,
  },
  {
    variant: 'expanding',
    name: 'Expanding label',
    note: 'Icons only; the chosen tab opens its label. Good on a phone.',
    items: ICONED,
  },
];

function Demo({ variant, name, note, items }: (typeof VARIANTS)[number]) {
  const [value, setValue] = useState(items[0]?.id ?? '');
  return (
    <Card>
      <div className="flex flex-col gap-3">
        <div>
          <h2 className="text-heading font-semibold">{name}</h2>
          <p className="text-small text-text-muted">{note}</p>
        </div>
        <SegmentedTabs
          label={name}
          items={items}
          value={value}
          onChange={setValue}
          variant={variant}
        />
      </div>
    </Card>
  );
}

/** Development only: every tab style side by side, so one can be chosen before it is used on a screen. */
export function DesignGallery() {
  return (
    <>
      <PageHeader title="Tab styles" />
      <div className="grid gap-4 md:grid-cols-2">
        {VARIANTS.map((v) => (
          <Demo key={v.variant} {...v} />
        ))}
      </div>
    </>
  );
}
