import { useMutation } from '@tanstack/react-query';
import { apiRequest } from '@/lib/api/client';
import { endpoints } from '@/lib/api/endpoints';
import type { ThemePreference } from '@/lib/api/models';
import { MoonIcon, SunIcon } from '@/components/icons';
import { useToast } from '@/components/Toast';
import { useAuth } from '@/modules/auth/AuthProvider';
import { useTheme } from './ThemeProvider';

/** Saves the choice to user_preferences when signed in. Reverts and says so if that fails. */
export function useSaveThemePreference() {
  const { preference, setPreference } = useTheme();
  const { status } = useAuth();
  const toast = useToast();
  const save = useMutation({
    mutationFn: (theme: ThemePreference) =>
      apiRequest(endpoints.mePreferences, { method: 'PATCH', body: { theme } }),
  });
  return (next: ThemePreference) => {
    const previous = preference;
    setPreference(next);
    if (status !== 'authenticated') return;
    save.mutate(next, {
      onError: () => {
        setPreference(previous);
        toast.error('Could not save your choice. Try again.');
      },
    });
  };
}

/** Switches between light and dark. "System" is picked in My profile. */
export function ThemeToggle({ className = '' }: { className?: string }) {
  const { resolved } = useTheme();
  const choose = useSaveThemePreference();
  const next = resolved === 'dark' ? 'light' : 'dark';
  return (
    <button
      type="button"
      aria-label={`Switch to ${next} mode`}
      data-testid="theme-toggle"
      onClick={() => {
        choose(next);
      }}
      className={`flex h-touch w-touch items-center justify-center rounded-control text-text hover:bg-brand-subtle ${className}`}
    >
      {resolved === 'dark' ? <SunIcon /> : <MoonIcon />}
    </button>
  );
}
