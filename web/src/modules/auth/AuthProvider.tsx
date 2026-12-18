import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useTheme } from '@/app/ThemeProvider';
import { apiRequest, refreshSession, setActiveCompanyId } from '@/lib/api/client';
import { endpoints } from '@/lib/api/endpoints';
import type { CurrentUser } from '@/lib/api/models';
import { onSessionEnded, tokenStore } from '@/lib/api/tokenStore';
import { authApi } from './authApi';
import { setChallenge } from './challenge';

type Status = 'loading' | 'anonymous' | 'authenticated';

export interface ActiveCompany {
  id: string;
  name: string;
}

interface AuthContextValue {
  status: Status;
  user: CurrentUser | null;
  /** True after a refresh failed mid-session: sign-in shows "Your session has ended." */
  sessionEnded: boolean;
  /** Company whose screens are shown: the user's own, or a Group Admin's choice. */
  activeCompany: ActiveCompany | null;
  setActiveCompany: (company: ActiveCompany | null) => void;
  completeSignIn: (accessToken: string) => Promise<void>;
  signOut: () => Promise<void>;
  reloadUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);
const ACTIVE_COMPANY_KEY = 'insureit.activeCompany';

function readSavedCompany(): ActiveCompany | null {
  try {
    const raw = window.sessionStorage.getItem(ACTIVE_COMPANY_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<ActiveCompany>;
    return typeof parsed.id === 'string' && typeof parsed.name === 'string'
      ? { id: parsed.id, name: parsed.name }
      : null;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const { setPreference } = useTheme();
  const [status, setStatus] = useState<Status>('loading');
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [sessionEnded, setSessionEnded] = useState(false);
  const [chosen, setChosen] = useState<ActiveCompany | null>(readSavedCompany);

  const loadUser = useCallback(async () => {
    const me = await apiRequest<CurrentUser>(endpoints.me);
    setUser(me);
    setStatus('authenticated');
    setSessionEnded(false);
    setPreference(me.theme_preference);
  }, [setPreference]);

  useEffect(() => {
    const run = { cancelled: false, isCancelled: () => run.cancelled };
    void (async () => {
      const token = await refreshSession();
      if (run.cancelled) return;
      if (!token) {
        setStatus('anonymous');
        return;
      }
      try {
        await loadUser();
      } catch {
        if (!run.isCancelled()) setStatus('anonymous');
      }
    })();
    return () => {
      run.cancelled = true;
    };
  }, [loadUser]);

  useEffect(
    () =>
      onSessionEnded(() => {
        setUser(null);
        setStatus('anonymous');
        setSessionEnded(true);
        queryClient.clear();
      }),
    [queryClient],
  );

  const activeCompany: ActiveCompany | null =
    user?.tier === 'company' && user.company
      ? { id: user.company.id, name: user.company.name }
      : user?.tier === 'group'
        ? chosen
        : null;

  useEffect(() => {
    // Company users are pinned to their own company by the server; only a Group Admin chooses.
    setActiveCompanyId(user?.tier === 'group' ? (chosen?.id ?? null) : null);
  }, [user?.tier, chosen]);

  const setActiveCompany = useCallback(
    (company: ActiveCompany | null) => {
      setChosen(company);
      try {
        if (company) window.sessionStorage.setItem(ACTIVE_COMPANY_KEY, JSON.stringify(company));
        else window.sessionStorage.removeItem(ACTIVE_COMPANY_KEY);
      } catch {
        /* storage blocked: the choice lasts until reload */
      }
      setActiveCompanyId(company?.id ?? null);
      // Cached data belongs to the previous company.
      queryClient.clear();
    },
    [queryClient],
  );

  const completeSignIn = useCallback(
    async (accessToken: string) => {
      tokenStore.set(accessToken);
      setChallenge(null);
      await loadUser();
    },
    [loadUser],
  );

  const signOut = useCallback(async () => {
    try {
      await authApi.signOut();
    } catch {
      /* the session is dropped locally either way */
    }
    tokenStore.set(null);
    setChallenge(null);
    setUser(null);
    setStatus('anonymous');
    setSessionEnded(false);
    setChosen(null);
    try {
      window.sessionStorage.removeItem(ACTIVE_COMPANY_KEY);
    } catch {
      /* nothing stored */
    }
    queryClient.clear();
  }, [queryClient]);

  const value = useMemo(
    () => ({
      status,
      user,
      sessionEnded,
      activeCompany,
      setActiveCompany,
      completeSignIn,
      signOut,
      reloadUser: loadUser,
    }),
    // activeCompany is derived from user and chosen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [status, user, sessionEnded, chosen, setActiveCompany, completeSignIn, signOut, loadUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
