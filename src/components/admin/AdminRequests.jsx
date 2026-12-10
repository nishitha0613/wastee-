import React, { useCallback, useEffect, useState } from 'react';
import {
  Check,
  Calendar,
  Truck,
  CheckCircle2,
  Ban,
  Download,
  RefreshCw,
  Search,
} from 'lucide-react';
import { adminApi, getImageUrl, wasteApi } from '../../services/api';
import { formatDate, formatDateTime } from '../../utils/formatters';
import {
  Badge,
  Button,
  DatePicker,
  Drawer,
  GlassPanel,
  Input,
  Modal,
  Select,
  StatusPill,
  Stepper,
  Table,
  Textarea,
} from '../ui';

export default function AdminRequests({ externalSearch = '', onToast, onStatsChange }) {
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [limit] = useState(10);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState(externalSearch);
  const [statusFilter, setStatusFilter] = useState('All');
  const [wasteFilter, setWasteFilter] = useState('All');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [selectedIds, setSelectedIds] = useState([]);
  const [activeRow, setActiveRow] = useState(null);
  const [linkedReport, setLinkedReport] = useState(null);
  const [scheduleTarget, setScheduleTarget] = useState(null);
  const [scheduleDate, setScheduleDate] = useState('');
  const [rejectTarget, setRejectTarget] = useState(null);
  const [rejectReason, setRejectReason] = useState('');
  const [busyId, setBusyId] = useState(null);

  useEffect(() => {
    setSearch(externalSearch);
    setPage(1);
  }, [externalSearch]);

  const loadRequests = useCallback(async () => {
    setLoading(true);
    try {
      const res = await adminApi.getCollectionRequests({
        status: statusFilter,
        waste_type: wasteFilter,
        from_date: fromDate || undefined,
        to_date: toDate || undefined,
        search: search || undefined,
        page,
        limit,
      });
      setRows(res?.items || []);
      setTotal(res?.total || 0);
      setSelectedIds([]);
      const stats = await adminApi.getCollectionStats().catch(() => null);
      if (stats) onStatsChange?.(stats);
    } catch (err) {
      onToast?.(err.message || 'Failed to load collection requests.');
    } finally {
      setLoading(false);
    }
  }, [statusFilter, wasteFilter, fromDate, toDate, search, page, limit, onToast, onStatsChange]);

  useEffect(() => {
    loadRequests();
  }, [loadRequests]);

  const openDrawer = async (row) => {
    setActiveRow(row);
    setLinkedReport(null);
    if (row.waste_report_id) {
      try {
        const wr = await wasteApi.getReportById(row.waste_report_id);
        setLinkedReport(wr);
      } catch {
        setLinkedReport(null);
      }
    }
  };

  const applyTransition = async (row, actionFn, nextStatus, extraMsg) => {
    const prevRows = rows;
    setBusyId(row.id);
    setRows((cur) => cur.map((r) => (r.id === row.id ? { ...r, status: nextStatus } : r)));
    if (activeRow?.id === row.id) {
      setActiveRow((cur) => ({ ...cur, status: nextStatus }));
    }
    try {
      const updated = await actionFn();
      setRows((cur) => cur.map((r) => (r.id === row.id ? updated : r)));
      if (activeRow?.id === row.id) setActiveRow(updated);
      onToast?.(extraMsg || `Request CR-${row.id} moved to ${nextStatus}.`);
      const stats = await adminApi.getCollectionStats().catch(() => null);
      if (stats) onStatsChange?.(stats);
    } catch (err) {
      setRows(prevRows);
      if (activeRow?.id === row.id) setActiveRow(row);
      onToast?.(err.message || 'Transition failed.');
    } finally {
      setBusyId(null);
    }
  };

  const handleScheduleSubmit = async (e) => {
    e.preventDefault();
    if (!scheduleDate || !scheduleTarget) return;
    const iso = new Date(scheduleDate).toISOString();
    const target = scheduleTarget;
    setScheduleTarget(null);
    await applyTransition(
      target,
      () => adminApi.scheduleRequest(target.id, iso),
      'scheduled',
      `Request CR-${target.id} scheduled.`
    );
  };

  const handleRejectSubmit = async (e) => {
    e.preventDefault();
    if (!rejectReason.trim() || !rejectTarget) return;
    const target = rejectTarget;
    const reason = rejectReason.trim();
    setRejectTarget(null);
    setRejectReason('');
    await applyTransition(
      target,
      () => adminApi.rejectRequest(target.id, reason),
      'rejected',
      `Request CR-${target.id} rejected.`
    );
  };

  const handleBulkAccept = async () => {
    const eligible = rows.filter((r) => selectedIds.includes(r.id) && r.status === 'submitted');
    if (eligible.length === 0) return;
    for (const r of eligible) {
      await applyTransition(r, () => adminApi.acceptRequest(r.id), 'accepted');
    }
    setSelectedIds([]);
  };

  const handleCsvExport = async () => {
    try {
      await adminApi.exportRequestsCsv({
        status: statusFilter,
        waste_type: wasteFilter,
        from_date: fromDate || undefined,
        to_date: toDate || undefined,
        search: search || undefined,
      });
      onToast?.('Exported collection requests CSV.');
    } catch (err) {
      onToast?.(err.message || 'CSV export failed.');
    }
  };

  const columns = [
    {
      key: 'select',
      label: '',
      render: (r) =>
        r.status === 'submitted' ? (
          <input
            type="checkbox"
            checked={selectedIds.includes(r.id)}
            aria-label={`Select CR-${r.id}`}
            onClick={(e) => e.stopPropagation()}
            onChange={(e) => {
              setSelectedIds((prev) =>
                e.target.checked ? [...prev, r.id] : prev.filter((id) => id !== r.id)
              );
            }}
          />
        ) : null,
    },
    { key: 'id', label: 'ID', render: (r) => <strong>CR-{r.id}</strong> },
    {
      key: 'citizen',
      label: 'Citizen',
      render: (r) => (
        <div>
          <div style={{ fontWeight: 600 }}>{r.user?.name || `User #${r.user_id}`}</div>
          <div className="text-muted" style={{ fontSize: '0.78rem' }}>{r.user?.email || ''}</div>
        </div>
      ),
    },
    { key: 'waste_type', label: 'Waste', render: (r) => <Badge tone="navy" dot={false}>{r.waste_type}</Badge> },
    { key: 'location', label: 'Location', render: (r) => <span>{r.location}</span> },
    { key: 'status', label: 'Status', render: (r) => <StatusPill status={r.status} /> },
    { key: 'requested_at', label: 'Submitted', render: (r) => formatDate(r.requested_at) },
    {
      key: 'actions',
      label: 'Actions',
      render: (r) => (
        <div style={{ display: 'flex', gap: '0.35rem' }} onClick={(e) => e.stopPropagation()}>
          {r.status === 'submitted' && (
            <>
              <Button
                size="sm"
                variant="eco"
                loading={busyId === r.id}
                onClick={() => applyTransition(r, () => adminApi.acceptRequest(r.id), 'accepted')}
              >
                <Check size={13} /> Accept
              </Button>
              <Button
                size="sm"
                variant="danger"
                onClick={() => {
                  setRejectTarget(r);
                  setRejectReason('');
                }}
              >
                <Ban size={13} /> Reject
              </Button>
            </>
          )}
          {r.status === 'accepted' && (
            <Button
              size="sm"
              variant="coral"
              onClick={() => {
                setScheduleTarget(r);
                setScheduleDate('');
              }}
            >
              <Calendar size={13} /> Schedule
            </Button>
          )}
          {r.status === 'scheduled' && (
            <Button
              size="sm"
              variant="primary"
              loading={busyId === r.id}
              onClick={() => applyTransition(r, () => adminApi.collectRequest(r.id), 'collected')}
            >
              <Truck size={13} /> Collect
            </Button>
          )}
          {r.status === 'collected' && (
            <Button
              size="sm"
              variant="eco"
              loading={busyId === r.id}
              onClick={() => applyTransition(r, () => adminApi.completeRequest(r.id), 'completed')}
            >
              <CheckCircle2 size={13} /> Complete
            </Button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div style={{ display: 'grid', gap: '1.25rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem' }}>
        <div>
          <h1 className="page-title" style={{ fontSize: '1.75rem' }}>Collection Requests</h1>
          <p className="text-muted" style={{ fontSize: '0.9rem' }}>
            Triage, schedule, collect, complete, or reject pickup requests with full audit logging.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          {selectedIds.length > 0 && (
            <Button variant="eco" size="sm" onClick={handleBulkAccept}>
              <Check size={14} /> Bulk Accept ({selectedIds.length})
            </Button>
          )}
          <Button variant="secondary" size="sm" onClick={handleCsvExport}>
            <Download size={14} /> Export CSV
          </Button>
          <Button variant="secondary" size="sm" onClick={loadRequests}>
            <RefreshCw size={14} /> Refresh
          </Button>
        </div>
      </div>

      <GlassPanel className="admin-filter-bar">
        <div style={{ flex: '1 1 220px' }}>
          <Input
            label="Search"
            icon={Search}
            placeholder="Name, email, location..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
        </div>
        <div style={{ minWidth: 150 }}>
          <Select
            label="Status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            options={['All', 'submitted', 'accepted', 'scheduled', 'collected', 'completed', 'rejected']}
          />
        </div>
        <div style={{ minWidth: 150 }}>
          <Select
            label="Category"
            value={wasteFilter}
            onChange={(e) => {
              setWasteFilter(e.target.value);
              setPage(1);
            }}
            options={['All', 'Organic', 'Plastic', 'Paper', 'Glass', 'Metal', 'E-Waste', 'Hazardous', 'Other']}
          />
        </div>
        <div style={{ minWidth: 150 }}>
          <DatePicker
            label="From"
            value={fromDate}
            onChange={(e) => {
              setFromDate(e.target.value);
              setPage(1);
            }}
          />
        </div>
        <div style={{ minWidth: 150 }}>
          <DatePicker
            label="To"
            value={toDate}
            onChange={(e) => {
              setToDate(e.target.value);
              setPage(1);
            }}
          />
        </div>
      </GlassPanel>

      <Table
        columns={columns}
        data={rows}
        loading={loading}
        onRowClick={openDrawer}
        page={page}
        limit={limit}
        total={total}
        onPageChange={setPage}
        emptyTitle="No collection requests match your filters"
      />

      <Drawer
        open={Boolean(activeRow)}
        onClose={() => setActiveRow(null)}
        title={activeRow ? `Collection Request CR-${activeRow.id}` : ''}
        subtitle={activeRow ? `${activeRow.waste_type} · ${activeRow.location}` : ''}
      >
        {activeRow && (
          <div style={{ display: 'grid', gap: '1rem' }}>
            <Stepper status={activeRow.status} />
            {linkedReport?.image_path && (
              <img
                src={getImageUrl(linkedReport.image_path)}
                alt={activeRow.waste_type}
                style={{ width: '100%', maxHeight: 220, objectFit: 'cover', borderRadius: 'var(--radius-md)' }}
              />
            )}
            <div style={{ display: 'grid', gap: '0.45rem', fontSize: '0.9rem' }}>
              <div><strong>Citizen:</strong> {activeRow.user?.name || `User #${activeRow.user_id}`} ({activeRow.user?.email || '—'})</div>
              <div><strong>Quantity:</strong> {activeRow.quantity || 'Not specified'}</div>
              <div>
                <strong>Location:</strong> {activeRow.location}
                {activeRow.lat != null && activeRow.lng != null && (
                  <span className="text-muted"> ({activeRow.lat.toFixed(4)}, {activeRow.lng.toFixed(4)})</span>
                )}
              </div>
              <div><strong>Notes:</strong> {activeRow.additional_notes || 'None'}</div>
              {activeRow.scheduled_date && <div><strong>Scheduled:</strong> {formatDateTime(activeRow.scheduled_date)}</div>}
              {activeRow.completed_at && <div><strong>Completed:</strong> {formatDateTime(activeRow.completed_at)}</div>}
              {activeRow.rejection_reason && (
                <div className="ui-alert ui-alert-error">
                  <span><strong>Rejection Reason:</strong> {activeRow.rejection_reason}</span>
                </div>
              )}
              {linkedReport?.guidance?.primary_method && (
                <div className="ui-alert ui-alert-success">
                  <span><strong>Guidance:</strong> {linkedReport.guidance.primary_method}</span>
                </div>
              )}
            </div>

            <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap', paddingTop: '0.5rem' }}>
              {activeRow.status === 'submitted' && (
                <>
                  <Button variant="eco" onClick={() => applyTransition(activeRow, () => adminApi.acceptRequest(activeRow.id), 'accepted')}>
                    <Check size={15} /> Accept Request
                  </Button>
                  <Button variant="danger" onClick={() => { setRejectTarget(activeRow); setRejectReason(''); }}>
                    <Ban size={15} /> Reject
                  </Button>
                </>
              )}
              {activeRow.status === 'accepted' && (
                <Button variant="coral" onClick={() => { setScheduleTarget(activeRow); setScheduleDate(''); }}>
                  <Calendar size={15} /> Schedule Pickup
                </Button>
              )}
              {activeRow.status === 'scheduled' && (
                <Button variant="primary" onClick={() => applyTransition(activeRow, () => adminApi.collectRequest(activeRow.id), 'collected')}>
                  <Truck size={15} /> Mark Collected
                </Button>
              )}
              {activeRow.status === 'collected' && (
                <Button variant="eco" onClick={() => applyTransition(activeRow, () => adminApi.completeRequest(activeRow.id), 'completed')}>
                  <CheckCircle2 size={15} /> Mark Completed
                </Button>
              )}
            </div>
          </div>
        )}
      </Drawer>

      <Modal
        open={Boolean(scheduleTarget)}
        onClose={() => setScheduleTarget(null)}
        title={scheduleTarget ? `Schedule Pickup CR-${scheduleTarget.id}` : 'Schedule Pickup'}
        subtitle="Select pickup date and time."
      >
        <form onSubmit={handleScheduleSubmit} style={{ display: 'grid', gap: '1rem' }}>
          <Input
            label="Scheduled Date & Time"
            type="datetime-local"
            required
            value={scheduleDate}
            onChange={(e) => setScheduleDate(e.target.value)}
          />
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.6rem' }}>
            <Button type="button" variant="secondary" onClick={() => setScheduleTarget(null)}>Cancel</Button>
            <Button type="submit" variant="coral">Confirm Schedule</Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={Boolean(rejectTarget)}
        onClose={() => setRejectTarget(null)}
        title={rejectTarget ? `Reject Request CR-${rejectTarget.id}` : 'Reject Request'}
        subtitle="A rejection reason is required and shown to the citizen."
      >
        <form onSubmit={handleRejectSubmit} style={{ display: 'grid', gap: '1rem' }}>
          <Textarea
            label="Rejection Reason"
            required
            rows={3}
            placeholder="Explain why this pickup cannot be fulfilled..."
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
          />
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.6rem' }}>
            <Button type="button" variant="secondary" onClick={() => setRejectTarget(null)}>Cancel</Button>
            <Button type="submit" variant="danger" disabled={!rejectReason.trim()}>Confirm Reject</Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
