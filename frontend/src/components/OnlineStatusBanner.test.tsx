import { act, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { OnlineStatusBanner } from './OnlineStatusBanner';

function setNavigatorOnline(online: boolean) {
  Object.defineProperty(window.navigator, 'onLine', {
    configurable: true,
    value: online,
  });
}

function fireConnectionEvent(type: 'offline' | 'online') {
  window.dispatchEvent(new window.Event(type));
}

function goOffline() {
  setNavigatorOnline(false);
  fireConnectionEvent('offline');
}

function goOnline() {
  setNavigatorOnline(true);
  fireConnectionEvent('online');
}

beforeEach(() => {
  setNavigatorOnline(true);
});

afterEach(() => {
  Reflect.deleteProperty(window.navigator, 'onLine');
});

describe('OnlineStatusBanner', () => {
  it('stays hidden while the browser is online', () => {
    render(<OnlineStatusBanner />);

    expect(screen.queryByRole('status')).toBeNull();
  });

  it('appears with a polite live announcement when the browser goes offline', async () => {
    render(<OnlineStatusBanner />);

    act(() => goOffline());

    const banner = await screen.findByRole('status');
    expect(banner).toHaveAttribute('aria-live', 'polite');
    expect(banner).toHaveTextContent(/you're offline/i);
  });

  it('appears immediately when mounted while already offline', async () => {
    setNavigatorOnline(false);

    render(<OnlineStatusBanner />);

    const banner = await screen.findByRole('status');
    expect(banner).toHaveTextContent(/you're offline/i);
  });

  it('announces reconnecting, refetches the task list, then hides', async () => {
    let resolveReconnect: (() => void) | undefined;
    const onReconnect = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          resolveReconnect = resolve;
        }),
    );

    render(<OnlineStatusBanner onReconnect={onReconnect} />);
    act(() => goOffline());
    expect(await screen.findByRole('status')).toHaveTextContent(/you're offline/i);

    act(() => goOnline());

    expect(await screen.findByText(/refreshing your tasks/i)).toBeInTheDocument();
    expect(onReconnect).toHaveBeenCalledTimes(1);

    act(() => resolveReconnect?.());
    await waitFor(() => expect(screen.queryByRole('status')).toBeNull());
  });

  it('hides again even when the refetch fails', async () => {
    const onReconnect = vi.fn().mockRejectedValueOnce(new Error('boom'));

    render(<OnlineStatusBanner onReconnect={onReconnect} />);
    act(() => goOffline());
    expect(await screen.findByRole('status')).toHaveTextContent(/you're offline/i);

    await act(async () => goOnline());

    expect(onReconnect).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(screen.queryByRole('status')).toBeNull());
  });

  it('keeps showing the offline state when connectivity drops again mid-refetch', async () => {
    let resolveReconnect: (() => void) | undefined;
    const onReconnect = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          resolveReconnect = resolve;
        }),
    );

    render(<OnlineStatusBanner onReconnect={onReconnect} />);
    act(() => goOffline());
    act(() => goOnline());
    expect(await screen.findByText(/refreshing your tasks/i)).toBeInTheDocument();

    act(() => goOffline());

    const banner = await screen.findByRole('status');
    expect(banner).toHaveTextContent(/you're offline/i);

    act(() => resolveReconnect?.());
    expect(screen.getByRole('status')).toHaveTextContent(/you're offline/i);
  });
});
