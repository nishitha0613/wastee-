import React, { useState } from 'react';
import { Shield, Mail, Lock, AlertCircle, ArrowLeft, ArrowRight, Leaf } from 'lucide-react';
import { authApi, authStorage } from '../services/api';
import { Button, GlassPanel, Input, Badge, Mascot } from './ui';

export default function AdminLogin({ onLoginSuccess, onBackToCitizen }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');

  const handleSubmit = async (e) => {
    e.preventDefault();
    setErrorMessage('');

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setErrorMessage('Please enter a valid administrator email.');
      return;
    }
    if (!password) {
      setErrorMessage('Please enter your password.');
      return;
    }

    setIsLoading(true);
    try {
      const res = await authApi.login({ email: trimmedEmail, password });
      if (!res?.access_token || !res?.user) {
        throw new Error('Authentication failed.');
      }

      if (res.user.role !== 'admin') {
        authStorage.clear();
        setErrorMessage('This account does not have administrator privileges.');
        return;
      }

      onLoginSuccess?.(res.user, res.user.role);
    } catch (err) {
      setErrorMessage(
        err.status === 401
          ? 'Invalid administrator email or password.'
          : err.message || 'Unable to sign in.'
      );
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="auth-split-shell">
      <div className="auth-brand-panel">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div className="brand-logo" style={{ color: 'var(--cream-50)' }}>
            <div className="brand-logo-mark" style={{ border: '1px solid rgba(255,255,255,0.16)' }}>
              <Leaf size={20} />
            </div>
            <span>EcoCycle Operations</span>
          </div>
          <Badge tone="navy" style={{ background: 'rgba(255,255,255,0.12)', color: 'var(--cream-50)' }}>
            <Shield size={13} />
            <span>Admin Portal</span>
          </Badge>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem', maxWidth: 460 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '1.15rem' }}>
            <Mascot state={errorMessage ? 'error' : 'idle'} size={80} />
            <div>
              <span style={{ fontSize: '0.78rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--coral-400)' }}>
                Restricted Municipal Access
              </span>
              <h1 className="heading-display" style={{ color: 'var(--cream-50)', fontSize: 'clamp(1.8rem, 3vw, 2.4rem)', marginTop: '0.35rem' }}>
                Command Center Sign In
              </h1>
            </div>
          </div>
          <p style={{ color: 'var(--text-on-navy-muted)', fontSize: '0.96rem', lineHeight: 1.65 }}>
            Manage pickup dispatch lifecycles, inspect geospatial hotspots, curate model feedback, govern user roles, and review audit logs.
          </p>
        </div>

        <button
          type="button"
          onClick={onBackToCitizen}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '0.45rem',
            color: 'var(--cream-100)',
            fontSize: '0.88rem',
            fontWeight: 600,
            alignSelf: 'flex-start',
          }}
        >
          <ArrowLeft size={15} />
          <span>Back to Citizen Sign In</span>
        </button>
      </div>

      <div className="auth-form-panel">
        <GlassPanel className="auth-form-card">
          <Badge tone="coral" style={{ marginBottom: '0.9rem' }}>
            <Shield size={13} />
            <span>Administrator Authentication</span>
          </Badge>
          <h2 style={{ fontSize: '1.5rem', fontWeight: 800, marginBottom: '0.35rem' }}>
            Admin Sign In
          </h2>
          <p className="text-muted" style={{ fontSize: '0.9rem', marginBottom: '1.35rem' }}>
            Authorized municipal accounts only. Citizen accounts cannot access this portal.
          </p>

          {errorMessage && (
            <div className="ui-alert ui-alert-error" style={{ marginBottom: '1rem' }} role="alert">
              <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <span>{errorMessage}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} style={{ display: 'grid', gap: '1rem' }} noValidate>
            <Input
              label="Administrator Email"
              required
              icon={Mail}
              type="email"
              placeholder="admin@ecocycle.local"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="email"
            />
            <Input
              label="Password"
              required
              icon={Lock}
              type="password"
              placeholder="Enter administrator password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
            />
            <Button
              type="submit"
              variant="primary"
              size="lg"
              loading={isLoading}
              style={{ width: '100%', marginTop: '0.25rem' }}
            >
              <span>Sign In to Admin Suite</span>
              <ArrowRight size={17} />
            </Button>
          </form>

          <div style={{ marginTop: '1.35rem', textAlign: 'center' }}>
            <button
              type="button"
              onClick={onBackToCitizen}
              style={{ color: 'var(--text-secondary)', fontSize: '0.86rem', fontWeight: 600 }}
            >
              Not an administrator? Return to citizen login
            </button>
          </div>
        </GlassPanel>
      </div>
    </div>
  );
}
