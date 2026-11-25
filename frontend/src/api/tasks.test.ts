import {
  type AuthenticatedRequest,
  createTask,
  deleteTask,
  getTask,
  getTaskStats,
  listSharedTasks,
  listTasks,
  parseTaskSnapshot,
  restoreTask,
  taskQueryString,
  updateTask,
} from './tasks';

const wireTask = {
  assignee_email: 'assignee@example.com',
  assignee_id: '2f1c46f8-52ea-4a0e-8f6d-38e94db1c12c',
  id: 'c700475d-8f0a-4f06-b7de-bb1754c131f7',
  owner_id: 'd628a701-dc00-465f-b81a-cea73cf40a40',
  title: 'Prepare release',
  description: null,
  status: 'todo',
  priority: 'high',
  recurrence: 'none',
  due_at: '2027-01-15T04:00:00Z',
  deleted_at: null,
  remind_me: false,
  version: 1,
  created_at: '2026-11-19T10:00:00Z',
  updated_at: '2026-11-19T10:00:00Z',
  etag: '"task:c700475d-8f0a-4f06-b7de-bb1754c131f7:v1"',
} as const;

const wireStats = {
  completion_rate_30d: 66.7,
  current_streak: 3,
  activity_7d: [
    { completed: 0, day: '2026-11-18' },
    { completed: 2, day: '2026-11-19' },
    { completed: 0, day: '2026-11-20' },
    { completed: 4, day: '2026-11-21' },
    { completed: 1, day: '2026-11-22' },
    { completed: 0, day: '2026-11-23' },
    { completed: 3, day: '2026-11-24' },
  ],
  overdue_count: 2,
  open_by_priority: { high: 2, low: 5, medium: 1 },
} as const;

type RequestMock = ReturnType<typeof vi.fn> & AuthenticatedRequest;

const requestMock = (): RequestMock => vi.fn() as unknown as RequestMock;

describe('taskQueryString', () => {
  it('serializes supported filters with API field names and URL encoding', () => {
    const result = taskQueryString({
      status: 'in_progress',
      priority: 'high',
      dueFrom: '2027-01-01T00:00:00+05:30',
      dueTo: '2027-02-01T00:00:00Z',
      search: '  100% review  ',
      tagId: '0e9d5c3a-8c26-4c8e-9f70-1f7c9eb35b92',
      page: 2,
      pageSize: 50,
      sortBy: 'due_at',
      sortOrder: 'asc',
    });
    const parameters = new URLSearchParams(result);

    expect(Object.fromEntries(parameters)).toEqual({
      status: 'in_progress',
      priority: 'high',
      due_from: '2027-01-01T00:00:00+05:30',
      due_to: '2027-02-01T00:00:00Z',
      search: '100% review',
      tag_id: '0e9d5c3a-8c26-4c8e-9f70-1f7c9eb35b92',
      page: '2',
      page_size: '50',
      sort_by: 'due_at',
      sort_order: 'asc',
    });
  });

  it('omits undefined values, blank searches, and blank tag ids', () => {
    expect(taskQueryString({ search: '   ', tagId: '' })).toBe('');
  });
});

