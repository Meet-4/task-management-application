import type { ReactNode } from 'react';

import { Brand } from '../components/Brand';

const previewTasks = [
  { label: 'Review product brief', meta: 'Today · High', done: true },
  { label: 'Prepare sprint plan', meta: 'Tomorrow · Medium', done: false },
  { label: 'Send weekly update', meta: 'Friday · Low', done: false },
] as const;

export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-svh bg-white lg:grid lg:grid-cols-[minmax(22rem,0.9fr)_minmax(32rem,1.1fr)]">
      <aside className="relative overflow-hidden bg-slate-950 px-5 py-6 text-white sm:px-8 lg:flex lg:min-h-svh lg:flex-col lg:justify-between lg:px-12 lg:py-10">
        <div className="pointer-events-none absolute -left-28 top-1/3 size-72 rounded-full bg-indigo-600/30 blur-3xl" />
        <div className="pointer-events-none absolute -right-36 -top-28 size-80 rounded-full bg-cyan-400/20 blur-3xl" />
        <Brand tone="dark" className="relative z-10" />

        <div className="relative z-10 hidden py-12 lg:block">
          <p className="text-sm font-bold uppercase tracking-[0.2em] text-indigo-300">
            Calm, focused work
          </p>
          <h2 className="mt-5 max-w-lg text-4xl font-bold leading-tight tracking-tight xl:text-5xl">
            A clearer way to move work forward.
          </h2>
          <p className="mt-5 max-w-md text-lg leading-8 text-slate-300">
            Keep priorities visible, protect every session, and make progress without the clutter.
          </p>

          <div className="mt-10 max-w-lg rounded-3xl border border-white/10 bg-white/10 p-5 shadow-2xl shadow-black/20 backdrop-blur">
            <div className="flex items-center justify-between border-b border-white/10 pb-4">
              <div>
                <p className="text-sm font-bold">Today</p>
                <p className="mt-1 text-sm text-slate-400">3 tasks · 1 completed</p>
              </div>
              <span className="rounded-lg bg-indigo-400/15 px-3 py-1.5 text-sm font-bold text-indigo-200">
                33% done
              </span>
            </div>
            <ul className="mt-2" aria-label="Example tasks">
              {previewTasks.map((task) => (
                <li
                  className="flex items-center gap-3 border-b border-white/10 py-3 last:border-0"
                  key={task.label}
                >
                  <span
                    className={`grid size-5 shrink-0 place-items-center rounded-md border ${task.done ? 'border-indigo-400 bg-indigo-400 text-slate-950' : 'border-slate-500'}`}
                    aria-hidden="true"
                  >
                    {task.done ? '✓' : ''}
                  </span>
                  <div className="min-w-0">
                    <p
                      className={`truncate text-sm font-semibold ${task.done ? 'text-slate-400 line-through' : 'text-white'}`}
                    >
                      {task.label}
                    </p>
                    <p className="mt-0.5 text-xs text-slate-400">{task.meta}</p>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </div>

        <p className="relative z-10 hidden text-sm text-slate-500 lg:block">
          Secure sessions · Private tasks · Built for focus
        </p>
      </aside>

      <main className="grid min-h-[calc(100svh-5.5rem)] place-items-center px-5 py-10 sm:px-10 lg:min-h-svh lg:px-16">
        <div className="w-full max-w-md">{children}</div>
      </main>
    </div>
  );
}
