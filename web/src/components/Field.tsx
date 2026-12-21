import { forwardRef, useId, useState } from 'react';
import type {
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from 'react';
import { ChevronDownIcon, EyeIcon, EyeOffIcon, AlertIcon } from './icons';

export interface ControlA11y {
  id: string;
  'aria-describedby': string | undefined;
  'aria-invalid': true | undefined;
}

interface FieldFrameProps {
  label: string;
  hint?: ReactNode;
  error?: string | undefined;
  optional?: boolean;
  children: (a11y: ControlA11y) => ReactNode;
}

/** Label, help text, control, error, in that order. The label is always visible. */
export function Field({ label, hint, error, optional, children }: FieldFrameProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const describedBy = [hint ? hintId : null, error ? errorId : null].filter(Boolean).join(' ');
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-small font-medium text-text">
        {label}
        {optional && <span className="font-normal text-text-muted"> (optional)</span>}
      </label>
      {hint && (
        <p id={hintId} className="text-small text-text-muted">
          {hint}
        </p>
      )}
      {children({
        id,
        'aria-describedby': describedBy || undefined,
        'aria-invalid': error ? true : undefined,
      })}
      {error && (
        <p id={errorId} className="flex items-start gap-1 text-small text-danger-text">
          <AlertIcon className="mt-0.5 shrink-0" width="16" height="16" />
          <span>{error}</span>
        </p>
      )}
    </div>
  );
}

export const controlClass =
  'min-h-touch w-full rounded-control border bg-surface px-3 shadow-pressed text-body text-text placeholder:text-text-muted aria-[invalid=true]:border-2 aria-[invalid=true]:border-danger-text border-control-border disabled:bg-border disabled:text-text-muted';

type OwnProps = Omit<FieldFrameProps, 'children'>;

export type TextFieldProps = OwnProps & Omit<InputHTMLAttributes<HTMLInputElement>, 'id'>;

export const TextField = forwardRef<HTMLInputElement, TextFieldProps>(function TextField(
  { label, hint, error, optional, className = '', ...input },
  ref,
) {
  return (
    <Field label={label} hint={hint} error={error} optional={optional}>
      {(a11y) => (
        <input ref={ref} className={`${controlClass} ${className}`} {...a11y} {...input} />
      )}
    </Field>
  );
});

export const PasswordField = forwardRef<HTMLInputElement, TextFieldProps>(function PasswordField(
  { label, hint, error, optional, className = '', ...input },
  ref,
) {
  const [shown, setShown] = useState(false);
  return (
    <Field label={label} hint={hint} error={error} optional={optional}>
      {(a11y) => (
        <div className="relative">
          <input
            ref={ref}
            {...a11y}
            {...input}
            type={shown ? 'text' : 'password'}
            autoCapitalize="none"
            spellCheck={false}
            className={`${controlClass} pr-12 ${className}`}
          />
          <button
            type="button"
            aria-label={shown ? 'Hide password' : 'Show password'}
            aria-pressed={shown}
            data-testid="password-toggle"
            onClick={() => {
              setShown((s) => !s);
            }}
            className="absolute inset-y-0 right-0 flex w-touch items-center justify-center rounded-control text-text-muted hover:text-text"
          >
            {shown ? <EyeOffIcon /> : <EyeIcon />}
          </button>
        </div>
      )}
    </Field>
  );
});

export interface SelectOption {
  value: string;
  label: string;
}

export type SelectFieldProps = OwnProps &
  Omit<SelectHTMLAttributes<HTMLSelectElement>, 'id' | 'children'> & { options: SelectOption[] };

export const SelectField = forwardRef<HTMLSelectElement, SelectFieldProps>(function SelectField(
  { label, hint, error, optional, options, className = '', ...select },
  ref,
) {
  return (
    <Field label={label} hint={hint} error={error} optional={optional}>
      {(a11y) => (
        <div className="relative">
          <select
            ref={ref}
            {...a11y}
            {...select}
            className={`${controlClass} appearance-none pr-10 ${className}`}
          >
            {options.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          <ChevronDownIcon className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-text-muted" />
        </div>
      )}
    </Field>
  );
});

export type TextAreaFieldProps = OwnProps & Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, 'id'>;

export const TextAreaField = forwardRef<HTMLTextAreaElement, TextAreaFieldProps>(
  function TextAreaField({ label, hint, error, optional, className = '', ...area }, ref) {
    return (
      <Field label={label} hint={hint} error={error} optional={optional}>
        {(a11y) => (
          <textarea
            ref={ref}
            rows={4}
            className={`${controlClass} py-2 ${className}`}
            {...a11y}
            {...area}
          />
        )}
      </Field>
    );
  },
);
