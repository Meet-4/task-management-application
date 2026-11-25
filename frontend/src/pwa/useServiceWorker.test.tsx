import { render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useServiceWorker } from './useServiceWorker';

function Probe() {
  useServiceWorker();
  return null;
}

const registerMock = vi.fn();

function installServiceWorkerApi() {
  Object.defineProperty(window.navigator, 'serviceWorker', {
    configurable: true,
    value: { register: registerMock },
  });
}

function removeServiceWorkerApi() {
  Reflect.deleteProperty(window.navigator, 'serviceWorker');
}

const originalConsoleWarn = console.warn;

beforeEach(() => {
  vi.stubEnv('PROD', true);
});

afterEach(() => {
  vi.unstubAllEnvs();
  removeServiceWorkerApi();
  registerMock.mockReset();
  console.warn = originalConsoleWarn;
});

describe('useServiceWorker', () => {
  it('registers the service worker at root scope in production', async () => {
    installServiceWorkerApi();

    render(<Probe />);

    await vi.waitFor(() => {
      expect(registerMock).toHaveBeenCalledWith('/sw.js', { scope: '/' });
    });
  });

  it('never registers outside production builds', async () => {
    vi.stubEnv('PROD', false);
    installServiceWorkerApi();

    render(<Probe />);

    expect(registerMock).not.toHaveBeenCalled();
  });

  it('skips registration when the browser lacks service worker support', () => {
    removeServiceWorkerApi();

    render(<Probe />);

    expect(registerMock).not.toHaveBeenCalled();
  });

  it('warns instead of throwing when registration fails', async () => {
    installServiceWorkerApi();
    registerMock.mockRejectedValueOnce(new Error('insecure context'));
    const warn = vi.fn();
    console.warn = warn;

    render(<Probe />);

    await vi.waitFor(() => {
      expect(warn).toHaveBeenCalledWith(
        'TaskFlow service worker registration failed.',
        expect.any(Error),
      );
    });
  });
});
