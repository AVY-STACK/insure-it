import { StatusChip } from '@/components/StatusChip';
import type { ChipTone } from '@/components/StatusChip';

const TONES: Record<string, { tone: ChipTone; label: string }> = {
  active: { tone: 'success', label: 'Active' },
  expired: { tone: 'neutral', label: 'Expired' },
  cancelled: { tone: 'danger', label: 'Cancelled' },
  draft: { tone: 'info', label: 'Draft' },
};

export function PolicyStatusChip({ status }: { status: string }) {
  const t = TONES[status] ?? { tone: 'neutral' as ChipTone, label: status };
  return <StatusChip tone={t.tone}>{t.label}</StatusChip>;
}

export const POLICY_STATUS_OPTIONS = Object.entries(TONES).map(([value, t]) => ({
  value,
  label: t.label,
}));
