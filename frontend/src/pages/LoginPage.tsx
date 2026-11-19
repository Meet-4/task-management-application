import { type FormEvent, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';

import { errorMessage } from '../api/http';
import { useAuth } from '../auth/AuthContext';
import { InlineAlert } from '../components/InlineAlert';
import { PasswordField } from '../components/PasswordField';
import { AuthLayout } from '../layouts/AuthLayout';

interface LocationState {
  from?: string;
}

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login({ email: email.trim(), password });
      const state = location.state as LocationState | null;
      navigate(state?.from?.startsWith('/') ? state.from : '/app', { replace: true });
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to sign in. Please try again.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthLayout>
      <p className="text-sm font-bold text-indigo-700">Welcome back</p>
      <h1 className="mt-2 text-3xl font-bold tracking-tight text-slate-950 sm:text-4xl">
        Sign in to your workspace
      </h1>
      <p className="mt-3 text-base leading-7 text-slate-600">
        Pick up where you left off and keep today moving.
      </p>

      <form className="mt-8 space-y-5" onSubmit={(event) => void submit(event)}>
        {error ? <InlineAlert message={error} /> : null}

        <div>
          <label className="mb-2 block text-sm font-bold text-slate-800" htmlFor="email">
            Email address
          </label>
          <input
            autoComplete="email"
            className="min-h-12 w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-base text-slate-950 shadow-sm transition placeholder:text-slate-400 hover:border-slate-400 focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
            id="email"
            maxLength={254}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="you@example.com"
            required
            type="email"
            value={email}
          />
        </div>

        <div>
          <div className="mb-2 flex items-center justify-between gap-4">
            <label className="block text-sm font-bold text-slate-800" htmlFor="password">
              Password
            </label>
            <span className="text-sm text-slate-500">Up to 128 characters</span>
          </div>
          <PasswordField
            autoComplete="current-password"
            id="password"
            onChange={setPassword}
            value={password}
          />
        </div>

        <button
          className="flex min-h-12 w-full items-center justify-center rounded-xl bg-indigo-600 px-5 py-3 text-base font-bold text-white shadow-lg shadow-indigo-200 transition hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:opacity-65"
          disabled={submitting}
          type="submit"
        >
          {submitting ? 'Signing in…' : 'Sign in'}
        </button>
      </form>

      <p className="mt-7 text-center text-base text-slate-600">
        New to TaskFlow?{' '}
        <Link
          className="font-bold text-indigo-700 underline-offset-4 hover:underline"
          to="/register"
        >
          Create an account
        </Link>
      </p>
    </AuthLayout>
  );
}
