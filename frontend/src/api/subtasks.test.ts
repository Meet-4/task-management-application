import { createSubtask, deleteSubtask, listSubtasks, updateSubtask } from './subtasks';
import type { AuthenticatedRequest } from './tasks';

const wireSubtask = {
  id: 'a1b2c3d4-0001-4001-8001-000000000001',
  task_id: 'c700475d-8f0a-4f06-b7de-bb1754c131f7',
  title: 'Draft the release notes',
  position: 0,
  is_done: false,
  created_at: '2026-11-20T09:00:00Z',
  updated_at: '2026-11-20T09:00:00Z',
} as const;

const taskEtag = '"task:c700475d-8f0a-4f06-b7de-bb1754c131f7:v1"';

type RequestMock = ReturnType<typeof vi.fn> & AuthenticatedRequest;

const requestMock = (): RequestMock => vi.fn() as unknown as RequestMock;

describe('Subtask API adapter', () => {
  it('maps subtask list responses to camelCase', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce({ items: [wireSubtask] });

    await expect(listSubtasks(request, 'task/1')).resolves.toEqual({
      items: [
        {
          id: wireSubtask.id,
          taskId: wireSubtask.task_id,
          title: wireSubtask.title,
          position: 0,
          isDone: false,
          createdAt: wireSubtask.created_at,
          updatedAt: wireSubtask.updated_at,
        },
      ],
    });
    expect(request).toHaveBeenCalledWith('/tasks/task%2F1/subtasks');
  });

  it('creates a subtask with the exact If-Match validator', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireSubtask);

    await createSubtask(request, 'task-1', taskEtag, {
      title: 'Draft the release notes',
    });

    expect(request).toHaveBeenCalledWith('/tasks/task-1/subtasks', {
      body: JSON.stringify({ title: 'Draft the release notes' }),
      headers: { 'If-Match': taskEtag },
      method: 'POST',
    });
  });

  it('sends snake_case toggle payloads for partial updates', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce({ ...wireSubtask, is_done: true });

    await expect(
      updateSubtask(request, 'task-1', wireSubtask.id, taskEtag, {
        isDone: true,
      }),
    ).resolves.toMatchObject({ isDone: true });
    expect(request).toHaveBeenCalledWith(`/tasks/task-1/subtasks/${wireSubtask.id}`, {
      body: JSON.stringify({ is_done: true }),
      headers: { 'If-Match': taskEtag },
      method: 'PATCH',
    });
  });

  it('deletes with the exact If-Match validator', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(null);

    await expect(
      deleteSubtask(request, 'task-1', wireSubtask.id, taskEtag),
    ).resolves.toBeUndefined();
    expect(request).toHaveBeenCalledWith(`/tasks/task-1/subtasks/${wireSubtask.id}`, {
      headers: { 'If-Match': taskEtag },
      method: 'DELETE',
    });
  });

  it('rejects malformed subtask and list representations', async () => {
    const request = requestMock();
    request
      .mockResolvedValueOnce({ ...wireSubtask, is_done: 'yes' })
      .mockResolvedValueOnce({ items: 'nope' });

    await expect(listSubtasks(request, 'task-1')).rejects.toThrow(/invalid subtask/i);
    await expect(listSubtasks(request, 'task-1')).rejects.toThrow(/invalid subtask list/i);
  });
});
