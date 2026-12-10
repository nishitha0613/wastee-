import React, { useCallback, useEffect, useState } from 'react';
import { Check, Ban, Download, RefreshCw, Cpu } from 'lucide-react';
import { adminApi, getImageUrl, healthApi } from '../../services/api';
import { formatDateTime } from '../../utils/formatters';
import { Badge, Button, EmptyState, GlassPanel, Select, Skeleton } from '../ui';

export default function AdminFeedback({ onToast }) {
  const [health, setHealth] = useState(null);
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState('pending');
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [h, fb] = await Promise.all([
        healthApi.getStatus(),
        adminApi.getFeedback({
          page,
          limit: 12,
          review_status: statusFilter === 'All' ? undefined : statusFilter,
        }),
      ]);
      setHealth(h);
      setItems(fb?.items || []);
      setTotal(fb?.total || 0);
    } catch (err) {
      onToast?.(err.message || 'Failed to load feedback & model health.');
    } finally {
      setLoading(false);
    }
  }, [page, statusFilter, onToast]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleReview = async (id, reviewStatus) => {
    setBusyId(id);
    try {
      const updated = await adminApi.reviewFeedback(id, { review_status: reviewStatus });
      setItems((prev) =>
        statusFilter === 'All' ? prev.map((it) => (it.id === id ? updated : it)) : prev.filter((it) => it.id !== id)
      );
      onToast?.(`Feedback #${id} marked ${reviewStatus}.`);
    } catch (err) {
      onToast?.(err.message || 'Failed to review feedback.');
    } finally {
      setBusyId(null);
    }
  };

  const handleExport = async () => {
    try {
      const data = await adminApi.exportFeedback();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'ecocycle_approved_feedback.json';
      a.click();
      URL.revokeObjectURL(url);
      onToast?.(`Exported ${data?.total ?? 0} approved correction(s).`);
    } catch (err) {
      onToast?.(err.message || 'Feedback export failed.');
    }
  };

  return (
    <div style={{ display: 'grid', gap: '1.25rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem' }}>
        <div>
          <h1 className="page-title" style={{ fontSize: '1.75rem' }}>Feedback & Model Governance</h1>
          <p className="text-muted" style={{ fontSize: '0.9rem' }}>
            Inspect live ONNX model status, approve citizen misclassifications, and export retraining datasets.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          <Button variant="secondary" size="sm" onClick={handleExport}>
            <Download size={14} /> Export Approved JSON
          </Button>
          <Button variant="secondary" size="sm" onClick={loadData}>
            <RefreshCw size={14} /> Refresh
          </Button>
        </div>
      </div>

      <div className="admin-kpi-grid">
        <GlassPanel className="stat-card">
          <div className="stat-card-top">
            <div className="stat-icon-box"><Cpu size={19} /></div>
            <Badge tone={health?.model_loaded ? 'eco' : 'danger'}>
              {health?.model_loaded ? 'ONNX Loaded' : 'Unavailable'}
            </Badge>
          </div>
          <div className="stat-value" style={{ fontSize: '1.3rem' }}>{health?.model_version || '—'}</div>
          <div className="stat-label">{health?.model_used || 'Classifier Status'}</div>
        </GlassPanel>
        <GlassPanel className="stat-card">
          <div className="stat-value">{health?.taxonomy_classes ?? 0}</div>
          <div className="stat-label">Taxonomy Fine Classes</div>
        </GlassPanel>
        <GlassPanel className="stat-card">
          <div className="stat-value">{health?.kb_items ?? 0}</div>
          <div className="stat-label">Knowledge Base Items</div>
        </GlassPanel>
      </div>

      <GlassPanel className="admin-filter-bar">
        <div style={{ minWidth: 180 }}>
          <Select
            label="Review Status"
            value={statusFilter}
            onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}
            options={['pending', 'approved', 'rejected', 'All']}
          />
        </div>
        <span className="text-muted" style={{ fontSize: '0.86rem', marginLeft: 'auto' }}>
          {total} record(s)
        </span>
      </GlassPanel>

      {loading ? (
        <GlassPanel className="card-pad"><Skeleton height={160} /></GlassPanel>
      ) : items.length === 0 ? (
        <GlassPanel className="card-pad">
          <EmptyState icon={Cpu} title="No feedback items in this queue" description="Citizen corrections submitted via the scanner appear here." />
        </GlassPanel>
      ) : (
        <div className="admin-reports-gallery">
          {items.map((fb) => (
            <GlassPanel key={fb.id} className="card-pad" style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem' }}>
              {fb.image_path && (
                <img src={getImageUrl(fb.image_path)} alt={fb.corrected_fine_class} className="admin-report-thumb" />
              )}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <strong>Feedback #{fb.id}</strong>
                <Badge tone={fb.review_status === 'approved' ? 'eco' : fb.review_status === 'rejected' ? 'danger' : 'amber'}>
                  {fb.review_status}
                </Badge>
              </div>
              <div style={{ fontSize: '0.84rem' }}>
                <span className="text-muted">Predicted:</span> <strong>{fb.predicted_fine_class || fb.predicted_category || '—'}</strong>
              </div>
              <div style={{ fontSize: '0.84rem' }}>
                <span className="text-muted">Suggested:</span> <strong>{fb.corrected_fine_class}</strong> ({fb.corrected_category})
              </div>
              {fb.notes && <p className="text-muted" style={{ fontSize: '0.8rem' }}>"{fb.notes}"</p>}
              <div className="text-muted" style={{ fontSize: '0.76rem' }}>
                {fb.user_email || `User #${fb.user_id}`} · {formatDateTime(fb.created_at)}
              </div>
              {fb.review_status === 'pending' && (
                <div style={{ display: 'flex', gap: '0.5rem', marginTop: 'auto' }}>
                  <Button
                    size="sm"
                    variant="eco"
                    style={{ flex: 1 }}
                    loading={busyId === fb.id}
                    onClick={() => handleReview(fb.id, 'approved')}
                  >
                    <Check size={14} /> Approve
                  </Button>
                  <Button
                    size="sm"
                    variant="danger"
                    style={{ flex: 1 }}
                    loading={busyId === fb.id}
                    onClick={() => handleReview(fb.id, 'rejected')}
                  >
                    <Ban size={14} /> Reject
                  </Button>
                </div>
              )}
            </GlassPanel>
          ))}
        </div>
      )}
    </div>
  );
}
