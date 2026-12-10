import React, { useState } from 'react';
import {
  Leaf,
  Camera,
  MapPin,
  BookOpen,
  Mail,
  Lock,
  User,
  LogIn,
  UserPlus,
  AlertCircle,
  CheckCircle2,
  Shield,
  ArrowRight,
} from 'lucide-react';
import { authApi } from '../services/api';
import { Button, GlassPanel, Input, Tabs, Badge, Mascot } from './ui';

export default function LoginRoleSelect({ onLoginSuccess, onGoAdminLogin }) {
  const [activeTab, setActiveTab] = useState('login');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');
  const [successMessage, setSuccessMessage] = useState('');

  const handleSubmit = async (e) => {
    e.preventDefault();
    setErrorMessage('');
    setSuccessMessage('');

    const trimmedEmail = email.trim();
    const trimmedName = name.trim();

    if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setErrorMessage('Please enter a valid email address.');
      return;
    }
    if (!password || password.length < 6) {
      setErrorMessage('Password must be at least 6 characters long.');
      return;
    }
    if (activeTab === 'register' && trimmedName.length < 2) {
      setErrorMessage('Full name must be at least 2 characters long.');
      return;
    }

    setIsLoading(true);
    try {
      if (activeTab === 'register') {
        await authApi.register({
          name: trimmedName,
          email: trimmedEmail,
          password,
        });
        setSuccessMessage('Citizen account created! Signing you in...');
        const loginRes = await authApi.login({ email: trimmedEmail, password });
        if (!loginRes?.access_token) {
          throw new Error('Authentication token not received from server.');
        }
        onLoginSuccess?.(loginRes.user, loginRes.user.role);
      } else {
        const res = await authApi.login({ email: trimmedEmail, password });
        if (!res?.access_token) {
          throw new Error('Authentication token not received from server.');
        }
        setSuccessMessage(`Welcome back, ${res.user?.name || 'Citizen'}!`);
        onLoginSuccess?.(res.user, res.user.role);
      }
    } catch (err) {
      let displayError = err.message || 'Authentication failed. Please check your credentials.';
      if (err.status === 401) {
        displayError = 'Invalid email or password.';
      }
      setErrorMessage(displayError);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="auth-split-shell">
      {/* Left Brand Panel (Deep Navy + Coral Eco-Bot) */}
      <div className="auth-brand-panel">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '1rem' }}>
          <div className="brand-logo" style={{ color: 'var(--cream-50)' }}>
            <div className="brand-logo-mark" style={{ border: '1px solid rgba(255,255,255,0.16)' }}>
              <Leaf size={20} />
            </div>
            <span>EcoCycle</span>
          </div>
          <Badge tone="coral" dot={false}>
            Verity Smart Waste
          </Badge>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem', maxWidth: 480 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '1.15rem' }}>
            <Mascot state={errorMessage ? 'warning' : successMessage ? 'success' : 'idle'} size={84} className="animate-float" />
            <div>
              <span style={{ fontSize: '0.78rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--coral-400)' }}>
                Citizen Waste Assistant
              </span>
              <h1 className="heading-display" style={{ color: 'var(--cream-50)', fontSize: 'clamp(1.85rem, 3vw, 2.5rem)', marginTop: '0.35rem' }}>
                Smarter Sorting. Cleaner Streets.
              </h1>
            </div>
          </div>

          <p style={{ color: 'var(--text-on-navy-muted)', fontSize: '1rem', lineHeight: 1.65 }}>
            Identify materials with calibrated AI, get instant India BBMP bin guidance, pin pickup requests on the map, and track municipal collection in real time.
          </p>

          <div className="auth-feature-list">
            <div className="auth-feature-item">
              <Camera size={18} style={{ color: 'var(--coral-400)', flexShrink: 0 }} />
              <span>AI photo scan + 300-item disposal search</span>
            </div>
            <div className="auth-feature-item">
              <MapPin size={18} style={{ color: 'var(--coral-400)', flexShrink: 0 }} />
              <span>GPS-pinned municipal collection requests</span>
            </div>
            <div className="auth-feature-item">
              <BookOpen size={18} style={{ color: 'var(--coral-400)', flexShrink: 0 }} />
              <span>BBMP Green, Blue, Red & E-Waste stream guide</span>
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.75rem', fontSize: '0.84rem', color: 'var(--text-on-navy-muted)' }}>
          <span>&copy; {new Date().getFullYear()} EcoCycle Platform</span>
          <a
            href="#admin-login"
            onClick={(e) => {
              e.preventDefault();
              onGoAdminLogin?.();
            }}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '0.35rem',
              color: 'var(--coral-400)',
              fontWeight: 600,
            }}
          >
            <Shield size={14} />
            <span>Administrator Sign In</span>
            <ArrowRight size={13} />
          </a>
        </div>
      </div>

      {/* Right Auth Form Panel */}
      <div className="auth-form-panel">
        <GlassPanel className="auth-form-card">
          <div style={{ marginBottom: '1.5rem' }}>
            <Tabs
              activeTab={activeTab}
              onChange={(tab) => {
                setActiveTab(tab);
                setErrorMessage('');
                setSuccessMessage('');
              }}
              tabs={[
                { id: 'login', label: 'Sign In', icon: LogIn },
                { id: 'register', label: 'Create Account', icon: UserPlus },
              ]}
            />
          </div>

          <h2 style={{ fontSize: '1.45rem', fontWeight: 800, marginBottom: '0.35rem' }}>
            {activeTab === 'login' ? 'Welcome back' : 'Join EcoCycle'}
          </h2>
          <p className="text-muted" style={{ fontSize: '0.9rem', marginBottom: '1.25rem' }}>
            {activeTab === 'login'
              ? 'Sign in with your citizen credentials to continue.'
              : 'Create a free citizen account to scan and report waste.'}
          </p>

          {errorMessage && (
            <div className="ui-alert ui-alert-error" style={{ marginBottom: '1rem' }} role="alert">
              <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <span>{errorMessage}</span>
            </div>
          )}

          {successMessage && (
            <div className="ui-alert ui-alert-success" style={{ marginBottom: '1rem' }} role="status">
              <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <span>{successMessage}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} style={{ display: 'grid', gap: '1rem' }} noValidate>
            {activeTab === 'register' && (
              <Input
                label="Full Name"
                required
                icon={User}
                type="text"
                placeholder="Aarav Sharma"
                value={name}
                onChange={(e) => setName(e.target.value)}
                autoComplete="name"
              />
            )}

            <Input
              label="Email Address"
              required
              icon={Mail}
              type="email"
              placeholder="citizen@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="email"
            />

            <Input
              label="Password"
              required
              icon={Lock}
              type="password"
              placeholder="Minimum 6 characters"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete={activeTab === 'login' ? 'current-password' : 'new-password'}
            />

            <Button
              type="submit"
              variant="coral"
              size="lg"
              loading={isLoading}
              style={{ width: '100%', marginTop: '0.35rem' }}
            >
              {activeTab === 'login' ? 'Sign In to EcoCycle' : 'Create Citizen Account'}
              <ArrowRight size={17} />
            </Button>
          </form>

          <div
            style={{
              marginTop: '1.5rem',
              paddingTop: '1.1rem',
              borderTop: '1px solid rgba(15, 23, 42, 0.08)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              fontSize: '0.84rem',
            }}
          >
            <span className="text-muted">Municipal operations team?</span>
            <a
              href="#admin-login"
              onClick={(e) => {
                e.preventDefault();
                onGoAdminLogin?.();
              }}
              style={{ color: 'var(--navy-900)', fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}
            >
              <Shield size={14} />
              <span>Admin Sign In</span>
            </a>
          </div>
        </GlassPanel>
      </div>
    </div>
  );
}
