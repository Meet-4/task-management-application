import { useState } from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { AuthProvider, useAuth } from './AuthContext';

const authResponse = (accessToken: string) => ({
  access_token: accessToken,
  expires_in: 900,
  token_type: 'bearer',
  user: {
    id: 'b8f3aa77-7df3-4f06-b848-facd5a7f8898',
    email: 'person@example.com',
    display_name: 'Test User',
    is_active: true,
    created_at: '2026-11-19T10:00:00Z',
    updated_at: '2026-11-19T10:00:00Z',
  },
});

const jsonResponse = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), {
    headers: { 'Content-Type': 'application/json' },
    status,
  });

function RequestProbe() {
  const { request, status, user } = useAuth();
  const [result, setResult] = useState('idle');

  const load = async () => {
    try {
      const response = await request<{ value: string }>('/tasks');
      setResult(response.value);
    } catch (error) {
      setResult(error instanceof Error ? error.message : 'unknown error');
    }
  };

  return (
    <div>
      <span>{status}</span>
      <span>{user?.email ?? 'no user'}</span>
      <span>{result}</span>
      <button onClick={() => void load()} type="button">
        Load tasks
      </button>
    </div>
  );
}

function SecurityProbe() {
  const { changePassword, logoutAllDevices, request, status, user } = useAuth();
  const [result, setResult] = useState('idle');

  const change = async () => {
    try {
      await changePassword({
        currentPassword: 'correct horse battery staple',
        newPassword: 'a different horse battery staple',
      });
      setResult('changed');
    } catch (error) {
      setResult(error instanceof Error ? error.message : 'unknown error');
    }
  };

  const revoke = async () => {
    try {
      await logoutAllDevices();
      setResult('revoked');
    } catch (error) {
      setResult(error instanceof Error ? error.message : 'unknown error');
    }
  };

  const load = async () => {
    try {
      await request('/tasks');
      setResult('loaded');
    } catch (error) {
      setResult(error instanceof Error ? error.message : 'unknown error');
    }
  };

  return (
    <div>
      <span>{status}</span>
      <span>{user?.email ?? 'no user'}</span>
      <span>{result}</span>
      <button onClick={() => void change()} type="button">
        Change password
      </button>
      <button onClick={() => void revoke()} type="button">
        Revoke devices
      </button>
      <button onClick={() => void load()} type="button">
        Load tasks
      </button>
    </div>
  );
}

