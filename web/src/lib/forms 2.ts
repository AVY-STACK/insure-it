import type { FieldErrors, FieldValues, Path } from 'react-hook-form';

/**
 * On a failed submit, focus the first invalid field in screen order. React Hook Form would use the
 * order in which fields happened to register, which differs from the page when fields live in child
 * components (a Password field once beat Email that way).
 */
export function focusFirstInvalid<T extends FieldValues>(
  errors: FieldErrors<T>,
  order: Path<T>[],
  setFocus: (name: Path<T>) => void,
): void {
  const first = order.find((name) => name in errors);
  if (first) setFocus(first);
}
