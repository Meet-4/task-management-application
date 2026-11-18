const foundations = [
  {
    eyebrow: 'Secure by design',
    title: 'Protected sessions',
    description: 'Short-lived access tokens and rotating refresh sessions will keep accounts safe.',
  },
  {
    eyebrow: 'Built for focus',
    title: 'Clear task views',
    description:
      'Responsive task lists, filters, priorities, and due dates will keep work visible.',
  },
  {
    eyebrow: 'Ready to grow',
    title: 'Typed foundations',
    description: 'Strict TypeScript and tested components make each upcoming milestone dependable.',
  },
] as const;

export function App() {
  return (
    <div className="min-h-screen bg-slate-50 text-slate-950">
      <header className="border-b border-slate-200/80 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-5 py-4 sm:px-8">
          <a className="flex items-center gap-3 font-semibold tracking-tight" href="/">
            <span
              aria-hidden="true"
              className="grid size-10 place-items-center rounded-2xl bg-indigo-600 text-sm font-bold text-white shadow-sm shadow-indigo-200"
            >
              TF
            </span>
            <span>TaskFlow</span>
          </a>
          <span className="rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">
            Foundation ready
          </span>
        </div>
      </header>

      <main>
        <section className="mx-auto grid max-w-6xl gap-10 px-5 py-16 sm:px-8 sm:py-24 lg:grid-cols-[1.2fr_0.8fr] lg:items-center">
          <div>
            <p className="mb-4 text-sm font-semibold uppercase tracking-[0.2em] text-indigo-600">
              Task management, thoughtfully built
            </p>
            <h1 className="max-w-3xl text-balance text-4xl font-bold tracking-tight sm:text-5xl lg:text-6xl">
              Make every task feel clear and achievable.
            </h1>
            <p className="mt-6 max-w-2xl text-pretty text-lg leading-8 text-slate-600">
              The application foundation is in place. Authentication, the dashboard, and complete
              task workflows will be added in the next focused milestones.
            </p>
          </div>

          <div className="rounded-3xl border border-slate-200 bg-white p-6 shadow-xl shadow-slate-200/50 sm:p-8">
            <p className="text-sm font-semibold text-slate-500">Current milestone</p>
            <p className="mt-2 text-2xl font-bold tracking-tight">Frontend foundation</p>
            <div className="mt-6 h-2 overflow-hidden rounded-full bg-slate-100">
              <div className="h-full w-1/4 rounded-full bg-indigo-600" />
            </div>
            <p className="mt-3 text-sm leading-6 text-slate-500">
              React, Vite, Tailwind CSS, strict TypeScript, linting, and component testing.
            </p>
          </div>
        </section>

        <section className="border-y border-slate-200 bg-white" aria-labelledby="foundation-title">
          <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8">
            <h2 id="foundation-title" className="text-2xl font-bold tracking-tight">
              A dependable starting point
            </h2>
            <div className="mt-8 grid gap-5 md:grid-cols-3">
              {foundations.map((item) => (
                <article key={item.title} className="rounded-2xl border border-slate-200 p-6">
                  <p className="text-xs font-semibold uppercase tracking-[0.16em] text-indigo-600">
                    {item.eyebrow}
                  </p>
                  <h3 className="mt-3 text-lg font-bold">{item.title}</h3>
                  <p className="mt-2 text-sm leading-6 text-slate-600">{item.description}</p>
                </article>
              ))}
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
