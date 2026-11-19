import { parseApiBaseUrl } from './env';

describe('parseApiBaseUrl', () => {
  it('accepts root-relative and HTTP(S) API URLs', () => {
    expect(parseApiBaseUrl('/api/v1/')).toBe('/api/v1');
    expect(parseApiBaseUrl('/')).toBe('/');
    expect(parseApiBaseUrl(' https://example.com/api/ ')).toBe('https://example.com/api');
  });

  it.each([undefined, '', '   ', 'ftp://example.com/api', '//example.com/api', 'not a url'])(
    'rejects invalid value %p',
    (value) => {
      expect(() => parseApiBaseUrl(value)).toThrow(/VITE_API_BASE_URL/);
    },
  );
});
