import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';

import {
  type AuthSession,
  type ChangePasswordInput,
  type LoginInput,
  type RegisterInput,
  type ResetPasswordInput,
  type User,
  changePassword as changePasswordRequest,
  login as loginRequest,
  logout as logoutRequest,
  logoutAllDevices as logoutAllDevicesRequest,
  refreshSession,
  register as registerRequest,
  resetPassword as resetPasswordRequest,
} from '../api/auth';
import { ApiError, apiRequest } from '../api/http';

type AuthStatus = 'authenticated' | 'anonymous' | 'error' | 'loading';

interface AuthContextValue {
  authNotice: string | null;
  changePassword: (input: ChangePasswordInput) => Promise<void>;
  /** Resolve the current access token, refreshing the session if needed. */
  getAccessToken: () => Promise<string | null>;
  login: (input: LoginInput) => Promise<void>;
  logout: () => Promise<void>;
  logoutAllDevices: () => Promise<void>;
  register: (input: RegisterInput) => Promise<void>;
  resetPassword: (input: ResetPasswordInput) => Promise<void>;
  request: <T>(path: string, init?: RequestInit) => Promise<T>;
  retrySession: () => Promise<void>;
  status: AuthStatus;
  user: User | null;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const withBearer = (init: RequestInit, accessToken: string): RequestInit => {
  const headers = new Headers(init.headers);
  headers.set('Authorization', `Bearer ${accessToken}`);
  return { ...init, headers };
};

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<AuthSession | null>(null);
  const [status, setStatus] = useState<AuthStatus>('loading');
  const [authNotice, setAuthNotice] = useState<string | null>(null);
  const tokenRef = useRef<string | null>(null);
  const generationRef = useRef(0);

  const applySession = useCallback((nextSession: AuthSession | null) => {
    tokenRef.current = nextSession?.accessToken ?? null;
    setSession(nextSession);
    setStatus(nextSession ? 'authenticated' : 'anonymous');
  }, []);

  const getAccessToken = useCallback(async (): Promise<string | null> => {
    let accessToken = tokenRef.current;
    if (!accessToken) {
      const restored = await refreshSession();
      if (!restored) {
        return null;
      }
      applySession(restored);
      accessToken = restored.accessToken;
    }
    return accessToken;
  }, [applySession]);

  const replaceSession = useCallback(
    (nextSession: AuthSession | null) => {
      generationRef.current += 1;
      applySession(nextSession);
    },
    [applySession],
  );

  const restoreSession = useCallback(async () => {
    const generation = generationRef.current;
    setStatus('loading');
    try {
      const restored = await refreshSession();
      if (generation === generationRef.current) {
        applySession(restored);
      }
    } catch {
      if (generation === generationRef.current) {
        setStatus('error');
      }
    }
  }, [applySession]);

  useEffect(() => {
    let active = true;
    const generation = generationRef.current;
    void refreshSession()
      .then((nextSession) => {
        if (active && generation === generationRef.current) {
          applySession(nextSession);
        }
      })
      .catch(() => {
        if (active && generation === generationRef.current) {
          setStatus('error');
        }
      });

    return () => {
      active = false;
    };
  }, [applySession]);

  useEffect(() => {
    if (!session) {
      return;
    }

    let active = true;
    const generation = generationRef.current;
    const refreshAt = Math.max(0, session.expiresAt - Date.now() - 60_000);
    const timer = window.setTimeout(
      () => {
        void refreshSession()
          .then((nextSession) => {
            if (active && generation === generationRef.current) {
              applySession(nextSession);
            }
          })
          .catch(() => {
            // A transient background failure is retried by the next authenticated request.
          });
      },
      Math.min(refreshAt, 2_147_483_647),
    );

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [applySession, session]);

  const login = useCallback(
    async (input: LoginInput) => {
      setAuthNotice(null);
      const nextSession = await loginRequest(input);
      replaceSession(nextSession);
    },
    [replaceSession],
  );

  const register = useCallback(
    async (input: RegisterInput) => {
      setAuthNotice(null);
      const nextSession = await registerRequest(input);
      replaceSession(nextSession);
    },
    [replaceSession],
  );

  const logout = useCallback(async () => {
    await logoutRequest();
    replaceSession(null);
  }, [replaceSession]);

  const request = useCallback(
    async <T,>(path: string, init: RequestInit = {}): Promise<T> => {
      const generation = generationRef.current;
      const ensureCurrentSession = () => {
        if (generation !== generationRef.current) {
          throw new ApiError('Your session has changed. Please try again.', 401);
        }
      };
      let accessToken = tokenRef.current;
      if (!accessToken) {
        const restored = await refreshSession();
        ensureCurrentSession();
        if (!restored) {
          replaceSession(null);
          throw new ApiError('Your session has expired. Please sign in again.', 401);
        }
        applySession(restored);
        accessToken = restored.accessToken;
      }

      try {
        const result = await apiRequest<T>(path, withBearer(init, accessToken));
        ensureCurrentSession();
        return result;
      } catch (error) {
        ensureCurrentSession();
        if (!(error instanceof ApiError) || error.status !== 401) {
          throw error;
        }

        const newerAccessToken = tokenRef.current;
        if (newerAccessToken && newerAccessToken !== accessToken) {
          const result = await apiRequest<T>(path, withBearer(init, newerAccessToken));
          ensureCurrentSession();
          return result;
        }

        const restored = await refreshSession();
        ensureCurrentSession();
        if (!restored) {
          replaceSession(null);
          throw new ApiError('Your session has expired. Please sign in again.', 401);
        }
        applySession(restored);
        const result = await apiRequest<T>(path, withBearer(init, restored.accessToken));
        ensureCurrentSession();
        return result;
      }
    },
    [applySession, replaceSession],
  );

  const changePassword = useCallback(
    async (input: ChangePasswordInput) => {
      await changePasswordRequest(request, input);
      setAuthNotice('Password changed. Sign in again with your new password.');
      replaceSession(null);
    },
    [replaceSession, request],
  );

  const logoutAllDevices = useCallback(async () => {
    await logoutAllDevicesRequest(request);
    setAuthNotice('All sessions were signed out. Sign in again to continue.');
    replaceSession(null);
  }, [replaceSession, request]);

  const resetPassword = useCallback(
    async (input: ResetPasswordInput) => {
      await resetPasswordRequest(input);
      replaceSession(null);
    },
    [replaceSession],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      authNotice,
      changePassword,
      getAccessToken,
      login,
      logout,
      logoutAllDevices,
      register,
      resetPassword,
      request,
      retrySession: restoreSession,
      status,
      user: session?.user ?? null,
    }),
    [
      authNotice,
      changePassword,
      getAccessToken,
      login,
      logout,
      logoutAllDevices,
      register,
      resetPassword,
      request,
      restoreSession,
      session?.user,
      status,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return context;
}
