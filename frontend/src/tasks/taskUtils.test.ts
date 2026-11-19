import type { Task } from '../api/tasks';
import {
  draftToCreateInput,
  draftToUpdateInput,
  dueFilterQuery,
  hasTaskChanges,
  isOverdue,
  localDateTimeToIso,
  taskToDraft,
  toLocalDateTimeInput,
} from './taskUtils';

const task: Task = {
  createdAt: '2026-11-19T10:00:00Z',
  description: 'Original description',
  dueAt: '2027-01-15T04:00:00Z',
  etag: '"opaque"',
  id: 'task-id',
  ownerId: 'owner-id',
  priority: 'medium',
  status: 'todo',
  title: 'Original title',
  updatedAt: '2026-11-19T10:00:00Z',
  version: 1,
};

describe('task form conversion', () => {
  it('round-trips an API due date through a local datetime input', () => {
    const local = toLocalDateTimeInput(task.dueAt);
    expect(new Date(localDateTimeToIso(local) ?? '').getTime()).toBe(
      new Date(task.dueAt ?? '').getTime(),
    );
  });

  it('normalizes create fields and explicit null values', () => {
    expect(
      draftToCreateInput({
        description: '   ',
        dueAtLocal: '',
        priority: 'high',
        status: 'in_progress',
        title: '  Ship release  ',
      }),
    ).toEqual({
      description: null,
      dueAt: null,
      priority: 'high',
      status: 'in_progress',
      title: 'Ship release',
    });
  });

  it('builds a minimal PATCH and sends null when optional fields are cleared', () => {
    const draft = taskToDraft(task);
    expect(hasTaskChanges(draftToUpdateInput(task, draft))).toBe(false);

    const update = draftToUpdateInput(task, {
      ...draft,
      description: ' ',
      dueAtLocal: '',
      title: '  Updated title ',
    });
    expect(update).toEqual({ description: null, dueAt: null, title: 'Updated title' });
  });

  it('preserves due-date seconds when an unrelated field changes', () => {
    const taskWithSeconds = { ...task, dueAt: '2027-01-15T04:00:23.456Z' };
    const draft = taskToDraft(taskWithSeconds);

    expect(draftToUpdateInput(taskWithSeconds, { ...draft, title: 'Updated title' })).toEqual({
      title: 'Updated title',
    });
  });

  it('rejects invalid local due dates', () => {
    expect(() => localDateTimeToIso('not-a-date')).toThrow(/valid due date/i);
  });
});

describe('task date helpers', () => {
  it('builds local day and upcoming-week ISO bounds', () => {
    const now = new Date('2027-01-15T12:00:00');
    expect(dueFilterQuery('today', now).dueFrom).toBeDefined();
    expect(dueFilterQuery('today', now).dueTo).toBeDefined();
    expect(dueFilterQuery('week', now).dueTo).not.toBe(dueFilterQuery('today', now).dueTo);
    expect(dueFilterQuery('any', now)).toEqual({});
    expect(dueFilterQuery('overdue', now)).toEqual({ dueTo: now.toISOString() });
  });

  it('does not mark completed tasks overdue', () => {
    const now = new Date('2027-01-16T00:00:00Z');
    expect(isOverdue(task, now)).toBe(true);
    expect(isOverdue({ ...task, status: 'done' }, now)).toBe(false);
  });
});
