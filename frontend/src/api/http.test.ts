import { ApiError, apiRequest, errorMessage, parseRetryAfter } from './http';

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn());
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('apiRequest', () => {
  it('sends JSON requests with credentials and returns the payload', async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response(JSON.stringify({ ok: true }), {
        headers: { 'Content-Type': 'application/json' },
      }),
    );

    await expect(
      apiRequest<{ ok: boolean }>('/example', {
        body: JSON.stringify({ value: 1 }),
        method: 'POST',
      }),
    ).resolves.toEqual({ ok: true });
    const [, init] = vi.mocked(fetch).mock.calls[0] ?? [];
    expect(init).toMatchObject({ cache: 'no-store', credentials: 'include', method: 'POST' });
    expect(new Headers(init?.headers).get('Content-Type')).toBe('application/json');
  });

  it('returns null for a successful no-content response', async () => {
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 204 }));
    await expect(apiRequest<null>('/empty')).resolves.toBeNull();
  });

  it('uses FastAPI detail strings for errors', async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: 'Invalid credentials' }), {
        headers: { 'Content-Type': 'application/json' },
        status: 401,
      }),
    );

    await expect(apiRequest('/private')).rejects.toMatchObject({
      message: 'Invalid credentials',
      status: 401,
    });
  });

  it('exposes bounded Retry-After metadata on API errors', async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: 'Too many attempts' }), {
        headers: { 'Content-Type': 'application/json', 'Retry-After': '99999' },
        status: 429,
      }),
    );

    await expect(apiRequest('/auth/login')).rejects.toMatchObject({
      message: 'Too many attempts',
      retryAfterSeconds: 3_600,
      status: 429,
    });
  });

  it('uses validation issue messages and handles malformed JSON', async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: [{ msg: 'Field is required' }] }), {
          headers: { 'Content-Type': 'application/json' },
          status: 422,
        }),
      )
      .mockResolvedValueOnce(
        new Response('{', {
          headers: { 'Content-Type': 'application/json' },
          status: 500,
        }),
      );

    await expect(apiRequest('/validation')).rejects.toThrow('Field is required');
    await expect(apiRequest('/broken')).rejects.toThrow('Request failed with status 500');
  });

  it('returns plain text and preserves caller-provided content types', async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response('accepted', { headers: { 'Content-Type': 'text/plain' } }),
    );
    const data = new FormData();
    data.set('name', 'value');

    await expect(apiRequest<string>('/upload', { body: data, method: 'POST' })).resolves.toBe(
      'accepted',
    );
    const [, init] = vi.mocked(fetch).mock.calls[0] ?? [];
    expect(new Headers(init?.headers).has('Content-Type')).toBe(false);
  });
});

describe('parseRetryAfter', () => {
  it('accepts delta seconds and HTTP dates while rejecting invalid or elapsed values', () => {
    const now = Date.parse('2026-11-23T10:00:00Z');

    expect(parseRetryAfter('42', now)).toBe(42);
    expect(parseRetryAfter('Sun, 23 Nov 2026 10:00:03 GMT', now)).toBe(3);
    expect(parseRetryAfter('0', now)).toBeNull();
    expect(parseRetryAfter('Sun, 23 Nov 2026 09:59:59 GMT', now)).toBeNull();
    expect(parseRetryAfter('not-a-date', now)).toBeNull();
    expect(parseRetryAfter(null, now)).toBeNull();
  });
});

describe('errorMessage', () => {
  it('formats API, network, ordinary, and unknown errors', () => {
    expect(errorMessage(new ApiError('Conflict', 409), 'fallback')).toBe('Conflict');
    expect(errorMessage(new TypeError('Failed to fetch'), 'fallback')).toMatch(/unable to reach/i);
    expect(errorMessage(new Error('Specific'), 'fallback')).toBe('Specific');
    expect(errorMessage(null, 'fallback')).toBe('fallback');
  });
});
