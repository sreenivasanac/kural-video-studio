import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Fingerprint, Lock, ArrowLeft } from 'lucide-react';
import { createKuralApiClient, KuralApiError } from '@kural/shared-types';
import { KuralMark } from '@kural/ui';
import { getPasskeyAssertion, isWebAuthnSupported } from '../lib/webauthn';

export function LoginPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const returnTo = searchParams.get('next') || '/app';

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [passkeySubmitting, setPasskeySubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [passkeyNotice, setPasskeyNotice] = useState<string | null>(null);

  async function handlePasskeySignIn() {
    setError(null);
    setPasskeyNotice(null);
    if (!isWebAuthnSupported()) {
      setPasskeyNotice(
        'This browser does not support WebAuthn Passkeys. Use email and password instead.',
      );
      return;
    }
    setPasskeySubmitting(true);
    try {
      const api = createKuralApiClient('');
      const opts = await api.beginPasskeyLogin(email.trim() || undefined);
      const assertion = await getPasskeyAssertion(opts.public_key);
      await api.finishPasskeyLogin(opts.challenge_id, assertion);
      navigate(returnTo, { replace: true });
    } catch (err) {
      if (err instanceof DOMException && err.name === 'NotAllowedError') {
        setPasskeyNotice('Passkey sign-in was cancelled or timed out.');
      } else if (err instanceof KuralApiError) {
        if (err.status === 401) {
          setPasskeyNotice(
            'No matching passkey is registered yet. Sign in with password and add one in Settings.',
          );
        } else {
          setPasskeyNotice(err.message);
        }
      } else {
        setPasskeyNotice(
          'Could not reach the passkey sign-in service. Start kural_api or use offline sample mode.',
        );
      }
    } finally {
      setPasskeySubmitting(false);
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const api = createKuralApiClient('');
      await api.login(email.trim(), password);
      navigate(returnTo, { replace: true });
    } catch (err) {
      if (err instanceof KuralApiError) {
        if (err.status === 401 || err.status === 403) {
          setError('Invalid email or password. Check your Kural admin credentials and try again.');
        } else {
          setError(err.message);
        }
      } else {
        setError(
          'Backend API at /api/auth/login is unreachable right now. Start kural_api or explore Studio in sample mode.',
        );
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      style={{
        minHeight: '100vh',
        background: 'var(--ground)',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'center',
        alignItems: 'center',
        padding: '24px 16px',
      }}
    >
      <div style={{ width: '100%', maxWidth: '420px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <Link
          to="/"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '6px',
            fontSize: '13px',
            color: 'var(--ink-secondary)',
            textDecoration: 'none',
          }}
        >
          <ArrowLeft size={14} aria-hidden="true" />
          Back to Kural Video Studio
        </Link>

        <div className="kural-panel" style={{ padding: '24px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '20px' }}>
            <span className="brand-mark-box" style={{ width: '36px', height: '36px' }}>
              <KuralMark size={18} />
            </span>
            <div>
              <h1 style={{ margin: 0, fontSize: '19px', fontWeight: 600, letterSpacing: '-0.02em' }}>
                Sign in to Studio
              </h1>
              <div style={{ fontSize: '12.5px', color: 'var(--ink-muted)' }}>
                kural.pragnyalabs.com
              </div>
            </div>
          </div>

          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <label htmlFor="login-email" style={{ fontSize: '13px', fontWeight: 500 }}>
                Email address
              </label>
              <input
                id="login-email"
                type="email"
                className="kural-field"
                autoComplete="username"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="owner@pragnyalabs.com"
              />
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <label htmlFor="login-password" style={{ fontSize: '13px', fontWeight: 500 }}>
                Password
              </label>
              <input
                id="login-password"
                type="password"
                className="kural-field"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
              />
            </div>

            {error && (
              <div
                role="alert"
                style={{
                  padding: '10px 12px',
                  borderRadius: 'var(--radius-md)',
                  border: '1px solid var(--warn-border)',
                  background: 'var(--warn-soft)',
                  color: 'var(--warn)',
                  fontSize: '13px',
                  lineHeight: 1.45,
                }}
              >
                {error}
              </div>
            )}

            <button
              type="submit"
              className="kural-btn-primary"
              disabled={submitting}
              style={{ width: '100%', minHeight: '42px', marginTop: '4px' }}
            >
              <Lock size={15} aria-hidden="true" />
              {submitting ? 'Signing in…' : 'Sign in'}
            </button>
          </form>

          <div
            style={{
              margin: '18px 0',
              borderTop: '1px solid var(--border)',
              paddingTop: '16px',
              display: 'flex',
              flexDirection: 'column',
              gap: '10px',
            }}
          >
            <button
              type="button"
              className="kural-btn-outline"
              disabled={passkeySubmitting}
              style={{ width: '100%', minHeight: '42px' }}
              onClick={() => void handlePasskeySignIn()}
            >
              <Fingerprint size={16} aria-hidden="true" />
              {passkeySubmitting
                ? 'Waiting for Passkey…'
                : 'Sign in with Passkey (Touch ID / Face ID)'}
            </button>

            {passkeyNotice && (
              <div style={{ fontSize: '12.5px', color: 'var(--ink-secondary)', lineHeight: 1.45 }}>
                {passkeyNotice}
              </div>
            )}

            <Link
              to="/app"
              className="kural-btn-ghost"
              style={{ width: '100%', minHeight: '40px', textDecoration: 'none' }}
            >
              Continue with offline sample data
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
