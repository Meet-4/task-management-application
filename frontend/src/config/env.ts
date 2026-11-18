const trimTrailingSlashes = (value: string): string =>
  value === '/' ? value : value.replace(/\/+$/, '');

export const parseApiBaseUrl = (value: unknown): string => {
  if (typeof value !== 'string' || value.trim().length === 0) {
    throw new Error('VITE_API_BASE_URL is required. Copy .env.example to .env.local.');
  }

  const candidate = value.trim();

  if (candidate.startsWith('/') && !candidate.startsWith('//')) {
    return trimTrailingSlashes(candidate);
  }

  let url: URL;
  try {
    url = new URL(candidate);
  } catch {
    throw new Error('VITE_API_BASE_URL must be an absolute HTTP(S) URL or a root-relative path.');
  }

  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    throw new Error('VITE_API_BASE_URL must use HTTP or HTTPS.');
  }

  return trimTrailingSlashes(url.toString());
};

export const env = Object.freeze({
  apiBaseUrl: parseApiBaseUrl(import.meta.env.VITE_API_BASE_URL),
});
