import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';

import { readTaskViewPreference, useTaskViewPreference, writeTaskViewPreference } from './taskView';

describe('task view preference', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it('defaults to the list view when nothing is stored', () => {
    expect(readTaskViewPreference(window.localStorage)).toBe('list');
  });

  it('restores a stored board preference and rejects invalid values', () => {
    writeTaskViewPreference('board', window.localStorage);
    expect(readTaskViewPreference(window.localStorage)).toBe('board');

    window.localStorage.setItem('task-manager:dashboard-view', 'grid');
    expect(readTaskViewPreference(window.localStorage)).toBe('list');
  });

  it('falls back to the list view when storage is unavailable', () => {
    const failing = {
      getItem: () => {
        throw new Error('storage blocked');
      },
      setItem: () => {
        throw new Error('storage blocked');
      },
    };

    expect(readTaskViewPreference(failing)).toBe('list');
    expect(() => writeTaskViewPreference('board', failing)).not.toThrow();
  });

  it('persists view changes made through the hook', () => {
    const { result } = renderHook(() => useTaskViewPreference());
    expect(result.current.view).toBe('list');

    act(() => result.current.setView('board'));
    expect(result.current.view).toBe('board');
    expect(readTaskViewPreference(window.localStorage)).toBe('board');
  });
});
