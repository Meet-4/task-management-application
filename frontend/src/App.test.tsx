import { StrictMode } from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';

import { App } from './App';
import { AuthProvider } from './auth/AuthContext';

const authResponse = {
  access_token: 'test-access-token',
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
} as const;

const emptyTaskListResponse = {
  items: [],
  page: 1,
  page_size: 12,
  pages: 0,
  total: 0,
} as const;

const jsonResponse = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), {
    headers: { 'Content-Type': 'application/json' },
    status,
  });

function renderApp(path: string, strict = false) {
  const content = (
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>
  );
  return render(strict ? <StrictMode>{content}</StrictMode> : content);
}

beforeEach(() => {
  // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store API.
  document.cookie = 'task_csrf=; Max-Age=0; path=/';
  localStorage.clear();
  vi.stubGlobal('fetch', vi.fn());
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('App', () => {
  it('redirects an anonymous protected route to sign in', async () => {
    renderApp('/app');

    expect(
      await screen.findByRole('heading', { level: 1, name: /sign in to your workspace/i }),
    ).toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalled();
  });

  it('signs in without persisting the access token in browser storage', async () => {
    const user = userEvent.setup();
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(authResponse))
      .mockResolvedValueOnce(jsonResponse(emptyTaskListResponse));
    renderApp('/login');

    await user.type(await screen.findByLabelText(/email address/i), 'person@example.com');
    await user.type(screen.getByLabelText(/^password$/i), 'correct horse battery staple');
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));

    expect(await screen.findByRole('heading', { level: 1, name: /my tasks/i })).toBeInTheDocument();
    const [url, init] = vi.mocked(fetch).mock.calls[0] ?? [];
    expect(url).toBe('http://127.0.0.1:8000/api/v1/auth/login');
    expect(init).toMatchObject({ credentials: 'include', method: 'POST' });
    expect(localStorage.length).toBe(0);
  });

  it('shows the API conflict message during registration', async () => {
    const user = userEvent.setup();
    vi.mocked(fetch).mockResolvedValueOnce(
      jsonResponse({ detail: 'An account with this email already exists' }, 409),
    );
    renderApp('/register');

    await user.type(await screen.findByLabelText(/display name/i), 'Test User');
    await user.type(screen.getByLabelText(/email address/i), 'person@example.com');
    await user.type(screen.getByLabelText(/^password$/i), 'correct horse battery staple');
    await user.click(screen.getByRole('button', { name: /create account/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'An account with this email already exists',
    );
  });

  it('creates an account and supports password visibility', async () => {
    const user = userEvent.setup();
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(authResponse, 201))
      .mockResolvedValueOnce(jsonResponse(emptyTaskListResponse));
    renderApp('/register');

    await user.type(await screen.findByLabelText(/display name/i), 'Test User');
    await user.type(screen.getByLabelText(/email address/i), 'person@example.com');
    const password = screen.getByLabelText(/^password$/i);
    await user.type(password, 'correct horse battery staple');
    expect(password).toHaveAttribute('type', 'password');
    await user.click(screen.getByRole('button', { name: 'Show' }));
    expect(password).toHaveAttribute('type', 'text');
    await user.click(screen.getByRole('button', { name: /create account/i }));

    expect(await screen.findByRole('heading', { level: 1, name: /my tasks/i })).toBeInTheDocument();
  });

  it('coalesces Strict Mode session restoration into one refresh request', async () => {
    // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store API.
    document.cookie = 'task_csrf=csrf-token; path=/';
    let resolveRefresh: ((response: Response) => void) | undefined;
    vi.mocked(fetch)
      .mockImplementationOnce(
        () =>
          new Promise<Response>((resolve) => {
            resolveRefresh = resolve;
          }),
      )
      .mockResolvedValue(jsonResponse(emptyTaskListResponse));
    renderApp('/app', true);

    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
    await act(async () => {
      resolveRefresh?.(jsonResponse(authResponse));
    });

    expect(await screen.findByRole('heading', { level: 1, name: /my tasks/i })).toBeInTheDocument();
    const [, init] = vi.mocked(fetch).mock.calls[0] ?? [];
    expect(new Headers(init?.headers).get('X-CSRF-Token')).toBe('csrf-token');
  });

  it('sends CSRF proof and returns to login after logout', async () => {
    const user = userEvent.setup();
    // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store API.
    document.cookie = 'task_csrf=logout-proof; path=/';
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(authResponse))
      .mockResolvedValueOnce(jsonResponse(emptyTaskListResponse))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    renderApp('/app');

    await screen.findByRole('heading', { level: 1, name: /my tasks/i });
    await user.click(screen.getByRole('button', { name: /sign out/i }));

    expect(
      await screen.findByRole('heading', { level: 1, name: /sign in to your workspace/i }),
    ).toBeInTheDocument();
    const [url, init] = vi.mocked(fetch).mock.calls[2] ?? [];
    expect(url).toBe('http://127.0.0.1:8000/api/v1/auth/logout');
    expect(new Headers(init?.headers).get('X-CSRF-Token')).toBe('logout-proof');
  });

  it('keeps the authenticated screen available when logout fails', async () => {
    const user = userEvent.setup();
    // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store API.
    document.cookie = 'task_csrf=logout-proof; path=/';
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(authResponse))
      .mockResolvedValueOnce(jsonResponse(emptyTaskListResponse))
      .mockRejectedValueOnce(new TypeError('Failed to fetch'));
    renderApp('/app');

    await screen.findByRole('heading', { level: 1, name: /my tasks/i });
    await user.click(screen.getByRole('button', { name: /sign out/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/unable to reach the server/i);
    expect(screen.getByRole('heading', { name: /my tasks/i })).toBeInTheDocument();
  });

  it('offers retry when session restoration cannot reach the API', async () => {
    const user = userEvent.setup();
    // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store API.
    document.cookie = 'task_csrf=retry-proof; path=/';
    vi.mocked(fetch)
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce(jsonResponse({ detail: 'Invalid or expired session' }, 401));
    renderApp('/app');

    expect(
      await screen.findByRole('heading', { name: /we could not restore your session/i }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /try again/i }));
    expect(
      await screen.findByRole('heading', { name: /sign in to your workspace/i }),
    ).toBeInTheDocument();
  });
});
