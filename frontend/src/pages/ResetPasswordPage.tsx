import { type FormEvent, useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';

import { errorMessage } from '../api/http';
import { useAuth } from '../auth/AuthContext';
import { InlineAlert } from '../components/InlineAlert';
import { InlineNotice } from '../components/InlineNotice';
import { PasswordField } from '../components/PasswordField';
import { AuthLayout } from '../layouts/AuthLayout';

export function ResetPasswordPage() {
  const { resetPassword } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [token, setToken] = useState(
    () => new URLSearchParams(location.search).get('token')?.trim() ?? '',
  );
  const [newPassword, setNewPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [complete, setComplete] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(location.search);
    if (params.has('token')) {
      params.delete('token');
      navigate({ pathname: location.pathname, search: params.toString() }, { replace: true });
    }
  }, [location.pathname, location.search, navigate]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (newPassword !== confirmation) {
      setError('Passwords must match.');
      return;
    }

    setSubmitting(true);
    try {
      await resetPassword({ newPassword, token });
      setNewPassword('');
      setConfirmation('');
      setToken('');
      setComplete(true);
      navigate('/reset-password', { replace: true });
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to reset your password. Request a new link.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthLayout>
      <p className="text-sm font-bold text-indigo-700">Secure recovery</p>
      <h1 className="mt-2 text-3xl font-bold tracking-tight text-slate-950 sm:text-4xl">
        Choose a new password
      </h1>
      <p className="mt-3 text-base leading-7 text-slate-600">
        Use a unique passphrase with at least 15 characters.
      </p>

      {complete ? (
        <div className="mt-8 space-y-6">
          <InlineNotice
            message="Your password has been reset. Sign in with the new password to continue."
            tone="success"
          />
          <Link
            className="flex min-h-12 w-full items-center justify-center rounded-xl bg-indigo-600 px-5 py-3 text-base font-bold text-white shadow-lg shadow-indigo-200 transition hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600"
            to="/login"
          >
            Sign in
          </Link>
        </div>
      ) : token ? (
        <form className="mt-8 space-y-5" onSubmit={(event) => void submit(event)}>
          {error ? <InlineAlert message={error} /> : null}

          <div>
            <label className="mb-2 block text-sm font-bold text-slate-800" htmlFor="new-password">
              New password
            </label>
            <PasswordField
              autoComplete="new-password"
              describedBy="new-password-help"
              id="new-password"
              minLength={15}
              onChange={setNewPassword}
              value={newPassword}
            />
            <p className="mt-2 text-sm leading-6 text-slate-500" id="new-password-help">
              At least 15 characters. Do not reuse a password from another service.
            </p>
          </div>

          <div>
            <label
              className="mb-2 block text-sm font-bold text-slate-800"
              htmlFor="confirm-password"
            >
              Confirm new password
            </label>
            <PasswordField
              autoComplete="new-password"
              id="confirm-password"
              minLength={15}
              onChange={setConfirmation}
              value={confirmation}
            />
          </div>

          <button
            className="flex min-h-12 w-full items-center justify-center rounded-xl bg-indigo-600 px-5 py-3 text-base font-bold text-white shadow-lg shadow-indigo-200 transition hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:opacity-65"
            disabled={submitting}
            type="submit"
          >
            {submitting ? 'Resetting password…' : 'Reset password'}
          </button>
        </form>
      ) : (
        <div className="mt-8 space-y-6">
          <InlineAlert message="This reset link is missing or invalid. Request a new one to continue." />
          <Link
            className="flex min-h-12 w-full items-center justify-center rounded-xl border border-slate-300 px-5 py-3 text-base font-bold text-slate-800 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600"
            to="/forgot-password"
          >
            Request a new link
          </Link>
        </div>
      )}
    </AuthLayout>
  );
}
