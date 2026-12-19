import { useEffect, useMemo, useState } from 'react';
import { useForm, useWatch } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { z } from 'zod';
import { Banner } from '@/components/Banner';
import { Button } from '@/components/Button';
import { CheckboxGroup } from '@/components/CheckboxGroup';
import { ConsentBox } from '@/components/ConsentBox';
import { TextField } from '@/components/Field';
import { PageHeader } from '@/components/PageHeader';
import { ErrorState, LoadingState } from '@/components/states';
import { useToast } from '@/components/Toast';
import { UnsavedChangesDialog, useUnsavedChangesGuard } from '@/components/unsaved';
import { apiRequest } from '@/lib/api/client';
import { describeError } from '@/lib/api/messages';
import { useAllPages } from '@/lib/api/lists';
import type { PlantOut, RoleOut, UserOut } from '@/lib/api/models';
import { ApiError } from '@/lib/api/problem';
import { focusFirstInvalid } from '@/lib/forms';
import { useConsent } from '@/lib/useConsent';
import type { UsersBase } from './usersBases';

const schema = z.object({
  name: z.string().trim().min(1, 'Enter a name.').max(200),
  email: z.string().trim().min(1, 'Enter an email.').pipe(z.email('Enter a valid email address.')),
  phone: z.string().trim(),
  totp: z.string(),
});
type Values = z.infer<typeof schema>;

const sameSet = (a: string[], b: string[]) =>
  a.length === b.length && a.every((x) => b.includes(x));

