import { ApiError, apiRequest } from './http';

const CSRF_COOKIE_NAME = 'task_csrf';

export interface User {
  id: string;
  email: string;
  displayName: string;
  isActive: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface AuthSession {
  accessToken: string;
  expiresAt: number;
  user: User;
}

export interface LoginInput {
  email: string;
  password: string;
}

export interface RegisterInput extends LoginInput {
  displayName: string;
}

export interface ChangePasswordInput {
  currentPassword: string;
  newPassword: string;
}

export interface ForgotPasswordInput {
  email: string;
}

export interface ResetPasswordInput {
  newPassword: string;
  token: string;
}

export type AuthenticatedRequest = <T>(path: string, init?: RequestInit) => Promise<T>;

interface AuthResponse {
  access_token: string;
  expires_in: number;
  user: {
    id: string;
    email: string;
    display_name: string;
    is_active: boolean;
    created_at: string;
    updated_at: string;
  };
}

const toSession = (response: AuthResponse): AuthSession => ({
  accessToken: response.access_token,
  expiresAt: Date.now() + response.expires_in * 1000,
  user: {
    id: response.user.id,
    email: response.user.email,
    displayName: response.user.display_name,
    isActive: response.user.is_active,
    createdAt: response.user.created_at,
    updatedAt: response.user.updated_at,
  },
});

export function readCookie(name: string, cookieSource?: string): string | null {
  const source = cookieSource ?? (typeof document === 'undefined' ? '' : document.cookie);
  const prefix = `${encodeURIComponent(name)}=`;
  const match = source
    .split(';')
    .map((item) => item.trim())
    .find((item) => item.startsWith(prefix));

  if (!match) {
    return null;
  }

  try {
    return decodeURIComponent(match.slice(prefix.length));
  } catch {
    return null;
  }
}

export async function login(input: LoginInput): Promise<AuthSession> {
  const response = await apiRequest<AuthResponse>('/auth/login', {
    body: JSON.stringify({ email: input.email, password: input.password }),
    method: 'POST',
  });
  return toSession(response);
}

export async function register(input: RegisterInput): Promise<AuthSession> {
  const response = await apiRequest<AuthResponse>('/auth/register', {
    body: JSON.stringify({
      display_name: input.displayName,
      email: input.email,
      password: input.password,
    }),
    method: 'POST',
  });
  return toSession(response);
}

export async function forgotPassword(input: ForgotPasswordInput): Promise<void> {
  await apiRequest<unknown>('/auth/password/forgot', {
    body: JSON.stringify({ email: input.email }),
    method: 'POST',
  });
}

export async function resetPassword(input: ResetPasswordInput): Promise<void> {
  await apiRequest<unknown>('/auth/password/reset', {
    body: JSON.stringify({ new_password: input.newPassword, token: input.token }),
    method: 'POST',
  });
}

export async function changePassword(
  request: AuthenticatedRequest,
  input: ChangePasswordInput,
): Promise<void> {
  await request<unknown>('/auth/password/change', {
    body: JSON.stringify({
      current_password: input.currentPassword,
      new_password: input.newPassword,
    }),
    method: 'POST',
  });
}

export async function logoutAllDevices(request: AuthenticatedRequest): Promise<void> {
  await request<unknown>('/auth/logout-all', { method: 'POST' });
}

let refreshInFlight: Promise<AuthSession | null> | null = null;

export function refreshSession(): Promise<AuthSession | null> {
  if (refreshInFlight) {
    return refreshInFlight;
  }

  const csrfToken = readCookie(CSRF_COOKIE_NAME);
  if (!csrfToken) {
    return Promise.resolve(null);
  }

  refreshInFlight = apiRequest<AuthResponse>('/auth/refresh', {
    headers: { 'X-CSRF-Token': csrfToken },
    method: 'POST',
  })
    .then(toSession)
    .catch((error: unknown) => {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        return null;
      }
      throw error;
    })
    .finally(() => {
      refreshInFlight = null;
    });

  return refreshInFlight;
}

export async function logout(): Promise<void> {
  const csrfToken = readCookie(CSRF_COOKIE_NAME);
  await apiRequest<null>('/auth/logout', {
    ...(csrfToken ? { headers: { 'X-CSRF-Token': csrfToken } } : {}),
    method: 'POST',
  });
}
