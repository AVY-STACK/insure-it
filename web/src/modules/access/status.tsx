import { StatusChip } from '@/components/StatusChip';
import type { ChipTone } from '@/components/StatusChip';

const USER: Record<string, [ChipTone, string]> = {
  invited: ['warning', 'Invited'],
  active: ['success', 'Active'],
  inactive: ['neutral', 'Inactive'],
  anonymised: ['neutral', 'Former user'],
};

export function UserStatusChip({ status }: { status: string }) {
  const [tone, label] = USER[status] ?? ['neutral', status];
  return <StatusChip tone={tone}>{label}</StatusChip>;
}
