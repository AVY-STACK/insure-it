export type ChipTone = 'success' | 'warning' | 'danger' | 'info' | 'neutral';

const tones: Record<ChipTone, string> = {
  success: 'bg-success-bg text-success-text',
  warning: 'bg-warning-bg text-warning-text',
  danger: 'bg-danger-bg text-danger-text',
  info: 'bg-info-bg text-info-text',
  neutral: 'bg-ground text-text-muted border border-border',
};

/** Status is always words. Colour only reinforces them. */
export function StatusChip({ tone, children }: { tone: ChipTone; children: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-pill px-2.5 py-0.5 text-caption font-medium whitespace-nowrap ${tones[tone]}`}
    >
      {children}
    </span>
  );
}