function UserForm({ base, user }: { base: UsersBase; user?: UserOut }) {
  const editing = user !== undefined;
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const toast = useToast();
  const consent = useConsent();

  const roles = useAllPages<RoleOut>(['roles'], '/roles', {}, base.company);
  const plants = useAllPages<PlantOut>(['plants'], '/plants', {}, base.company);

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: user?.name ?? '',
      email: user?.email ?? '',
      phone: user?.phone ?? '',
      totp: '',
    },
    shouldFocusError: false,
  });
  const [roleIds, setRoleIds] = useState<string[]>(user?.roles.map((r) => r.id) ?? []);
  const [plantIds, setPlantIds] = useState<string[]>(user?.plant_ids ?? []);
  const [isAdmin, setIsAdmin] = useState(user?.is_admin ?? false);
  const [unlocked, setUnlocked] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [rolesError, setRolesError] = useState<string | undefined>();
  const [plantsError, setPlantsError] = useState<string | undefined>();

  const values = useWatch({ control: form.control });
  const locked = user?.first_signin_at != null && !unlocked;
  const personalChanged =
    user === undefined ||
    values.name !== user.name ||
    values.email !== (user.email ?? '') ||
    values.phone !== (user.phone ?? '');
  const emailChanged = user !== undefined && values.email !== (user.email ?? '');
  const needsTotp = user !== undefined && emailChanged && user.first_signin_at != null;

  // A tick must not survive a later edit of a personal field.
  const personalKey = `${values.name ?? ''}|${values.email ?? ''}|${values.phone ?? ''}`;
  const resetConsent = consent.reset;
  useEffect(() => {
    resetConsent();
  }, [personalKey, resetConsent]);

  const rolesChanged =
    user === undefined ||
    !sameSet(
      roleIds,
      user.roles.map((r) => r.id),
    );
  const plantsChanged = user === undefined || !sameSet(plantIds, user.plant_ids);
  const dirty =
    form.formState.isDirty ||
    (user
      ? rolesChanged || plantsChanged || isAdmin !== user.is_admin
      : roleIds.length + plantIds.length > 0);
  const { blocker, leaveNow } = useUnsavedChangesGuard(dirty);

  const plantScoped = (roles.data ?? []).some((r) => roleIds.includes(r.id) && r.plant_scoped);
  const consentBlocked = personalChanged && consent.blockReason !== null;

  const save = useMutation({
    mutationFn: async (v: Values) => {
      const personal = {
        name: v.name,
        email: v.email.toLowerCase(),
        phone: v.phone || undefined,
      };
      if (!user) {
        return apiRequest<UserOut>(base.api, {
          method: 'POST',
          body: {
            ...personal,
            is_admin: base.company ? isAdmin : undefined,
            role_ids: base.company ? roleIds : undefined,
            plant_ids: base.company ? plantIds : undefined,
            consent: consent.payload,
          },
        });
      }
      let saved = user;
      if (personalChanged) {
        saved = await apiRequest<UserOut>(`${base.api}/${user.id}`, {
          method: 'PATCH',
          body: {
            name: v.name !== user.name ? personal.name : undefined,
            email: emailChanged ? personal.email : undefined,
            phone: v.phone !== (user.phone ?? '') ? personal.phone : undefined,
            consent: consent.payload,
            totp_code: needsTotp ? v.totp : undefined,
          },
        });
      }
      if (base.company) {
        if (isAdmin !== user.is_admin) {
          saved = await apiRequest<UserOut>(`${base.api}/${user.id}`, {
            method: 'PATCH',
            body: { is_admin: isAdmin },
          });
        }
        if (rolesChanged)
          saved = await apiRequest<UserOut>(`/users/${user.id}/roles`, {
            method: 'PUT',
            body: { ids: roleIds },
          });
        if (plantsChanged)
          saved = await apiRequest<UserOut>(`/users/${user.id}/plants`, {
            method: 'PUT',
            body: { ids: plantIds },
          });
      }
      return saved;
    },
    onSuccess: async (saved) => {
      leaveNow();
      toast.success(
        editing
          ? 'Changes saved'
          : `Invite sent to ${saved.email ?? 'the new person'}. It works for 72 hours.`,
      );
      await queryClient.invalidateQueries({ queryKey: ['users', base.api] });
      await queryClient.invalidateQueries({ queryKey: ['user', base.api, user?.id] });
      void navigate(base.app);
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === 'email_taken') {
        form.setError('email', { message: describeError(e) });
        form.setFocus('email');
      } else {
        setError(describeError(e));
      }
    },
  });

  const submit = form.handleSubmit(
    (v) => {
      setError(null);
      setRolesError(undefined);
      setPlantsError(undefined);
      if (base.company && !isAdmin && roleIds.length === 0) {
        setRolesError('Choose at least one role.');
        return;
      }
      if (base.company && plantScoped && plantIds.length === 0) {
        setPlantsError('Choose at least one plant.');
        return;
      }
      if (needsTotp && !v.totp.trim()) {
        form.setError('totp', { message: 'Enter the 6-digit code from your authenticator app.' });
        form.setFocus('totp');
        return;
      }
      save.mutate(v);
    },
    (errors) => {
      focusFirstInvalid(errors, ['name', 'email', 'phone', 'totp'], form.setFocus);
    },
  );

  const title = editing ? 'Edit person' : `Add ${base.nounSingular}`;
  const roleOptions = useMemo(
    () =>
      (roles.data ?? []).map((r) => ({
        value: r.id,
        label: r.name,
        hint: r.plant_scoped ? 'Assigned plants only' : undefined,
      })),
    [roles.data],
  );

  return (
    <div className="max-w-180">
      <PageHeader title={title} />
      <form
        onSubmit={(e) => void submit(e)}
        noValidate
        className="flex flex-col gap-5"
        data-testid="user-form"
      >
        {locked && (
          <Banner
            tone="info"
            data-testid="locked-note"
            action={
              <Button
                variant="secondary"
                onClick={() => {
                  setUnlocked(true);
                }}
                data-testid="correct-details"
              >
                Correct details
              </Button>
            }
          >
            Locked after first sign-in.
          </Banner>
        )}
        {unlocked && <Banner tone="info">This change is recorded in the audit log.</Banner>}
        <TextField
          label="Name"
          autoComplete="off"
          readOnly={locked}
          error={form.formState.errors.name?.message}
          data-testid="user-name"
          {...form.register('name')}
        />
        <TextField
          label="Email"
          type="email"
          autoComplete="off"
          readOnly={locked}
          error={form.formState.errors.email?.message}
          data-testid="user-email"
          {...form.register('email')}
        />
        <TextField
          label="Phone"
          type="tel"
          optional
          autoComplete="off"
          readOnly={locked}
          error={form.formState.errors.phone?.message}
          data-testid="user-phone"
          {...form.register('phone')}
        />
        {needsTotp && (
          <TextField
            label="Your authenticator code"
            hint="Needed to change an email address after first sign-in. The person will get a new invite."
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            error={form.formState.errors.totp?.message}
            data-testid="user-totp"
            {...form.register('totp')}
          />
        )}
        {base.company && (
          <>
            <CheckboxGroup
              legend="Roles"
              options={roleOptions}
              value={roleIds}
              onChange={setRoleIds}
              error={rolesError}
              emptyText={
                roles.isPending ? 'Loading roles' : 'No roles yet. Add one on the Roles tab.'
              }
              data-testid="role-checks"
            />
            <CheckboxGroup
              legend="Plants"
              hint={
                plantScoped
                  ? 'Required: a plant reporter sees only the plants chosen here.'
                  : 'Leave empty for all plants.'
              }
              options={(plants.data ?? []).map((p) => ({
                value: p.id,
                label: `${p.erp_plant_code} · ${p.name}`,
              }))}
              value={plantIds}
              onChange={setPlantIds}
              error={plantsError}
              emptyText={
                plants.isPending ? 'Loading plants' : 'No plants yet. Add one on the Plants tab.'
              }
              data-testid="plant-checks"
            />
            <label className="flex min-h-touch items-center gap-3 text-body">
              <input
                type="checkbox"
                className="h-5 w-5"
                checked={isAdmin}
                onChange={(e) => {
                  setIsAdmin(e.target.checked);
                }}
                data-testid="user-is-admin"
              />
              Company Admin
            </label>
          </>
        )}
        <ConsentBox consent={consent} visible={personalChanged} />
        {error && (
          <Banner tone="danger" role="alert" data-testid="form-error">
            {error}
          </Banner>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <Button
            type="submit"
            busy={save.isPending}
            disabled={consentBlocked}
            aria-describedby={consentBlocked ? 'save-reason' : undefined}
            data-testid="user-save"
          >
            {save.isPending ? 'Saving' : editing ? 'Save changes' : `Add ${base.nounSingular}`}
          </Button>
          <Link
            to={base.app}
            className="inline-flex min-h-touch items-center px-2 text-brand underline"
          >
            Cancel
          </Link>
          {consentBlocked && (
            <p id="save-reason" className="text-small text-text-muted" data-testid="save-reason">
              {consent.blockReason}
            </p>
          )}
        </div>
      </form>
      <UnsavedChangesDialog blocker={blocker} />
    </div>
  );
}

/** Add or edit a person. Personal details need consent; roles and plants alone do not (spec 8.9). */
export function UserFormPage({ base }: { base: UsersBase }) {
  const { userId } = useParams();
  const existing = useQuery({
    queryKey: ['user', base.api, userId],
    queryFn: () => apiRequest<UserOut>(`${base.api}/${userId ?? ''}`),
    enabled: userId !== undefined,
  });
  if (userId === undefined) return <UserForm base={base} />;
  if (existing.isPending) return <LoadingState label="Loading this person" />;
  if (existing.isError) {
    return (
      <ErrorState
        message="We could not find this page. It may have been removed, or you may not have access."
        error={existing.error}
      />
    );
  }
  return <UserForm key={existing.data.id} base={base} user={existing.data} />;
}
