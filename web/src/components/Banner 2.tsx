import type { ReactNode } from 'react';
import { AlertIcon, CheckCircleIcon, InfoIcon } from './icons';

type Tone = 'info' | 'warning' | 'danger' | 'success';

const styles: Record<Tone, string> = {
  info: 'bg-info-bg [&>svg]:text-info-text',
  warning: 'bg-warning-bg [&>svg]:text-warning-text',
  danger: 'bg-danger-bg [&>svg]:text-danger-text',
  success: 'bg-success-bg [&>svg]:text-success-text',
};

/** Fill is the status colour, text is `text`, icon is the status text colour. */
export function Banner({
  tone,
  children,
  action,
  role,
  'data-testid': testId,
}: {
  tone: Tone;
  children: ReactNode;
  action?: ReactNode;
  role?: 'status' | 'alert';
  'data-testid'?: string;
}) {
  const Icon = tone === 'success' ? CheckCircleIcon : tone === 'info' ? InfoIcon : AlertIcon;
  return (
    <div
      role={role}
      data-testid={testId}
      className={`flex flex-wrap items-center gap-3 rounded-card px-4 py-3 text-small text-text ${styles[tone]}`}
    >
      <Icon className="shrink-0" />
      <div className="min-w-0 flex-1">{children}</div>
      {action}
    </div>
  );
}
