import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Search } from 'lucide-react';
import { adminApi } from '../../services/api';
import { formatDateTime } from '../../utils/formatters';
import { Badge, Button, GlassPanel, Input, Table } from '../ui';

export default function AdminAuditLog({ onToast }) {
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [actionFilter, setActionFilter] = useState('');
  const [loading, setLoading] = useState(true);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    try {
      const res = await adminApi.getAuditLog({
        page,
        limit: 20,
        action: actionFilter || undefined,
      });
      setRows(res?.items || []);
      setTotal(res?.total || 0);
    } catch (err) {
      onToast?.(err.message || 'Failed to load audit log.');
    } finally {
      setLoading(false);
    }
  }, [page, actionFilter, onToast]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  const columns = [
    { key: 'created_at', label: 'Timestamp', render: (r) => formatDateTime(r.created_at) },
    { key: 'admin_email', label: 'Administrator', render: (r) => r.admin_email || `Admin #${r.admin_id}` },
    { key: 'action', label: 'Action', render: (r) => <Badge tone="navy" dot={false}>{r.action}</Badge> },
    { key: 'target', label: 'Target', render: (r) => `${r.target_type}${r.target_id ? ` #${r.target_id}` : ''}` },
    { key: 'details', label: 'Details', render: (r) => <span className="text-muted" style={{ fontSize: '0.8rem' }}>{r.details || '—'}</span> },
  ];

  return (
    <div style={{ display: 'grid', gap: '1.25rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem' }}>
        <div>
          <h1 className="page-title" style={{ fontSize: '1.75rem' }}>Administrator Audit Log</h1>
          <p className="text-muted" style={{ fontSize: '0.9rem' }}>
            Immutable ledger of administrative mutations, exports, role changes, and feedback reviews.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={loadLogs}>
          <RefreshCw size={14} /> Refresh
        </Button>
      </div>

      <GlassPanel className="admin-filter-bar">
        <div style={{ flex: '1 1 260px' }}>
          <Input
            label="Filter by Action"
            icon={Search}
            placeholder="e.g. accept, reject, deactivate_user, export..."
            value={actionFilter}
            onChange={(e) => { setActionFilter(e.target.value); setPage(1); }}
          />
        </div>
      </GlassPanel>

      <Table
        columns={columns}
        data={rows}
        loading={loading}
        page={page}
        limit={20}
        total={total}
        onPageChange={setPage}
        emptyTitle="No audit entries recorded yet"
      />
    </div>
  );
}
