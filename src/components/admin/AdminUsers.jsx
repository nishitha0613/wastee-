import React, { useCallback, useEffect, useState } from 'react';
import { Search, RefreshCw, ShieldCheck, UserX, UserCheck } from 'lucide-react';
import { adminApi } from '../../services/api';
import { formatDate } from '../../utils/formatters';
import { Badge, Button, GlassPanel, Input, Modal, Select, Table } from '../ui';

export default function AdminUsers({ currentUser, onToast }) {
  const [users, setUsers] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState('All');
  const [activeFilter, setActiveFilter] = useState('All');
  const [loading, setLoading] = useState(true);
  const [confirmAction, setConfirmAction] = useState(null);
  const [busy, setBusy] = useState(false);

  const loadUsers = useCallback(async () => {
    setLoading(true);
    try {
      const res = await adminApi.getUsers({
        page,
        limit: 15,
        search: search || undefined,
        role: roleFilter === 'All' ? undefined : roleFilter,
        is_active: activeFilter === 'All' ? undefined : activeFilter === 'active',
      });
      setUsers(res?.items || []);
      setTotal(res?.total || 0);
    } catch (err) {
      onToast?.(err.message || 'Failed to load users.');
    } finally {
      setLoading(false);
    }
  }, [page, search, roleFilter, activeFilter, onToast]);

  useEffect(() => {
    loadUsers();
  }, [loadUsers]);

  const executeConfirm = async () => {
    if (!confirmAction) return;
    setBusy(true);
    try {
      if (confirmAction.type === 'role') {
        const updated = await adminApi.updateUserRole(confirmAction.user.id, confirmAction.nextRole);
        setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
        onToast?.(`Updated ${updated.email} role to ${updated.role}.`);
      } else if (confirmAction.type === 'active') {
        const updated = await adminApi.toggleUserActive(confirmAction.user.id, confirmAction.nextActive);
        setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
        onToast?.(`${updated.email} is now ${updated.is_active ? 'active' : 'deactivated'}.`);
      }
      setConfirmAction(null);
    } catch (err) {
      onToast?.(err.message || 'Action failed.');
    } finally {
      setBusy(false);
    }
  };

  const columns = [
    {
      key: 'name',
      label: 'User',
      render: (u) => (
        <div>
          <div style={{ fontWeight: 700 }}>{u.name}</div>
          <div className="text-muted" style={{ fontSize: '0.8rem' }}>{u.email}</div>
        </div>
      ),
    },
    {
      key: 'role',
      label: 'Role',
      render: (u) => <Badge tone={u.role === 'admin' ? 'coral' : 'navy'}>{u.role}</Badge>,
    },
    {
      key: 'is_active',
      label: 'Status',
      render: (u) => <Badge tone={u.is_active ? 'eco' : 'danger'}>{u.is_active ? 'Active' : 'Deactivated'}</Badge>,
    },
    {
      key: 'activity',
      label: 'Activity',
      render: (u) => (
        <span style={{ fontSize: '0.84rem' }}>
          {u.reports_count} scans · {u.requests_count} pickups
        </span>
      ),
    },
    { key: 'created_at', label: 'Joined', render: (u) => formatDate(u.created_at) },
    {
      key: 'actions',
      label: 'Actions',
      render: (u) => {
        const isSelf = currentUser?.id === u.id;
        return (
          <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
            <Button
              size="sm"
              variant="secondary"
              disabled={isSelf}
              onClick={() =>
                setConfirmAction({
                  type: 'role',
                  user: u,
                  nextRole: u.role === 'admin' ? 'user' : 'admin',
                })
              }
            >
              <ShieldCheck size={13} />
              <span>{u.role === 'admin' ? 'Demote' : 'Promote'}</span>
            </Button>
            <Button
              size="sm"
              variant={u.is_active ? 'danger' : 'eco'}
              disabled={isSelf}
              onClick={() =>
                setConfirmAction({
                  type: 'active',
                  user: u,
                  nextActive: !u.is_active,
                })
              }
            >
              {u.is_active ? <UserX size={13} /> : <UserCheck size={13} />}
              <span>{u.is_active ? 'Deactivate' : 'Reactivate'}</span>
            </Button>
          </div>
        );
      },
    },
  ];

  return (
    <div style={{ display: 'grid', gap: '1.25rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem' }}>
        <div>
          <h1 className="page-title" style={{ fontSize: '1.75rem' }}>Users & Role Governance</h1>
          <p className="text-muted" style={{ fontSize: '0.9rem' }}>
            Manage citizen and administrator accounts, inspect activity counts, and suspend compromised accounts.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={loadUsers}>
          <RefreshCw size={14} /> Refresh
        </Button>
      </div>

      <GlassPanel className="admin-filter-bar">
        <div style={{ flex: '1 1 220px' }}>
          <Input
            label="Search"
            icon={Search}
            placeholder="Search by name or email..."
            value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(1); }}
          />
        </div>
        <div style={{ minWidth: 140 }}>
          <Select
            label="Role"
            value={roleFilter}
            onChange={(e) => { setRoleFilter(e.target.value); setPage(1); }}
            options={['All', 'user', 'admin']}
          />
        </div>
        <div style={{ minWidth: 150 }}>
          <Select
            label="Account State"
            value={activeFilter}
            onChange={(e) => { setActiveFilter(e.target.value); setPage(1); }}
            options={[
              { label: 'All', value: 'All' },
              { label: 'Active', value: 'active' },
              { label: 'Deactivated', value: 'inactive' },
            ]}
          />
        </div>
      </GlassPanel>

      <Table
        columns={columns}
        data={users}
        loading={loading}
        page={page}
        limit={15}
        total={total}
        onPageChange={setPage}
        emptyTitle="No users found"
      />

      <Modal
        open={Boolean(confirmAction)}
        onClose={() => setConfirmAction(null)}
        title="Confirm Account Change"
        subtitle={confirmAction ? confirmAction.user.email : ''}
      >
        {confirmAction && (
          <div style={{ display: 'grid', gap: '1rem' }}>
            <p style={{ fontSize: '0.92rem' }}>
              {confirmAction.type === 'role'
                ? `Change role for ${confirmAction.user.name} from "${confirmAction.user.role}" to "${confirmAction.nextRole}"?`
                : `${confirmAction.nextActive ? 'Reactivate' : 'Deactivate'} account for ${confirmAction.user.name}? Deactivated accounts cannot sign in or use existing tokens.`}
            </p>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.6rem' }}>
              <Button variant="secondary" onClick={() => setConfirmAction(null)}>Cancel</Button>
              <Button
                variant={confirmAction.type === 'active' && !confirmAction.nextActive ? 'danger' : 'primary'}
                loading={busy}
                onClick={executeConfirm}
              >
                Confirm
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