beforeEach(() => {
  // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store API.
  document.cookie = 'task_csrf=; Max-Age=0; path=/';
  vi.stubGlobal('fetch', vi.fn());
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('AuthProvider authenticated requests', () => {
  it('adds the in-memory bearer token to authenticated requests', async () => {
    const user = userEvent.setup();
    // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store API.
    document.cookie = 'task_csrf=proof; path=/';
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(authResponse('access-one')))
      .mockResolvedValueOnce(jsonResponse({ value: 'loaded' }));
    render(
      <AuthProvider>
        <RequestProbe />
      </AuthProvider>,
    );

    expect(await screen.findByText('person@example.com')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /load tasks/i }));
    expect(await screen.findByText('loaded')).toBeInTheDocument();
    const [, init] = vi.mocked(fetch).mock.calls[1] ?? [];
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer access-one');
  });

  it('refreshes once and retries an authenticated request after 401', async () => {
    const user = userEvent.setup();
    // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store API.
    document.cookie = 'task_csrf=proof; path=/';
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(authResponse('access-one')))
      .mockResolvedValueOnce(jsonResponse({ detail: 'Invalid or expired session' }, 401))
      .mockResolvedValueOnce(jsonResponse(authResponse('access-two')))
      .mockResolvedValueOnce(jsonResponse({ value: 'retried' }));
    render(
      <AuthProvider>
        <RequestProbe />
      </AuthProvider>,
    );

    expect(await screen.findByText('person@example.com')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /load tasks/i }));
    expect(await screen.findByText('retried')).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledTimes(4);
    const [, init] = vi.mocked(fetch).mock.calls[3] ?? [];
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer access-two');
  });

  it('reports an expired session when no refresh credential exists', async () => {
    const user = userEvent.setup();
    render(
      <AuthProvider>
        <RequestProbe />
      </AuthProvider>,
    );

    expect(await screen.findByText('anonymous')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /load tasks/i }));
    expect(await screen.findByText(/your session has expired/i)).toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalled();
  });

  it('reuses a newer token when an older concurrent request returns 401 late', async () => {
    const user = userEvent.setup();
    // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store API.
    document.cookie = 'task_csrf=proof; path=/';
    let resolveFirstRequest: ((response: Response) => void) | undefined;
    let resolveSecondRequest: ((response: Response) => void) | undefined;
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(authResponse('access-one')))
      .mockImplementationOnce(
        () =>
          new Promise<Response>((resolve) => {
            resolveFirstRequest = resolve;
          }),
      )
      .mockImplementationOnce(
        () =>
          new Promise<Response>((resolve) => {
            resolveSecondRequest = resolve;
          }),
      )
      .mockResolvedValueOnce(jsonResponse(authResponse('access-two')))
      .mockResolvedValueOnce(jsonResponse({ value: 'second finished' }))
      .mockResolvedValueOnce(jsonResponse({ value: 'first finished' }));
    render(
      <AuthProvider>
        <RequestProbe />
      </AuthProvider>,
    );

    expect(await screen.findByText('person@example.com')).toBeInTheDocument();
    const button = screen.getByRole('button', { name: /load tasks/i });
    await user.click(button);
    await user.click(button);
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(3));

    await act(async () => {
      resolveSecondRequest?.(jsonResponse({ detail: 'expired' }, 401));
    });
    expect(await screen.findByText('second finished')).toBeInTheDocument();

    await act(async () => {
      resolveFirstRequest?.(jsonResponse({ detail: 'expired' }, 401));
    });
    expect(await screen.findByText('first finished')).toBeInTheDocument();
    const refreshCalls = vi
      .mocked(fetch)
      .mock.calls.filter(([url]) => String(url).endsWith('/auth/refresh'));
    expect(refreshCalls).toHaveLength(2);
  });

  it('clears the in-memory session only after a successful password change', async () => {
    const user = userEvent.setup();
    // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store API.
    document.cookie = 'task_csrf=proof; path=/';
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(authResponse('access-one')))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    render(
      <AuthProvider>
        <SecurityProbe />
      </AuthProvider>,
    );

    expect(await screen.findByText('person@example.com')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /change password/i }));

    expect(await screen.findByText('changed')).toBeInTheDocument();
    expect(screen.getByText('anonymous')).toBeInTheDocument();
    expect(screen.getByText('no user')).toBeInTheDocument();
    const [url, init] = vi.mocked(fetch).mock.calls[1] ?? [];
    expect(url).toBe('http://127.0.0.1:8000/api/v1/auth/password/change');
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer access-one');
  });

  it('retains the authenticated session when logout-all fails', async () => {
    const user = userEvent.setup();
    // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store API.
    document.cookie = 'task_csrf=proof; path=/';
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(authResponse('access-one')))
      .mockResolvedValueOnce(jsonResponse({ detail: 'Unable to revoke sessions' }, 500));
    render(
      <AuthProvider>
        <SecurityProbe />
      </AuthProvider>,
    );

    expect(await screen.findByText('person@example.com')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /revoke devices/i }));

    expect(await screen.findByText('Unable to revoke sessions')).toBeInTheDocument();
    expect(screen.getByText('authenticated')).toBeInTheDocument();
    expect(screen.getByText('person@example.com')).toBeInTheDocument();
  });

  it.each(['Change password', 'Revoke devices'])(
    'ignores a delayed refresh after %s clears the session',
    async (action) => {
      const user = userEvent.setup();
      // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store API.
      document.cookie = 'task_csrf=proof; path=/';
      let resolveRefresh: ((response: Response) => void) | undefined;
      vi.mocked(fetch)
        .mockResolvedValueOnce(jsonResponse(authResponse('access-one')))
        .mockResolvedValueOnce(jsonResponse({ detail: 'expired' }, 401))
        .mockImplementationOnce(
          () =>
            new Promise<Response>((resolve) => {
              resolveRefresh = resolve;
            }),
        )
        .mockResolvedValueOnce(new Response(null, { status: 204 }));
      render(
        <AuthProvider>
          <SecurityProbe />
        </AuthProvider>,
      );

      await screen.findByText('person@example.com');
      await user.click(screen.getByRole('button', { name: 'Load tasks' }));
      await waitFor(() => expect(fetch).toHaveBeenCalledTimes(3));
      await user.click(screen.getByRole('button', { name: action }));
      await screen.findByText('anonymous');

      await act(async () => {
        resolveRefresh?.(jsonResponse(authResponse('late-access-token')));
      });

      expect(await screen.findByText(/your session has changed/i)).toBeInTheDocument();
      expect(screen.getByText('anonymous')).toBeInTheDocument();
      expect(screen.getByText('no user')).toBeInTheDocument();
      expect(fetch).toHaveBeenCalledTimes(4);
    },
  );
});
