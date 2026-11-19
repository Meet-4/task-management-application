import { readCookie } from './auth';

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
