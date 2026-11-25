import { useCallback, useEffect, useRef, useState } from 'react';

import { parseTaskSnapshot, type Task } from '../api/tasks';

export type TaskChannelStatus = 'closed' | 'connecting' | 'connected' | 'reconnecting';

export interface TaskChannelEvent {
  taskId: string;
  task: Task;
  type: 'task.deleted' | 'task.updated';
  version: number;
}

export interface TaskChannelState {
  /** True while the socket is down and the hook is trying to reconnect. */
  reconnecting: boolean;
  status: TaskChannelStatus;
}

export interface UseTaskChannelOptions {
  /** Called for every pushed update of the subscribed task. */
  onEvent: (event: TaskChannelEvent) => void;
  /** The task currently open/visible; pass null/undefined to close the channel. */
  taskId: string | null | undefined;
}

const RECONNECT_BASE_DELAY_MS = 1_000;
const RECONNECT_MAX_DELAY_MS = 8_000;

export function buildTaskChannelUrl(apiBaseUrl: string, token: string): string {
  if (apiBaseUrl.startsWith('/')) {
    const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
    return `${scheme}://${window.location.host}${apiBaseUrl}/v1/ws/tasks?token=${encodeURIComponent(token)}`;
  }
  const wsBase = apiBaseUrl.replace(/^http/, 'ws').replace(/\/+$/, '');
  return `${wsBase}/v1/ws/tasks?token=${encodeURIComponent(token)}`;
}

interface WebSocketLike {
  addEventListener: (type: string, listener: (event: unknown) => void) => void;
  close: (code?: number, reason?: string) => void;
  send: (data: string) => void;
}

type WebSocketConstructor = new (url: string) => WebSocketLike;

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

/**
 * Live refresh for one visible task over /api/v1/ws/tasks.
 *
 * The hook opens the socket while `taskId` is set, subscribes to that single
 * task, and surfaces every pushed snapshot through `onEvent`. If the socket
 * drops it retries with backoff and reports `reconnecting` so the UI can show
 * a notice; a reconnect also re-subscribes automatically.
 */
export function useTaskChannel(
  getAccessToken: () => Promise<string | null>,
  apiBaseUrl: string,
  { onEvent, taskId }: UseTaskChannelOptions,
): TaskChannelState {
  const [status, setStatus] = useState<TaskChannelStatus>('closed');
  const socketRef = useRef<InstanceType<WebSocketConstructor> | null>(null);
  const generationRef = useRef(0);
  const reconnectAttemptsRef = useRef(0);
  const reconnectTimerRef = useRef<number | null>(null);
  const onEventRef = useRef(onEvent);

  useEffect(() => {
    onEventRef.current = onEvent;
  }, [onEvent]);

  const clearReconnectTimer = useCallback(() => {
    if (reconnectTimerRef.current !== null) {
      window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
  }, []);

  const disposeSocket = useCallback(() => {
    const socket = socketRef.current;
    socketRef.current = null;
    if (socket) {
      socket.close(1000);
    }
  }, []);

  useEffect(() => {
    const Socket =
      typeof window !== 'undefined'
        ? (window as { WebSocket?: WebSocketConstructor }).WebSocket
        : undefined;
    if (!Socket || !taskId) {
      disposeSocket();
      setStatus('closed');
      return undefined;
    }

    const generation = ++generationRef.current;
    let cancelled = false;

    const dispatch = (message: unknown) => {
      if (!isRecord(message)) {
        return;
      }
      const type = message.type;
      if (type !== 'task.updated' && type !== 'task.deleted') {
        return;
      }
      if (typeof message.task_id !== 'string' || !isRecord(message.task)) {
        return;
      }
      const task = parseTaskSnapshot(message.task);
      onEventRef.current({
        taskId: message.task_id,
        task,
        type,
        version: task.version,
      });
    };

    const scheduleReconnect = () => {
      if (cancelled || !taskId) {
        return;
      }
      const attempts = Math.min(reconnectAttemptsRef.current + 1, 3);
      reconnectAttemptsRef.current = attempts;
      const delay = Math.min(RECONNECT_BASE_DELAY_MS * 2 ** (attempts - 1), RECONNECT_MAX_DELAY_MS);
      setStatus('reconnecting');
      reconnectTimerRef.current = window.setTimeout(connect, delay);
    };

    const connect = () => {
      if (cancelled) {
        return;
      }
      clearReconnectTimer();
      setStatus('connecting');

      let settled = false;
      void getAccessToken()
        .then((token) => {
          if (cancelled || !token) {
            if (!cancelled) {
              setStatus('closed');
            }
            return null;
          }
          return { token };
        })
        .then((credentials) => {
          if (cancelled || settled || !credentials) {
            return;
          }
          settled = true;
          const socket = new Socket(buildTaskChannelUrl(apiBaseUrl, credentials.token));

          const handleOpen = () => {
            if (generation !== generationRef.current) {
              return;
            }
            reconnectAttemptsRef.current = 0;
            setStatus('connected');
            socket.send(JSON.stringify({ type: 'subscribe', task_ids: [taskId] }));
          };
          const handleMessage = (event: unknown) => {
            if (generation !== generationRef.current) {
              return;
            }
            const frame = event as { data?: unknown };
            try {
              dispatch(JSON.parse(String(frame.data)));
            } catch {
              // Ignore malformed frames; the next snapshot will still arrive.
            }
          };
          const handleClose = () => {
            if (generation !== generationRef.current) {
              return;
            }
            socketRef.current = null;
            scheduleReconnect();
          };

          socket.addEventListener('open', handleOpen);
          socket.addEventListener('message', handleMessage);
          socket.addEventListener('close', handleClose);
          socketRef.current = socket;
        })
        .catch(() => {
          if (!cancelled) {
            scheduleReconnect();
          }
        });
    };

    connect();

    return () => {
      cancelled = true;
      generationRef.current += 1;
      clearReconnectTimer();
      reconnectAttemptsRef.current = 0;
      disposeSocket();
    };
  }, [apiBaseUrl, clearReconnectTimer, disposeSocket, getAccessToken, taskId]);

  return { reconnecting: status === 'reconnecting', status };
}
