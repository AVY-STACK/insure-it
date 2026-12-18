import { useFormContext } from 'react-hook-form';
import { SelectField, TextField } from '@/components/Field';
import { normaliseAlias, tierOptions } from './schemas';
import type { ForgotValues } from './schemas';

/**
 * "Sign in as", alias and email, shared by sign-in and forgot-password. Changing the tier clears the
 * alias and keeps the email. Extra values to clear on a tier change go in `onTierChange`.
 */
export function IdentityFields({ onTierChange }: { onTierChange?: () => void }) {
  const {
    register,
    watch,
    setValue,
    formState: { errors },
  } = useFormContext<ForgotValues>();
  const tier = watch('tier');
  const aliasReg = register('alias');
  const label = tier === 'group' ? 'Group alias' : 'Company alias';

  return (
    <>
      <SelectField
        label="Sign in as"
        options={[...tierOptions]}
        data-testid="tier-select"
        error={errors.tier?.message}
        {...register('tier', {
          onChange: () => {
            setValue('alias', '');
            onTierChange?.();
          },
        })}
      />
      {tier !== 'platform' && (
        <TextField
          label={label}
          autoCapitalize="characters"
          autoComplete="organization"
          maxLength={10}
          spellCheck={false}
          data-testid="alias-input"
          error={errors.alias?.message}
          {...aliasReg}
          onChange={(event) => {
            event.target.value = normaliseAlias(event.target.value);
            void aliasReg.onChange(event);
          }}
        />
      )}
      <TextField
        label="Email"
        type="email"
        autoComplete="username"
        data-testid="email-input"
        error={errors.email?.message}
        {...register('email')}
      />
    </>
  );
}