describe('Task API adapter', () => {
  it('maps paginated task list responses to camelCase', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce({
      items: [wireTask],
      total: 1,
      page: 1,
      page_size: 20,
      pages: 1,
    });

    await expect(listTasks(request, { status: 'todo', page: 1 })).resolves.toEqual({
      items: [
        {
          id: wireTask.id,
          ownerId: wireTask.owner_id,
          assigneeId: wireTask.assignee_id,
          assigneeEmail: wireTask.assignee_email,
          title: wireTask.title,
          description: null,
          status: 'todo',
          priority: 'high',
          recurrence: 'none',
          dueAt: wireTask.due_at,
          deletedAt: null,
          remindMe: false,
          version: 1,
          createdAt: wireTask.created_at,
          updatedAt: wireTask.updated_at,
          etag: wireTask.etag,
        },
      ],
      total: 1,
      page: 1,
      pageSize: 20,
      pages: 1,
    });
    expect(request).toHaveBeenCalledWith('/tasks?status=todo&page=1');
  });

  it('requests and maps one encoded task identifier', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireTask);

    await expect(getTask(request, 'task/id')).resolves.toMatchObject({
      ownerId: wireTask.owner_id,
      dueAt: wireTask.due_at,
    });
    expect(request).toHaveBeenCalledWith('/tasks/task%2Fid');
  });

  it('maps create fields and preserves explicit nulls', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireTask);

    await createTask(request, {
      title: 'Prepare release',
      description: null,
      status: 'todo',
      priority: 'high',
      recurrence: 'weekly',
      dueAt: null,
    });

    expect(request).toHaveBeenCalledWith('/tasks', {
      body: JSON.stringify({
        title: 'Prepare release',
        description: null,
        status: 'todo',
        priority: 'high',
        recurrence: 'weekly',
        due_at: null,
      }),
      method: 'POST',
    });
  });

  it('maps assignee fields on every task representation', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireTask);

    await expect(getTask(request, wireTask.id)).resolves.toMatchObject({
      assigneeId: wireTask.assignee_id,
      assigneeEmail: wireTask.assignee_email,
    });
  });

  it('rejects task representations without assignee fields', () => {
    const incomplete = { ...wireTask, assignee_id: undefined };
    expect(() => parseTaskSnapshot(incomplete)).toThrow('invalid task representation');
    expect(parseTaskSnapshot(wireTask).assigneeEmail).toBe('assignee@example.com');
  });

  it('requests the shared-task listing with the same query contract', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce({
      items: [wireTask],
      total: 1,
      page: 1,
      page_size: 20,
      pages: 1,
    });

    await expect(listSharedTasks(request, { status: 'todo', page: 1 })).resolves.toMatchObject({
      items: [expect.objectContaining({ id: wireTask.id, assigneeEmail: wireTask.assignee_email })],
      total: 1,
    });
    expect(request).toHaveBeenCalledWith('/tasks/shared?status=todo&page=1');
  });

  it('includes the assignee email in create and update payloads', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireTask);

    await createTask(request, { title: 'Prepare release', assigneeEmail: 'a@x.io' });
    expect(request).toHaveBeenCalledWith('/tasks', {
      body: JSON.stringify({ title: 'Prepare release', assignee_email: 'a@x.io' }),
      method: 'POST',
    });

    request.mockResolvedValueOnce({ ...wireTask, next_task_id: null });
    await updateTask(request, wireTask.id, wireTask.etag, { assigneeEmail: '' });
    expect(request).toHaveBeenCalledWith(
      `/tasks/${wireTask.id}`,
      expect.objectContaining({ body: JSON.stringify({ assignee_email: '' }) }),
    );
  });

  it('sends an exact If-Match validator for partial updates', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce({
      ...wireTask,
      next_task_id: '7d6179f4-08ab-4f58-9194-4bd21c0a8276',
      status: 'done',
      version: 2,
    });

    await expect(
      updateTask(request, wireTask.id, wireTask.etag, { status: 'done', description: null }),
    ).resolves.toEqual({
      nextTaskId: '7d6179f4-08ab-4f58-9194-4bd21c0a8276',
      task: expect.objectContaining({ recurrence: 'none', status: 'done', version: 2 }),
    });
    expect(request).toHaveBeenCalledWith(`/tasks/${wireTask.id}`, {
      body: JSON.stringify({ description: null, status: 'done' }),
      headers: { 'If-Match': wireTask.etag },
      method: 'PATCH',
    });
  });

  it('accepts a null regenerated task id for non-recurring updates', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce({ ...wireTask, next_task_id: null, title: 'Renamed' });

    await expect(
      updateTask(request, wireTask.id, wireTask.etag, { title: 'Renamed' }),
    ).resolves.toMatchObject({ nextTaskId: null, task: { title: 'Renamed' } });
  });

  it('requests and maps owner-scoped statistics', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireStats);

    await expect(getTaskStats(request)).resolves.toEqual({
      completionRate30d: 66.7,
      currentStreak: 3,
      overdueCount: 2,
      activity7d: wireStats.activity_7d.map((day) => ({ ...day })),
      openByPriority: { high: 2, low: 5, medium: 1 },
    });
    expect(request).toHaveBeenCalledWith('/tasks/stats');
  });

  it('rejects malformed statistics representations', async () => {
    const request = requestMock();
    request
      .mockResolvedValueOnce({ ...wireStats, activity_7d: wireStats.activity_7d.slice(1) })
      .mockResolvedValueOnce({ ...wireStats, completion_rate_30d: 140 })
      .mockResolvedValueOnce({ ...wireStats, open_by_priority: { low: -1 } });

    await expect(getTaskStats(request)).rejects.toThrow(/invalid statistics/i);
    await expect(getTaskStats(request)).rejects.toThrow(/invalid statistics/i);
    await expect(getTaskStats(request)).rejects.toThrow(/invalid statistics/i);
  });

  it('sends an exact If-Match validator for deletion and maps the deleted task', async () => {
    const request = requestMock();
    const deleted = {
      ...wireTask,
      deleted_at: '2026-11-20T12:00:00Z',
      remind_me: true,
      version: 2,
      etag: '"task:c700475d-8f0a-4f06-b7de-bb1754c131f7:v2"',
    };
    request.mockResolvedValueOnce(deleted);

    await expect(deleteTask(request, wireTask.id, wireTask.etag)).resolves.toMatchObject({
      deletedAt: deleted.deleted_at,
      remindMe: true,
      version: 2,
      etag: deleted.etag,
    });
    expect(request).toHaveBeenCalledWith(`/tasks/${wireTask.id}`, {
      headers: { 'If-Match': wireTask.etag },
      method: 'DELETE',
    });
  });

  it('restores a deleted task with the deleted representation ETag', async () => {
    const request = requestMock();
    const deletedEtag = '"task:c700475d-8f0a-4f06-b7de-bb1754c131f7:v2"';
    const restored = {
      ...wireTask,
      deleted_at: null,
      remind_me: true,
      version: 3,
      etag: '"task:c700475d-8f0a-4f06-b7de-bb1754c131f7:v3"',
    };
    request.mockResolvedValueOnce(restored);

    await expect(restoreTask(request, wireTask.id, deletedEtag)).resolves.toMatchObject({
      deletedAt: null,
      remindMe: true,
      version: 3,
    });
    expect(request).toHaveBeenCalledWith(`/tasks/${wireTask.id}/restore`, {
      headers: { 'If-Match': deletedEtag },
      method: 'POST',
    });
  });

  it('encodes task identifiers in the restore path', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireTask);

    await expect(restoreTask(request, 'task/id', wireTask.etag)).resolves.toBeDefined();
    expect(request).toHaveBeenCalledWith('/tasks/task%2Fid/restore', {
      headers: { 'If-Match': wireTask.etag },
      method: 'POST',
    });
  });

  it('sends remind_me when a create opts into reminders', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireTask);

    await createTask(request, {
      title: 'Prepare release',
      remindMe: true,
    });

    expect(request).toHaveBeenCalledWith('/tasks', {
      body: JSON.stringify({ title: 'Prepare release', remind_me: true }),
      method: 'POST',
    });
  });

  it('rejects malformed task and list representations', async () => {
    const request = requestMock();
    request
      .mockResolvedValueOnce({ ...wireTask, status: 'invalid' })
      .mockResolvedValueOnce({ items: [], total: -1, page: 1, page_size: 20, pages: 0 });

    await expect(getTask(request, wireTask.id)).rejects.toThrow(/invalid task representation/i);
    await expect(listTasks(request)).rejects.toThrow(/invalid task list/i);
  });
});
