import { useId } from 'react';
import { AlertIcon } from './icons';

export interface CheckOption {
  value: string;
  label: string;
  hint?: string;
}

/** Related checkboxes in a fieldset with a legend. Each box has a 44 px hit area. */
export function CheckboxGroup({
  legend,
  options,
  value,
  onChange,
  error,
  hint,
  emptyText,
  'data-testid': testId,
}: {
  legend: string;
  options: CheckOption[];
  value: string[];
  onChange: (next: string[]) => void;
  error?: string | undefined;
  hint?: string;
  emptyText?: string;
  'data-testid'?: string;
}) {
  const id = useId();
  return (
    <fieldset
      className="flex flex-col gap-1"
      aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
      aria-invalid={error ? true : undefined}
      data-testid={testId}
    >
      <legend className="text-small font-medium">{legend}</legend>
      {hint && (
        <p id={`${id}-hint`} className="text-small text-text-muted">
          {hint}
        </p>
      )}
      {options.length === 0 && emptyText && (
        <p className="text-small text-text-muted">{emptyText}</p>
      )}
      {options.map((o) => (
        <label key={o.value} className="flex min-h-touch items-center gap-3 text-body">
          <input
            type="checkbox"
            className="h-5 w-5 shrink-0"
            checked={value.includes(o.value)}
            onChange={(e) => {
              onChange(e.target.checked ? [...value, o.value] : value.filter((v) => v !== o.value));
            }}
            data-testid={`${testId ?? 'check'}-${o.value}`}
          />
          <span>
            {o.label}
            {o.hint && <span className="block text-small text-text-muted">{o.hint}</span>}
          </span>
        </label>
      ))}
      {error && (
        <p id={`${id}-error`} className="flex items-start gap-1 text-small text-danger-text">
          <AlertIcon className="mt-0.5 shrink-0" width="16" height="16" />
          <span>{error}</span>
        </p>
      )}
    </fieldset>
  );
}
