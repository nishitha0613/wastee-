import React, { useEffect, useMemo, useState } from 'react';
import {
  Camera,
  FileText,
  MapPin,
  Plus,
  RefreshCw,
  Trash2,
  AlertCircle,
  Calendar,
  XCircle,
} from 'lucide-react';
import { collectionApi, wasteApi, getImageUrl } from '../services/api';
import { formatDate, formatDateTime, formatPercent } from '../utils/formatters';
import {
  Badge,
  Button,
  EmptyState,
  GlassPanel,
  Modal,
  Skeleton,
  StatusPill,
  Stepper,
  Tabs,
} from './ui';

export default function MyReports({ onNavigate }) {
  const [activeTab, setActiveTab] = useState('collections');
  const [collections, setCollections] = useState([]);
  const [wasteReports, setWasteReports] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selectedItem, setSelectedItem] = useState(null);
  const [busyId, setBusyId] = useState(null);

  const fetchAll = async () => {
    setLoading(true);
    setError('');
    try {
      const [colRes, repRes] = await Promise.all([
        collectionApi.getAll({ page: 1, limit: 50 }),
        wasteApi.getReports({ page: 1, limit: 50 }),
      ]);
      setCollections(Array.isArray(colRes) ? colRes : colRes?.items || []);
      setWasteReports(Array.isArray(repRes) ? repRes : repRes?.items || []);
    } catch (err) {
      setError(err.message || 'Unable to load your reports from the server.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchAll();
  }, []);

  const reportById = useMemo(() => {
    const map = {};
    wasteReports.forEach((r) => {
      map[r.id] = r;
    });
    return map;
  }, [wasteReports]);

  const handleCancelCollection = async (id) => {
    setBusyId(id);
    try {
      await collectionApi.cancel(id);
      setCollections((prev) => prev.filter((c) => c.id !== id));
      if (selectedItem?.kind === 'collection' && selectedItem.data.id === id) {
        setSelectedItem(null);
      }
    } catch (err) {
      setError(err.message || 'Could not cancel request.');
    } finally {
      setBusyId(null);
    }
  };

  const handleDeleteScan = async (id) => {
    setBusyId(id);
    try {
      await wasteApi.deleteReport(id);
      setWasteReports((prev) => prev.filter((r) => r.id !== id));
      if (selectedItem?.kind === 'scan' && selectedItem.data.id === id) {
        setSelectedItem(null);
      }
    } catch (err) {
      setError(err.message || 'Could not delete waste report.');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="page-section">
      <div className="container">
        <div
          className="page-header"
          style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', flexWrap: 'wrap', gap: '1rem' }}
        >
          <div>
            <Badge tone="navy">
              <FileText size={13} />
              <span>Live Citizen Activity</span>
            </Badge>
            <h1 className="page-title" style={{ marginTop: '0.65rem' }}>
              My Reports & Pickups
            </h1>
            <p className="page-subtitle">
              Track your collection requests through every dispatch stage and inspect your AI scan history.
            </p>
          </div>
          <div style={{ display: 'flex', gap: '0.65rem', flexWrap: 'wrap' }}>
            <Button variant="secondary" size="sm" onClick={fetchAll} disabled={loading}>
              <RefreshCw size={14} />
              <span>Refresh</span>
            </Button>
            <Button variant="coral" size="sm" onClick={() => onNavigate?.('Report Waste')}>
              <Plus size={15} />
              <span>New Collection Request</span>
            </Button>
          </div>
        </div>

        {error && (
          <div className="ui-alert ui-alert-error" style={{ marginBottom: '1rem' }} role="alert">
            <AlertCircle size={18} style={{ flexShrink: 0 }} />
            <span>{error}</span>
          </div>
        )}

        <div style={{ marginBottom: '1.25rem' }}>
          <Tabs
            activeKey={activeTab}
            onChange={setActiveTab}
            tabs={[
              { key: 'collections', label: `Collection Requests (${collections.length})`, icon: FileText },
              { key: 'scans', label: `AI Waste Scans (${wasteReports.length})`, icon: Camera },
            ]}
          />
        </div>

        {loading ? (
          <div style={{ display: 'grid', gap: '1rem' }}>
            {[1, 2, 3].map((k) => (
              <GlassPanel key={k} className="card-pad">
                <Skeleton height={24} width="40%" style={{ marginBottom: 10 }} />
                <Skeleton height={16} width="70%" />
              </GlassPanel>
            ))}
          </div>
        ) : activeTab === 'collections' ? (
          collections.length === 0 ? (
            <GlassPanel className="card-pad">
              <EmptyState
                icon={FileText}
                title="No collection requests yet"
                description="Scan a waste item or submit a pickup location to track municipal collection here."
                action={
                  <Button variant="coral" onClick={() => onNavigate?.('Report Waste')}>
                    <Plus size={15} />
                    <span>Request Pickup</span>
                  </Button>
                }
              />
            </GlassPanel>
          ) : (
            <div style={{ display: 'grid', gap: '1rem' }}>
              {collections.map((req) => {
                const linked = req.waste_report_id ? reportById[req.waste_report_id] : null;
                return (
                  <GlassPanel key={req.id} className="card-pad" style={{ display: 'grid', gap: '1rem' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '0.75rem' }}>
                      <div style={{ display: 'flex', gap: '0.9rem', alignItems: 'center' }}>
                        {linked?.image_path && (
                          <img
                            src={getImageUrl(linked.image_path)}
                            alt={req.waste_type}
                            style={{ width: 64, height: 64, objectFit: 'cover', borderRadius: 'var(--radius-sm)' }}
                          />
                        )}
                        <div>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                            <strong>CR-{req.id}</strong>
                            <Badge tone="navy">{req.waste_type}</Badge>
                            <StatusPill status={req.status} />
                          </div>
                          <div className="text-muted" style={{ fontSize: '0.86rem', marginTop: '0.25rem', display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
                            <MapPin size={14} />
                            <span>{req.location}</span>
                          </div>
                          <div className="text-muted" style={{ fontSize: '0.8rem', marginTop: '0.15rem' }}>
                            Submitted {formatDate(req.requested_at)}
                            {req.scheduled_date ? ` · Scheduled ${formatDateTime(req.scheduled_date)}` : ''}
                          </div>
                        </div>
                      </div>

                      <div style={{ display: 'flex', gap: '0.5rem' }}>
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => setSelectedItem({ kind: 'collection', data: req, linked })}
                        >
                          Details
                        </Button>
                        {req.status === 'submitted' && (
                          <Button
                            variant="danger"
                            size="sm"
                            loading={busyId === req.id}
                            onClick={() => handleCancelCollection(req.id)}
                          >
                            <XCircle size={14} />
                            <span>Cancel</span>
                          </Button>
                        )}
                      </div>
                    </div>

                    <Stepper status={req.status} />

                    {req.status === 'rejected' && req.rejection_reason && (
                      <div className="ui-alert ui-alert-error">
                        <AlertCircle size={16} style={{ flexShrink: 0 }} />
                        <span>
                          <strong>Rejection reason:</strong> {req.rejection_reason}
                        </span>
                      </div>
                    )}
                  </GlassPanel>
                );
              })}
            </div>
          )
        ) : wasteReports.length === 0 ? (
          <GlassPanel className="card-pad">
            <EmptyState
              icon={Camera}
              title="No AI scans yet"
              description="Use the Waste Scanner to identify an item and view India BBMP disposal instructions."
              action={
                <Button variant="coral" onClick={() => onNavigate?.('Waste Scanner')}>
                  <Camera size={15} />
                  <span>Open Waste Scanner</span>
                </Button>
              }
            />
          </GlassPanel>
        ) : (
          <div className="admin-reports-gallery">
            {wasteReports.map((rep) => (
              <GlassPanel key={rep.id} className="card-pad" style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                {rep.image_path && (
                  <img
                    src={getImageUrl(rep.image_path)}
                    alt={rep.waste_type || 'Waste scan'}
                    className="admin-report-thumb"
                  />
                )}
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem' }}>
                  <Badge tone={rep.is_low_confidence ? 'amber' : 'eco'}>{rep.waste_type || 'Other'}</Badge>
                  <span style={{ fontSize: '0.82rem', fontWeight: 700 }}>
                    {rep.confidence != null
                      ? formatPercent(rep.confidence)
                      : rep.is_low_confidence
                      ? 'Confirm'
                      : 'Verified'}
                  </span>
                </div>
                {rep.india_bin && (
                  <div className="text-muted" style={{ fontSize: '0.82rem' }}>
                    Bin: <strong>{rep.india_bin}</strong>
                  </div>
                )}
                <div className="text-muted" style={{ fontSize: '0.8rem', display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
                  <Calendar size={13} />
                  <span>{formatDateTime(rep.created_at)}</span>
                </div>
                <div style={{ display: 'flex', gap: '0.5rem', marginTop: 'auto' }}>
                  <Button
                    variant="secondary"
                    size="sm"
                    style={{ flex: 1 }}
                    onClick={() => setSelectedItem({ kind: 'scan', data: rep })}
                  >
                    Guidance
                  </Button>
                  <Button
                    variant="danger"
                    size="sm"
                    loading={busyId === rep.id}
                    onClick={() => handleDeleteScan(rep.id)}
                    aria-label={`Delete report ${rep.id}`}
                  >
                    <Trash2 size={14} />
                  </Button>
                </div>
              </GlassPanel>
            ))}
          </div>
        )}

        <Modal
          open={Boolean(selectedItem)}
          onClose={() => setSelectedItem(null)}
          title={
            selectedItem?.kind === 'collection'
              ? `Collection Request CR-${selectedItem.data.id}`
              : `Scan Report #${selectedItem?.data?.id}`
          }
          subtitle={
            selectedItem?.kind === 'collection'
              ? selectedItem.data.location
              : selectedItem?.data?.india_bin || selectedItem?.data?.waste_type
          }
        >
          {selectedItem?.kind === 'collection' && (
            <div style={{ display: 'grid', gap: '0.85rem' }}>
              <Stepper status={selectedItem.data.status} />
              <div><strong>Waste Type:</strong> {selectedItem.data.waste_type}</div>
              <div><strong>Quantity:</strong> {selectedItem.data.quantity || '—'}</div>
              <div><strong>Notes:</strong> {selectedItem.data.additional_notes || 'None'}</div>
              {selectedItem.data.rejection_reason && (
                <div><strong>Rejection Reason:</strong> {selectedItem.data.rejection_reason}</div>
              )}
              {selectedItem.data.scheduled_date && (
                <div><strong>Scheduled Pickup:</strong> {formatDateTime(selectedItem.data.scheduled_date)}</div>
              )}
              {selectedItem.data.completed_at && (
                <div><strong>Completed At:</strong> {formatDateTime(selectedItem.data.completed_at)}</div>
              )}
            </div>
          )}
          {selectedItem?.kind === 'scan' && (
            <div style={{ display: 'grid', gap: '0.85rem' }}>
              {selectedItem.data.image_path && (
                <img
                  src={getImageUrl(selectedItem.data.image_path)}
                  alt={selectedItem.data.waste_type}
                  style={{ width: '100%', maxHeight: 240, objectFit: 'cover', borderRadius: 'var(--radius-md)' }}
                />
              )}
              <div><strong>Category:</strong> {selectedItem.data.waste_type} ({formatPercent(selectedItem.data.confidence)})</div>
              {selectedItem.data.fine_class && (
                <div><strong>Fine Class:</strong> {selectedItem.data.fine_class}</div>
              )}
              {selectedItem.data.guidance?.primary_method && (
                <div><strong>Recommended Method:</strong> {selectedItem.data.guidance.primary_method}</div>
              )}
              {selectedItem.data.guidance?.action_steps?.length > 0 && (
                <div>
                  <strong>Do:</strong>
                  <ul style={{ paddingLeft: '1.2rem', marginTop: '0.3rem' }}>
                    {selectedItem.data.guidance.action_steps.map((s, i) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </Modal>
      </div>
    </section>
  );
}
