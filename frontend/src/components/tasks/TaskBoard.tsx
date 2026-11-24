import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  closestCenter,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core';

import type { Task, TaskPriority, TaskStatus } from '../../api/tasks';
import { formatDueDate, isOverdue, priorityLabel, statusLabel } from '../../tasks/taskUtils';

interface TaskBoardProps {
  onEdit: (task: Task) => void;
  onMoveStatus: (task: Task, status: TaskStatus) => void;
  tasks: Task[];
}

interface BoardColumn {
  status: TaskStatus;
}

const boardColumns: BoardColumn[] = [
  { status: 'todo' },
  { status: 'in_progress' },
  { status: 'done' },
];

const columnStatus = (columnId: string | number): TaskStatus | null => {
  if (typeof columnId !== 'string' || !columnId.startsWith('column:')) {
    return null;
  }
  const status = columnId.slice('column:'.length);
  return status === 'todo' || status === 'in_progress' || status === 'done' ? status : null;
};

/**
 * Maps a finished drag to the task that moved and the column it landed in.
 *
 * A drop can land either on a column itself or on another card inside that
 * column; both resolve to the target column's status. Returns null when the
 * drop should be ignored (unknown card, no target, or no status change).
 */
export function resolveBoardMove(
  tasks: Task[],
  activeId: string | number,
  overId: string | number | null,
): { status: TaskStatus; task: Task } | null {
  const task = tasks.find((candidate) => candidate.id === String(activeId));
  if (!task) {
    return null;
  }

  let status: TaskStatus | null = null;
  if (typeof overId === 'string' && overId.startsWith('column:')) {
    status = columnStatus(overId);
  } else if (overId !== null) {
    status = tasks.find((candidate) => candidate.id === String(overId))?.status ?? null;
  }

  if (status === null || status === task.status) {
    return null;
  }
  return { status, task };
}

const priorityDot: Record<TaskPriority, string> = {
  high: 'bg-rose-500',
  low: 'bg-sky-500',
  medium: 'bg-amber-500',
};

function BoardCard({ onEdit, task }: { onEdit: (task: Task) => void; task: Task }) {
  const { attributes, isDragging, listeners, setNodeRef, transform } = useDraggable({
    id: task.id,
  });
  const overdue = isOverdue(task);

  return (
    <li
      className={`rounded-xl border bg-white p-3 shadow-sm transition ${
        isDragging ? 'border-indigo-300 opacity-60 ring-2 ring-indigo-300' : 'border-slate-200'
      }`}
    >
      <button
        {...attributes}
        {...listeners}
        type="button"
        aria-label={`${task.title}. ${statusLabel[task.status]}. Press space to pick up.`}
        className="flex w-full cursor-grab touch-none flex-col gap-2 rounded-lg text-left focus-visible:outline-2 focus-visible:outline-indigo-600"
        onClick={() => onEdit(task)}
        ref={setNodeRef}
        style={
          transform
            ? { transform: `translate3d(${transform.x}px, ${transform.y}px, 0)` }
            : undefined
        }
      >
        <div className="flex items-start gap-2">
          <span
            aria-hidden="true"
            className={`mt-1.5 size-2.5 shrink-0 rounded-full ${priorityDot[task.priority]}`}
          />
          <p className="min-w-0 flex-1 text-sm font-semibold leading-5 break-words text-slate-950">
            {task.title}
          </p>
          <span className="sr-only">{priorityLabel[task.priority]}</span>
        </div>
        {task.dueAt ? (
          <time
            className={`text-xs font-semibold ${overdue ? 'text-rose-600' : 'text-slate-500'}`}
            dateTime={task.dueAt}
          >
            {overdue ? 'Overdue · ' : 'Due · '}
            {formatDueDate(task.dueAt)}
          </time>
        ) : null}
      </button>
    </li>
  );
}

function BoardColumn({
  column,
  onEdit,
  tasks,
}: {
  column: BoardColumn;
  onEdit: (task: Task) => void;
  tasks: Task[];
}) {
  const { isOver, setNodeRef } = useDroppable({ id: `column:${column.status}` });

  return (
    <section
      className={`flex min-h-64 flex-col rounded-2xl border p-3 transition ${
        isOver ? 'border-indigo-400 bg-indigo-50' : 'border-slate-200 bg-slate-50'
      }`}
      aria-label={`${statusLabel[column.status]} column`}
      ref={setNodeRef}
    >
      <div className="mb-3 flex items-center justify-between gap-2 px-1">
        <h3 className="text-sm font-bold text-slate-700">{statusLabel[column.status]}</h3>
        <span className="rounded-full bg-white px-2 py-0.5 text-xs font-bold text-slate-600 ring-1 ring-slate-200">
          <span aria-hidden="true">{tasks.length}</span>
          <span className="sr-only">{`${statusLabel[column.status]} count: ${tasks.length}`}</span>
        </span>
      </div>
      {tasks.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-300 px-3 py-6 text-center text-sm text-slate-400">
          No tasks
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {tasks.map((task) => (
            <BoardCard key={task.id} onEdit={onEdit} task={task} />
          ))}
        </ul>
      )}
    </section>
  );
}

export function TaskBoard({ onEdit, onMoveStatus, tasks }: TaskBoardProps) {
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor),
  );

  const handleDragEnd = (event: DragEndEvent) => {
    const move = resolveBoardMove(tasks, event.active.id, event.over?.id ?? null);
    if (move) {
      onMoveStatus(move.task, move.status);
    }
  };

  return (
    <DndContext collisionDetection={closestCenter} onDragEnd={handleDragEnd} sensors={sensors}>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {boardColumns.map((column) => (
          <BoardColumn
            column={column}
            key={column.status}
            onEdit={onEdit}
            tasks={tasks.filter((task) => task.status === column.status)}
          />
        ))}
      </div>
    </DndContext>
  );
}
