export function TaskListSkeleton() {
  return (
    <div className="space-y-4" role="status" aria-label="Loading tasks">
      {[0, 1, 2].map((item) => (
        <div
          className="animate-pulse rounded-2xl border border-slate-200 bg-white p-6 shadow-sm"
          key={item}
        >
          <div className="flex gap-4">
            <div className="size-11 rounded-xl bg-slate-200" />
            <div className="flex-1">
              <div className="h-5 w-2/5 rounded bg-slate-200" />
              <div className="mt-3 h-4 w-4/5 rounded bg-slate-100" />
              <div className="mt-5 flex gap-2">
                <div className="h-7 w-20 rounded-full bg-slate-100" />
                <div className="h-7 w-24 rounded-full bg-slate-100" />
              </div>
            </div>
          </div>
        </div>
      ))}
      <span className="sr-only">Loading your tasks…</span>
    </div>
  );
}
