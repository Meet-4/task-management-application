import { type FormEvent, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';

import { errorMessage } from '../api/http';
import { useAuth } from '../auth/AuthContext';
import { Brand } from '../components/Brand';
import { InlineAlert } from '../components/InlineAlert';
import { PasswordField } from '../components/PasswordField';

type BusyAction = 'devices' | 'password' | null;

export function SecuritySettingsPage() {
  const { changePassword, logoutAllDevices, user } = useAuth();
  const navigate = useNavigate();
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [busyAction, setBusyAction] = useState<BusyAction>(null);
  const [error, setError] = useState<string | null>(null);

  if (!user) {
    return null;
  }

  const submitPassword = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (newPassword !== confirmation) {
      setError('New passwords must match.');
      return;
    }
    if (currentPassword === newPassword) {
      setError('Choose a new password that is different from the current password.');
      return;
    }

    setBusyAction('password');
    try {
      await changePassword({ currentPassword, newPassword });
      navigate('/login', { replace: true });
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to change your password. Please try again.'));
      setBusyAction(null);
    }
  };

  const revokeDevices = async () => {
    setError(null);
    setBusyAction('devices');
    try {
      await logoutAllDevices();
      navigate('/login', { replace: true });
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to sign out your devices. Please try again.'));
      setBusyAction(null);
    }
  };

  return (
    <div className="min-h-svh bg-slate-100 text-slate-950">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-5 py-4 sm:px-8">
          <Brand />
          <Link
            className="min-h-10 rounded-xl border border-slate-300 px-4 py-2 text-sm font-bold text-slate-700 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600"
            to="/app"
          >
            Back to tasks
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-5 py-8 sm:px-8 sm:py-12">
        <p className="text-sm font-bold text-indigo-700">Account settings</p>
        <h1 className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl">Security</h1>
        <p className="mt-3 text-base leading-7 text-slate-600">
          Update credentials and control every signed-in session for {user.email}.
        </p>

        {error ? (
          <div className="mt-6">
            <InlineAlert message={error} />
          </div>
        ) : null}

        <section
          aria-labelledby="change-password-title"
          className="mt-8 rounded-3xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8"
        >
          <h2 className="text-xl font-bold" id="change-password-title">
            Change password
          </h2>
          <p className="mt-2 text-base leading-7 text-slate-600">
            Changing your password signs out every device, including this one.
          </p>

          <form className="mt-6 space-y-5" onSubmit={(event) => void submitPassword(event)}>
            <div>
              <label
                className="mb-2 block text-sm font-bold text-slate-800"
                htmlFor="current-password"
              >
                Current password
              </label>
              <PasswordField
                autoComplete="current-password"
                id="current-password"
                onChange={setCurrentPassword}
                value={currentPassword}
              />
            </div>

            <div>
              <label className="mb-2 block text-sm font-bold text-slate-800" htmlFor="new-password">
                New password
              </label>
              <PasswordField
                autoComplete="new-password"
                describedBy="security-password-help"
                id="new-password"
                minLength={15}
                onChange={setNewPassword}
                value={newPassword}
              />
              <p className="mt-2 text-sm leading-6 text-slate-500" id="security-password-help">
                Use at least 15 characters and avoid passwords used elsewhere.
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
              className="min-h-12 rounded-xl bg-indigo-600 px-5 py-3 text-base font-bold text-white shadow-lg shadow-indigo-200 transition hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:opacity-65"
              disabled={busyAction !== null}
              type="submit"
            >
              {busyAction === 'password' ? 'Changing password…' : 'Change password'}
            </button>
          </form>
        </section>

        <section
          aria-labelledby="session-title"
          className="mt-6 rounded-3xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8"
        >
          <h2 className="text-xl font-bold" id="session-title">
            Active sessions
          </h2>
          <p className="mt-2 text-base leading-7 text-slate-600">
            Revoke every refresh session if a device is lost or you suspect account access you do
            not recognize.
          </p>
          <button
            className="mt-6 min-h-12 rounded-xl border border-rose-300 bg-white px-5 py-3 text-base font-bold text-rose-700 transition hover:bg-rose-50 focus-visible:outline-2 focus-visible:outline-rose-600 disabled:cursor-not-allowed disabled:opacity-65"
            disabled={busyAction !== null}
            onClick={() => void revokeDevices()}
            type="button"
          >
            {busyAction === 'devices' ? 'Signing out devices…' : 'Log out all devices'}
          </button>
        </section>
      </main>
    </div>
  );
}
