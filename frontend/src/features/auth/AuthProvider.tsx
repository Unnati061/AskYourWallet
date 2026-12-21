import * as React from "react";

import { fetchCurrentUser } from "@/features/auth/api";
import { AuthContext, type AuthContextValue } from "@/features/auth/auth-context";
import { clearToken, getToken, setToken, setUnauthorizedHandler, errorMessage } from "@/lib/api";
import {statusOf} from '@/lib/startup';
import type { TokenResponse, User } from "@/lib/types";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = React.useState<User | null>(null);
  const [initialising, setInitialising] = React.useState(Boolean(getToken()));
  const [sessionError, setSessionError] = React.useState<string | null>(null);
  const [attempt, setAttempt] = React.useState(0);
  const retrySession = React.useCallback(() => {setSessionError(null); setInitialising(true); setAttempt(value => value + 1);}, []);

  const signOut = React.useCallback(() => {
    clearToken();
    setUser(null);
    setSessionError(null); setInitialising(false);
  }, []);

  const signIn = React.useCallback((payload: TokenResponse) => {
    setToken(payload.access_token);
    setUser(payload.user);
    setSessionError(null); setInitialising(false);
  }, []);

  const refresh = React.useCallback(async () => {
    if (!getToken()) return;
    const me = await fetchCurrentUser();
    setUser(me);
  }, []);

  // Only a 401 rejecting the current session token drops authentication.
  // Connectivity failures and unrelated credential checks never do.
  React.useEffect(() => {
    setUnauthorizedHandler(() => setUser(null));
    return () => setUnauthorizedHandler(null);
  }, []);

  // Restore the session on a hard refresh.
  React.useEffect(() => {
    const storedToken = getToken();
    if (!storedToken) {
      setInitialising(false);
      return;
    }

    let cancelled = false;
    const controller = new AbortController();
    fetchCurrentUser(controller.signal)
      .then((me) => {
        if (!cancelled && getToken() === storedToken) {setUser(me); setSessionError(null);}
      })
      .catch((error) => {
        if (cancelled) return;
        if (statusOf(error) === 401) {
          // The interceptor clears only the token used by this request.
          if (!getToken() || getToken() === storedToken) {clearToken(); setUser(null); setSessionError(null);}
        } else if (getToken() === storedToken) {
          // A sleeping/unreachable server says nothing about token validity.
          setSessionError(errorMessage(error, 'Cannot restore the session right now. Please try again.'));
        }
      })
      .finally(() => {
        if (!cancelled) setInitialising(false);
      });

    return () => {
      cancelled = true; controller.abort();
    };
  }, [attempt]);

  const value = React.useMemo<AuthContextValue>(
    () => ({ user, initialising, sessionError, retrySession, signIn, signOut, refresh }),
    [user, initialising, sessionError, retrySession, signIn, signOut, refresh],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
