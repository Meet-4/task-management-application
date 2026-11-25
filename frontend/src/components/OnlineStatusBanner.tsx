import { useEffect, useRef, useState } from 'react';

type ConnectionState = 'offline' | 'reconnecting';

interface OnlineStatusBannerProps {
  /**
   * Invoked once the browser reports connectivity again. Wire this to the
   * task list reload pattern so the dashboard refetches current data.
   */
  onReconnect?: () => void | Promise<void>;
}

/**
 * Fixed, politely announced banner that appears when the browser goes
 * offline, switches to a reconnecting state when connectivity returns, and
 * then triggers a refetch before hiding again.
 */
export function OnlineStatusBanner({ onReconnect }: OnlineStatusBannerProps) {
  const [connection, setConnection] = useState<ConnectionState | null>(() =>
    navigator.onLine ? null : 'offline',
  );
  const onReconnectRef = useRef(onReconnect);

  useEffect(() => {
    onReconnectRef.current = onReconnect;
  }, [onReconnect]);

  useEffect(() => {
    const handleOffline = () => setConnection('offline');
    const handleOnline = () => setConnection('reconnecting');

    window.addEventListener('offline', handleOffline);
    window.addEventListener('online', handleOnline);

    return () => {
      window.removeEventListener('offline', handleOffline);
      window.removeEventListener('online', handleOnline);
    };
  }, []);

  useEffect(() => {
    if (connection !== 'reconnecting') {
      return undefined;
    }

    let cancelled = false;

    const reconnect = async () => {
      try {
        await onReconnectRef.current?.();
      } catch {
        // Refetch failures surface through the dashboard's own error state;
        // the banner's only remaining job is to hide again.
      } finally {
        if (!cancelled) {
          setConnection(null);
        }
      }
    };

    void reconnect();

    return () => {
      cancelled = true;
    };
  }, [connection]);

  if (connection === null) {
    return null;
  }

  const reconnecting = connection === 'reconnecting';

  return (
    <div className="fixed inset-x-0 bottom-0 z-50 px-4 pb-4" role="status" aria-live="polite">
      <div className="mx-auto flex max-w-xl items-center justify-center gap-3 rounded-full border border-white/10 bg-slate-950 px-5 py-3 text-sm font-bold text-white shadow-2xl shadow-slate-950/40">
        {reconnecting ? (
          <span
            className="size-4 shrink-0 animate-spin rounded-full border-2 border-white/30 border-t-white"
            aria-hidden="true"
          />
        ) : (
          <span className="size-2.5 shrink-0 rounded-full bg-rose-400" aria-hidden="true" />
        )}
        <p className="text-center">
          {reconnecting
            ? 'Back online — refreshing your tasks…'
            : "You're offline. Your tasks will refresh when the connection returns."}
        </p>
      </div>
    </div>
  );
}
