import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { TaskChannelEvent } from './useTaskChannel';
import { buildTaskChannelUrl, useTaskChannel } from './useTaskChannel';

class MockWebSocket {
  static instances: MockWebSocket[] = [];

  listeners = new Map<string, Array<(event: unknown) => void>>();
  sent: string[] = [];
  closed = false;
  closeCode: number | null = null;

  constructor(
    public url: string,
  ) {
    MockWebSocket.instances.push(this);
  }

  addEventListener(type: string, listener: (event: unknown) => void) {
    const list = this.listeners.get(type) ?? [];
    list.push(listener);
    this.listeners.set(type, list);
  }

  removeEventListener() {
    // Not exercised by the hook today.
  }

  send(data: string) {
    this.sent.push(data);
  }

  close(code = 1000) {
    if (this.closed) {
      return;
    }
    this.closed = true;
    this.closeCode = code;
    this.emit('close', {});
  }

  open() {
    this.emit('open', {});
  }

  message(data: unknown) {
    this.emit('message', { data: JSON.stringify(data) });
  }

  private emit(type: string, event: unknown) {
    for (const listener of this.listeners.get(type) ?? []) {
      listener(event);
    }
  }
}

const wireTask = {
  assignee_email: 'assignee@example.com',
  assignee_id: '2f1c46f8-52ea-4a0e-8f6d-38e94db1c12c',
  created_at: '2026-11-18T09:00:00Z',
  deleted_at: null,
  description: null,
  due_at: null,
  etag: '"task-1-v2"',
  id: 'task-1',
  owner_id: 'user-1',
  priority: 'high',
  recurrence: 'none',
  remind_me: false,
  status: 'todo',
  title: 'Shared work',
  updated_at: '2026-11-18T10:00:00Z',
  version: 2,
};

const flush = async () => {
  for (let index = 0; index < 5; index += 1) {
    await Promise.resolve();
  }
};

const instance = (index: number): MockWebSocket => {
  const found = MockWebSocket.instances.at(index);
  if (!found) {
    throw new Error(`expected MockWebSocket instance ${index}`);
  }
  return found;
};

const getAccessToken = vi.fn<() => Promise<string | null>>();

function renderProbe(taskId: string | null, onEvent: (event: TaskChannelEvent) => void) {
  return render(
    <div>
      <Probe onEvent={onEvent} taskId={taskId} />
    </div>,
  );
}

function Probe({
  onEvent,
  taskId,
}: {
  onEvent: (event: TaskChannelEvent) => void;
  taskId: string | null;
}) {
  const state = useTaskChannel(getAccessToken, 'http://api.example.test/api', { onEvent, taskId });
  return <span data-testid="status">{state.status}</span>;
}

describe('useTaskChannel', () => {
  beforeEach(() => {
    MockWebSocket.instances = [];
    getAccessToken.mockReset().mockResolvedValue('access-token-1');
    vi.stubGlobal('WebSocket', MockWebSocket);
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('builds the socket URL for absolute and root-relative API bases', () => {
    expect(buildTaskChannelUrl('http://api.example.test/api', 'tok en+1')).toBe(
      'ws://api.example.test/api/v1/ws/tasks?token=tok%20en%2B1',
    );
    expect(buildTaskChannelUrl('https://api.example.test/api', 'tok')).toBe(
      'wss://api.example.test/api/v1/ws/tasks?token=tok',
    );
  });

  it('opens the channel with the token and subscribes to the visible task', async () => {
    const onEvent = vi.fn<(event: TaskChannelEvent) => void>();
    renderProbe('task-1', onEvent);

    await act(async () => {
      await flush();
    });

    expect(MockWebSocket.instances).toHaveLength(1);
    const socket = instance(0);
    expect(socket.url).toBe('ws://api.example.test/api/v1/ws/tasks?token=access-token-1');
    expect(socket.sent).toEqual([]);

    act(() => {
      socket.open();
    });

    expect(socket.sent).toEqual([JSON.stringify({ type: 'subscribe', task_ids: ['task-1'] })]);
    expect(screen.getByTestId('status').textContent).toBe('connected');
    expect(onEvent).not.toHaveBeenCalled();
  });

  it('does not connect without a task id or without a token', async () => {
    const onEvent = vi.fn<(event: TaskChannelEvent) => void>();
    renderProbe(null, onEvent);
    await act(async () => {
      await flush();
    });
    expect(MockWebSocket.instances).toHaveLength(0);
    expect(screen.getByTestId('status').textContent).toBe('closed');

    getAccessToken.mockResolvedValueOnce(null);
    renderProbe('task-1', onEvent);
    await act(async () => {
      await flush();
    });
    expect(screen.getAllByTestId('status').at(-1)?.textContent).toBe('closed');
    expect(MockWebSocket.instances).toHaveLength(0);
  });

  it('refreshes the task when an update or delete arrives', async () => {
    const onEvent = vi.fn<(event: TaskChannelEvent) => void>();
    renderProbe('task-1', onEvent);
    await act(async () => {
      await flush();
    });
    const socket = instance(0);
    act(() => {
      socket.open();
      socket.message({ type: 'task.updated', task_id: 'task-1', version: 2, task: wireTask });
      socket.message({ type: 'task.deleted', task_id: 'task-1', version: 3, task: wireTask });
      socket.message({ type: 'unknown', task_id: 'task-1', version: 4, task: wireTask });
      socket.message('not-json');
    });

    expect(onEvent).toHaveBeenCalledTimes(2);
    const [firstCall, secondCall] = onEvent.mock.calls;
    const updated = (firstCall as [TaskChannelEvent])[0];
    const deleted = (secondCall as [TaskChannelEvent])[0];
    expect(updated.type).toBe('task.updated');
    expect(updated.task.title).toBe('Shared work');
    expect(updated.task.assigneeEmail).toBe('assignee@example.com');
    expect(updated.version).toBe(2);
    expect(updated.taskId).toBe('task-1');
    expect(deleted.type).toBe('task.deleted');
  });

  it('shows a reconnecting state after the socket drops and resubscribes', async () => {
    vi.useFakeTimers();
    const onEvent = vi.fn<(event: TaskChannelEvent) => void>();
    renderProbe('task-1', onEvent);

    await act(async () => {
      await flush();
    });
    const socket = instance(0);
    act(() => {
      socket.open();
    });

    // The server drops the connection without our asking.
    act(() => {
      socket.close(1006);
    });
    expect(screen.getByTestId('status').textContent).toBe('reconnecting');

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000);
    });
    expect(MockWebSocket.instances).toHaveLength(2);
    const reopened = instance(1);
    act(() => {
      reopened.open();
    });
    expect(reopened.sent).toEqual([JSON.stringify({ type: 'subscribe', task_ids: ['task-1'] })]);
    expect(screen.getByTestId('status').textContent).toBe('connected');
  });

  it('closes the socket on unmount and stops reconnecting', async () => {
    vi.useFakeTimers();
    const onEvent = vi.fn<(event: TaskChannelEvent) => void>();
    const view = renderProbe('task-1', onEvent);
    await act(async () => {
      await flush();
    });
    const socket = instance(0);
    act(() => {
      socket.open();
    });

    view.unmount();

    expect(socket.closed).toBe(true);
    expect(socket.closeCode).toBe(1000);
    const instanceCount = MockWebSocket.instances.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(MockWebSocket.instances).toHaveLength(instanceCount);
  });
});
