import { useState } from 'react';

import { errorMessage } from '../api/http';
import { useAuth } from '../auth/AuthContext';
import { Brand } from '../components/Brand';
import { InlineAlert } from '../components/InlineAlert';

const initials = (displayName: string): string =>
  displayName
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join('') || 'U';

export function DashboardPage() {
  const { logout, user } = useAuth();
  const [signingOut, setSigningOut] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!user) {
    return null;
  }

  const signOut = async () => {
    setError(null);
    setSigningOut(true);
    try {
      await logout();
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to sign out. Please try again.'));
      setSigningOut(false);
    }
  };

  return (
    <div className="min-h-svh bg-slate-100 text-slate-950">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-5 py-4 sm:px-8">
          <Brand />
          <div className="flex items-center gap-3">
            <div className="hidden text-right sm:block">
              <p className="text-sm font-bold text-slate-900">{user.displayName}</p>
              <p className="text-sm text-slate-500">{user.email}</p>
            </div>
            <span className="grid size-10 place-items-center rounded-full bg-indigo-100 text-sm font-bold text-indigo-800">
              {initials(user.displayName)}
            </span>
            <button
              className="min-h-10 rounded-xl border border-slate-300 px-4 py-2 text-sm font-bold text-slate-700 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:opacity-60"
              disabled={signingOut}
              onClick={() => void signOut()}
              type="button"
            >
              {signingOut ? 'Signing out…' : 'Sign out'}
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-5 py-10 sm:px-8 sm:py-14">
        {error ? (
          <div className="mb-6 max-w-xl">
            <InlineAlert message={error} />
          </div>
        ) : null}

        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <section className="overflow-hidden rounded-3xl bg-slate-950 p-7 text-white shadow-xl shadow-slate-300/60 sm:p-10">
            <span className="inline-flex rounded-full bg-emerald-400/15 px-3 py-1.5 text-sm font-bold text-emerald-300">
              Session protected
            </span>
            <h1 className="mt-6 max-w-2xl text-3xl font-bold tracking-tight sm:text-4xl">
              Welcome, {user.displayName}.
            </h1>
            <p className="mt-4 max-w-2xl text-base leading-7 text-slate-300 sm:text-lg">
              Your account is connected with a short-lived access token and a rotating, revocable
              refresh session. The complete task dashboard is the next build milestone.
            </p>
          </section>

          <aside className="rounded-3xl border border-slate-200 bg-white p-6 shadow-sm">
            <p className="text-sm font-bold text-slate-500">Authentication milestone</p>
            <p className="mt-2 text-2xl font-bold tracking-tight">Complete</p>
            <div className="mt-6 h-2 overflow-hidden rounded-full bg-slate-100">
              <div className="h-full w-full rounded-full bg-emerald-500" />
            </div>
            <ul className="mt-6 space-y-3 text-sm text-slate-600">
              {['Protected routing', 'Automatic session restore', 'Secure sign out'].map((item) => (
                <li className="flex items-center gap-3" key={item}>
                  <span className="grid size-5 place-items-center rounded-full bg-emerald-100 text-xs font-bold text-emerald-700">
                    ✓
                  </span>
                  {item}
                </li>
              ))}
            </ul>
          </aside>
        </div>
      </main>
    </div>
  );
}
