import React, { useCallback, useEffect, useState } from 'react';
import { Trash2, RefreshCw, Search, Camera } from 'lucide-react';
import { adminApi, getImageUrl } from '../../services/api';
import { formatDateTime } from '../../utils/formatters';
import { Badge, Button, ConfidenceMeter, EmptyState, GlassPanel, Input, Select, Skeleton } from '../ui';

export default function AdminReports({ onToast }) {
  const [reports, setReports] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [wasteType, setWasteType] = useState('All');
  const [lowConfOnly, setLowConfOnly] = useState(false);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);

  const loadReports = useCallback(async () => {
    setLoading(true);
    try {
      const res = await adminApi.getWasteReports({
        page,
        limit: 12,
        waste_type: wasteType,
        low_confidence: lowConfOnly ? true : undefined,
        search: search || undefined,
      });
      setReports(res?.items || []);
      setTotal(res?.total || 0);
    } catch (err) {
      onToast?.(err.message || 'Failed to load waste reports.');
    } finally {
      setLoading(false);
    }
  }, [page, wasteType, lowConfOnly, search, onToast]);

  useEffect(() => {
    loadReports();
  }, [loadReports]);

  const handleDelete = async (id) => {
    setBusyId(id);
    try {
      await adminApi.deleteWasteReport(id);
      setReports((prev) => prev.filter((r) => r.id !== id));
      setTotal((t) => Math.max(0, t - 1));
      onToast?.(`Waste report #${id} deleted.`);
    } catch (err) {
      onToast?.(err.message || 'Delete failed.');
    } finally {
      setBusyId(null);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / 12));

  return (
    <div style={{ display: 'grid', gap: '1.25rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem' }}>
        <div>
          <h1 className="page-title" style={{ fontSize: '1.75rem' }}>Identified Waste Reports</h1>
          <p className="text-muted" style={{ fontSize: '0.9rem' }}>
            Audit uploaded scan photos, predicted categories, fine classes, and calibrated confidence scores.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={loadReports}>
          <RefreshCw size={14} /> Refresh
        </Button>
      </div>

      <GlassPanel className="admin-filter-bar">
        <div style={{ flex: '1 1 220px' }}>
          <Input
            label="Search"
            icon={Search}
            placeholder="User, email, fine class..."
            value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(1); }}
          />
        </div>
        <div style={{ minWidth: 160 }}>
          <Select
            label="Category"
            value={wasteType}
            onChange={(e) => { setWasteType(e.target.value); setPage(1); }}
            options={['All', 'Organic', 'Plastic', 'Paper', 'Glass', 'Metal', 'E-Waste', 'Hazardous', 'Other']}
          />
        </div>
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: '0.45rem', padding: '0.5rem 0', fontWeight: 600, fontSize: '0.88rem' }}>
          <input
            type="checkbox"
            checked={lowConfOnly}
            onChange={(e) => { setLowConfOnly(e.target.checked); setPage(1); }}
          />
          Low-confidence only
        </label>
      </GlassPanel>

      {loading ? (
        <div className="admin-reports-gallery">
          {[1, 2, 3, 4].map((i) => (
            <GlassPanel key={i} className="card-pad">
              <Skeleton height={160} style={{ marginBottom: 10 }} />
              <Skeleton height={20} width="60%" />
            </GlassPanel>
          ))}
        </div>
      ) : reports.length === 0 ? (
        <GlassPanel className="card-pad">
          <EmptyState icon={Camera} title="No waste reports found" description="Try clearing filters or scanning an item." />
        </GlassPanel>
      ) : (
        <div className="admin-reports-gallery">
          {reports.map((rep) => (
            <GlassPanel key={rep.id} className="card-pad" style={{ display: 'flex', flexDirection: 'column', gap: '0.7rem' }}>
              {rep.image_path && (
                <img src={getImageUrl(rep.image_path)} alt={rep.waste_type || 'Waste'} className="admin-report-thumb" />
              )}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem' }}>
                <Badge tone={rep.is_low_confidence ? 'amber' : 'eco'}>{rep.waste_type || 'Other'}</Badge>
                <span className="text-muted" style={{ fontSize: '0.78rem' }}>#{rep.id}</span>
              </div>
              {rep.fine_class && (
                <div style={{ fontSize: '0.84rem', fontWeight: 600 }}>
                  {rep.fine_class.replaceAll('_', ' ')}
                </div>
              )}
              {rep.confidence != null ? (
                <ConfidenceMeter confidence={rep.confidence} isLowConfidence={rep.is_low_confidence} />
              ) : (
                <div style={{ fontSize: '0.8rem', fontWeight: 600 }} className="text-muted">
                  Status: {rep.is_low_confidence ? 'Confirmation Required' : 'Gemini Taxonomy Verified'}
                </div>
              )}
              <div className="text-muted" style={{ fontSize: '0.78rem' }}>
                {rep.user?.email || `User #${rep.user_id}`} · {formatDateTime(rep.created_at)}
              </div>
              <Button
                variant="danger"
                size="sm"
                loading={busyId === rep.id}
                onClick={() => handleDelete(rep.id)}
                style={{ marginTop: 'auto' }}
              >
                <Trash2 size={14} /> Delete Report
              </Button>
            </GlassPanel>
          ))}
        </div>
      )}

      {total > 12 && (
        <div style={{ display: 'flex', justifyContent: 'center', gap: '0.5rem' }}>
          <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Prev</Button>
          <span style={{ alignSelf: 'center', fontSize: '0.86rem' }}>Page {page} of {totalPages}</span>
          <Button variant="secondary" size="sm" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>Next</Button>
        </div>
      )}
    </div>
  );
}
