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
  type LoginInput,
  type RegisterInput,
  type User,
  login as loginRequest,
  logout as logoutRequest,
  refreshSession,
  register as registerRequest,
} from '../api/auth';
import { ApiError, apiRequest } from '../api/http';

type AuthStatus = 'authenticated' | 'anonymous' | 'error' | 'loading';

interface AuthContextValue {
  login: (input: LoginInput) => Promise<void>;
  logout: () => Promise<void>;
  register: (input: RegisterInput) => Promise<void>;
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
  const tokenRef = useRef<string | null>(null);

  const applySession = useCallback((nextSession: AuthSession | null) => {
    tokenRef.current = nextSession?.accessToken ?? null;
    setSession(nextSession);
    setStatus(nextSession ? 'authenticated' : 'anonymous');
  }, []);

  const restoreSession = useCallback(async () => {
    setStatus('loading');
    try {
      applySession(await refreshSession());
    } catch {
      setStatus('error');
    }
  }, [applySession]);

  useEffect(() => {
    let active = true;
    void refreshSession()
      .then((nextSession) => {
        if (active) {
          applySession(nextSession);
        }
      })
      .catch(() => {
        if (active) {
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
    const refreshAt = Math.max(0, session.expiresAt - Date.now() - 60_000);
    const timer = window.setTimeout(
      () => {
        void refreshSession()
          .then((nextSession) => {
            if (active) {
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
      applySession(await loginRequest(input));
    },
    [applySession],
  );

  const register = useCallback(
    async (input: RegisterInput) => {
      applySession(await registerRequest(input));
    },
    [applySession],
  );

  const logout = useCallback(async () => {
    await logoutRequest();
    applySession(null);
  }, [applySession]);

  const request = useCallback(
    async <T,>(path: string, init: RequestInit = {}): Promise<T> => {
      let accessToken = tokenRef.current;
      if (!accessToken) {
        const restored = await refreshSession();
        if (!restored) {
          applySession(null);
          throw new ApiError('Your session has expired. Please sign in again.', 401);
        }
        applySession(restored);
        accessToken = restored.accessToken;
      }

      try {
        return await apiRequest<T>(path, withBearer(init, accessToken));
      } catch (error) {
        if (!(error instanceof ApiError) || error.status !== 401) {
          throw error;
        }

        const newerAccessToken = tokenRef.current;
        if (newerAccessToken && newerAccessToken !== accessToken) {
          return apiRequest<T>(path, withBearer(init, newerAccessToken));
        }

        const restored = await refreshSession();
        if (!restored) {
          applySession(null);
          throw new ApiError('Your session has expired. Please sign in again.', 401);
        }
        applySession(restored);
        return apiRequest<T>(path, withBearer(init, restored.accessToken));
      }
    },
    [applySession],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      login,
      logout,
      register,
      request,
      retrySession: restoreSession,
      status,
      user: session?.user ?? null,
    }),
    [login, logout, register, request, restoreSession, session?.user, status],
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
