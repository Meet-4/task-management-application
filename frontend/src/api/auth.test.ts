import {
  changePassword,
  forgotPassword,
  login,
  logoutAllDevices,
  readCookie,
  register,
  resetPassword,
} from './auth';

const authResponse = {
  access_token: 'access-token',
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
};

const jsonResponse = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), {
    headers: { 'Content-Type': 'application/json' },
    status,
  });

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn());
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('readCookie', () => {
  it('returns the decoded value for an exact cookie name', () => {
    expect(readCookie('task_csrf', 'theme=dark; task_csrf=signed%2Evalue; other=1')).toBe(
      'signed.value',
    );
  });

  it('does not match cookie-name prefixes', () => {
    expect(readCookie('task_csrf', 'my_task_csrf=wrong; theme=dark')).toBeNull();
  });

  it('rejects malformed percent encoding', () => {
    expect(readCookie('task_csrf', 'task_csrf=%E0%A4%A')).toBeNull();
  });
});

describe('authentication API', () => {
  it('maps login and registration payloads to in-memory sessions', async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse(authResponse))
      .mockResolvedValueOnce(jsonResponse(authResponse, 201));

    await expect(
      login({ email: 'person@example.com', password: 'correct horse battery staple' }),
    ).resolves.toMatchObject({
      accessToken: 'access-token',
      user: { displayName: 'Test User', email: 'person@example.com' },
    });
    await expect(
      register({
        displayName: 'Test User',
        email: 'person@example.com',
        password: 'correct horse battery staple',
      }),
    ).resolves.toMatchObject({ accessToken: 'access-token' });

    expect(vi.mocked(fetch).mock.calls[0]?.[0]).toBe('http://127.0.0.1:8000/api/v1/auth/login');
    expect(JSON.parse(String(vi.mocked(fetch).mock.calls[0]?.[1]?.body))).toEqual({
      email: 'person@example.com',
      password: 'correct horse battery staple',
    });
    expect(JSON.parse(String(vi.mocked(fetch).mock.calls[1]?.[1]?.body))).toEqual({
      display_name: 'Test User',
      email: 'person@example.com',
      password: 'correct horse battery staple',
    });
  });

  it('uses exact forgot and reset password contracts', async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(new Response(null, { status: 202 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    await forgotPassword({ email: 'person@example.com' });
    await resetPassword({
      newPassword: 'a new correct horse battery staple',
      token: 'opaque-reset-token',
    });

    const [forgotUrl, forgotInit] = vi.mocked(fetch).mock.calls[0] ?? [];
    expect(forgotUrl).toBe('http://127.0.0.1:8000/api/v1/auth/password/forgot');
    expect(forgotInit?.method).toBe('POST');
    expect(JSON.parse(String(forgotInit?.body))).toEqual({ email: 'person@example.com' });

    const [resetUrl, resetInit] = vi.mocked(fetch).mock.calls[1] ?? [];
    expect(resetUrl).toBe('http://127.0.0.1:8000/api/v1/auth/password/reset');
    expect(resetInit?.method).toBe('POST');
    expect(JSON.parse(String(resetInit?.body))).toEqual({
      new_password: 'a new correct horse battery staple',
      token: 'opaque-reset-token',
    });
  });

  it('delegates authenticated security operations to the bearer request function', async () => {
    const request = vi.fn().mockResolvedValue(null);

    await changePassword(request, {
      currentPassword: 'correct horse battery staple',
      newPassword: 'a different horse battery staple',
    });
    await logoutAllDevices(request);

    expect(request).toHaveBeenNthCalledWith(1, '/auth/password/change', {
      body: JSON.stringify({
        current_password: 'correct horse battery staple',
        new_password: 'a different horse battery staple',
      }),
      method: 'POST',
    });
    expect(request).toHaveBeenNthCalledWith(2, '/auth/logout-all', { method: 'POST' });
  });
});
