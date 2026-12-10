import { useState } from 'react';
import {
  LayoutDashboard,
  ClipboardList,
  Camera,
  MapPin,
  BarChart3,
  Users,
  Cpu,
  History,
  Menu,
  X,
  Bell,
  Search,
  ChevronLeft,
  ChevronRight,
  LogOut,
  KeyRound,
  Leaf,
  ChevronDown,
} from 'lucide-react';
import { authApi } from '../../services/api';
import { Button, Drawer, Input, Modal } from '../ui';

const NAV_ITEMS = [
  { key: 'overview', label: 'Overview', icon: LayoutDashboard },
  { key: 'requests', label: 'Requests', icon: ClipboardList },
  { key: 'reports', label: 'Reports', icon: Camera },
  { key: 'map', label: 'Waste Map', icon: MapPin },
  { key: 'analytics', label: 'Analytics', icon: BarChart3 },
  { key: 'users', label: 'Users', icon: Users },
  { key: 'feedback', label: 'Feedback & Model', icon: Cpu },
  { key: 'audit', label: 'Audit Log', icon: History },
];

function SidebarContent({
  isMobile = false,
  collapsed,
  activeSection,
  submittedCount,
  onToggleCollapse,
  onCloseMobile,
  onNav,
  onOpenPassword,
  onLogout,
}) {
  return (
    <>
      <div className="admin-sidebar-header">
        <div className="brand-logo" style={{ color: 'var(--cream-50)' }}>
          <div className="brand-logo-mark">
            <Leaf size={18} />
          </div>
          {(!collapsed || isMobile) && <span style={{ fontSize: '1.05rem' }}>EcoCycle Admin</span>}
        </div>
        {!isMobile ? (
          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            style={{ color: 'var(--text-on-navy-muted)', padding: '0.25rem' }}
          >
            {collapsed ? <ChevronRight size={18} /> : <ChevronLeft size={18} />}
          </button>
        ) : (
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Close sidebar"
            style={{ color: 'var(--cream-50)', padding: '0.25rem' }}
          >
            <X size={20} />
          </button>
        )}
      </div>

      <nav className="admin-sidebar-nav" aria-label="Administrator Sections">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activeSection === item.key;
          return (
            <button
              key={item.key}
              type="button"
              className={`admin-nav-btn ${active ? 'active' : ''}`}
              onClick={() => onNav(item.key)}
              title={collapsed && !isMobile ? item.label : undefined}
            >
              <Icon size={18} style={{ flexShrink: 0 }} />
              {(!collapsed || isMobile) && <span>{item.label}</span>}
              {(!collapsed || isMobile) && item.key === 'requests' && submittedCount > 0 && (
                <span
                  style={{
                    marginLeft: 'auto',
                    background: active ? 'rgba(255,255,255,0.22)' : 'var(--coral-600)',
                    color: '#fff',
                    fontSize: '0.72rem',
                    padding: '0.1rem 0.45rem',
                    borderRadius: 999,
                  }}
                >
                  {submittedCount}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      <div className="admin-sidebar-footer">
        <button type="button" className="admin-nav-btn" onClick={onOpenPassword}>
          <KeyRound size={17} style={{ flexShrink: 0 }} />
          {(!collapsed || isMobile) && <span>Settings / Password</span>}
        </button>
        <button type="button" className="admin-nav-btn" onClick={onLogout}>
          <LogOut size={17} style={{ flexShrink: 0 }} />
          {(!collapsed || isMobile) && <span>Sign Out</span>}
        </button>
      </div>
    </>
  );
}

export default function AdminLayout({
  activeSection,
  onSelectSection,
  currentUser,
  onLogout,
  submittedCount = 0,
  globalSearch = '',
  onGlobalSearch,
  onToast,
  children,
}) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [pwModalOpen, setPwModalOpen] = useState(false);
  const [pwForm, setPwForm] = useState({ current: '', next: '', confirm: '' });
  const [pwError, setPwError] = useState('');
  const [pwBusy, setPwBusy] = useState(false);

  const handleNav = (key) => {
    onSelectSection?.(key);
    setMobileOpen(false);
  };

  const handlePasswordSubmit = async (e) => {
    e.preventDefault();
    setPwError('');
    if (pwForm.next.length < 8) {
      setPwError('New password must be at least 8 characters.');
      return;
    }
    if (pwForm.next !== pwForm.confirm) {
      setPwError('New passwords do not match.');
      return;
    }
    setPwBusy(true);
    try {
      await authApi.changePassword({
        current_password: pwForm.current,
        new_password: pwForm.next,
      });
      setPwModalOpen(false);
      setPwForm({ current: '', next: '', confirm: '' });
      onToast?.('Password updated successfully.');
    } catch (err) {
      setPwError(err.message || 'Unable to update password.');
    } finally {
      setPwBusy(false);
    }
  };

  return (
    <div className="admin-shell">
      <aside className={`admin-sidebar ${collapsed ? 'collapsed' : ''}`}>
        <SidebarContent
          collapsed={collapsed}
          activeSection={activeSection}
          submittedCount={submittedCount}
          onToggleCollapse={() => setCollapsed((v) => !v)}
          onCloseMobile={() => setMobileOpen(false)}
          onNav={handleNav}
          onOpenPassword={() => setPwModalOpen(true)}
          onLogout={onLogout}
        />
      </aside>

      <Drawer open={mobileOpen} onClose={() => setMobileOpen(false)} title="Navigation">
        <div className="admin-mobile-sidebar" style={{ borderRadius: 'var(--radius-md)' }}>
          <SidebarContent
            isMobile
            collapsed={false}
            activeSection={activeSection}
            submittedCount={submittedCount}
            onToggleCollapse={() => {}}
            onCloseMobile={() => setMobileOpen(false)}
            onNav={handleNav}
            onOpenPassword={() => {
              setMobileOpen(false);
              setPwModalOpen(true);
            }}
            onLogout={onLogout}
          />
        </div>
      </Drawer>

      <div className="admin-main-col">
        <header className="admin-topbar">
          <button
            type="button"
            className="mobile-menu-toggle"
            onClick={() => setMobileOpen(true)}
            aria-label="Open admin menu"
          >
            <Menu size={20} />
          </button>

          <div className="admin-topbar-search">
            <Input
              icon={Search}
              placeholder="Search requests by citizen, location, or waste..."
              value={globalSearch}
              onChange={(e) => {
                onGlobalSearch?.(e.target.value);
                if (activeSection !== 'requests') onSelectSection?.('requests');
              }}
              aria-label="Quick search collection requests"
            />
          </div>

          <div className="admin-topbar-right">
            <button
              type="button"
              className="admin-notif-btn"
              onClick={() => onSelectSection?.('requests')}
              aria-label={`${submittedCount} submitted requests awaiting review`}
              title="New submitted requests"
            >
              <Bell size={18} />
              {submittedCount > 0 && <span className="admin-notif-badge">{submittedCount}</span>}
            </button>

            <div className="admin-profile-menu-wrap">
              <button
                type="button"
                className="user-chip"
                onClick={() => setProfileOpen((v) => !v)}
                aria-expanded={profileOpen}
              >
                <span className="user-chip-dot" />
                <span>{currentUser?.name || 'Admin'}</span>
                <ChevronDown size={14} />
              </button>

              {profileOpen && (
                <div className="admin-profile-dropdown">
                  <div style={{ padding: '0.4rem 0.75rem 0.6rem', borderBottom: '1px solid rgba(15,23,42,0.08)' }}>
                    <div style={{ fontSize: '0.84rem', fontWeight: 700 }}>{currentUser?.name}</div>
                    <div className="text-muted" style={{ fontSize: '0.76rem' }}>{currentUser?.email}</div>
                  </div>
                  <button
                    type="button"
                    className="admin-dropdown-item"
                    onClick={() => {
                      setProfileOpen(false);
                      setPwModalOpen(true);
                    }}
                  >
                    <KeyRound size={15} />
                    <span>Change Password</span>
                  </button>
                  <button
                    type="button"
                    className="admin-dropdown-item"
                    style={{ color: 'var(--red-700)' }}
                    onClick={() => {
                      setProfileOpen(false);
                      onLogout?.();
                    }}
                  >
                    <LogOut size={15} />
                    <span>Sign Out</span>
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="admin-content">{children}</main>
      </div>

      <Modal
        open={pwModalOpen}
        onClose={() => setPwModalOpen(false)}
        title="Update Administrator Password"
        subtitle="Use at least 8 characters with mixed letters and numbers."
      >
        <form onSubmit={handlePasswordSubmit} style={{ display: 'grid', gap: '0.9rem' }}>
          {pwError && <div className="ui-alert ui-alert-error">{pwError}</div>}
          <Input
            label="Current Password"
            type="password"
            required
            value={pwForm.current}
            onChange={(e) => setPwForm((p) => ({ ...p, current: e.target.value }))}
          />
          <Input
            label="New Password"
            type="password"
            required
            value={pwForm.next}
            onChange={(e) => setPwForm((p) => ({ ...p, next: e.target.value }))}
          />
          <Input
            label="Confirm New Password"
            type="password"
            required
            value={pwForm.confirm}
            onChange={(e) => setPwForm((p) => ({ ...p, confirm: e.target.value }))}
          />
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.6rem', marginTop: '0.5rem' }}>
            <Button type="button" variant="secondary" onClick={() => setPwModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={pwBusy}>
              Save Password
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
