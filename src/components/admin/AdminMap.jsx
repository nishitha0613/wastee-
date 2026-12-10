import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { MapPin, RefreshCw } from 'lucide-react';
import { adminApi } from '../../services/api';
import { createStatusPinIcon, STATUS_COLORS } from '../../utils/leafletHelpers';
import { formatDate } from '../../utils/formatters';
import { Badge, Button, EmptyState, GlassPanel, Select, StatusPill } from '../ui';

const DEFAULT_CENTER = [12.9716, 77.5946];

export default function AdminMap({ onToast }) {
  const [requests, setRequests] = useState([]);
  const [statusFilter, setStatusFilter] = useState('All');
  const [wasteFilter, setWasteFilter] = useState('All');
  const [loading, setLoading] = useState(true);
  const mapElRef = useRef(null);
  const mapRef = useRef(null);
  const layerGroupRef = useRef(null);

  const loadData = async () => {
    setLoading(true);
    try {
      const res = await adminApi.getCollectionRequests({
        status: statusFilter,
        waste_type: wasteFilter,
        page: 1,
        limit: 100,
      });
      setRequests(res?.items || []);
    } catch (err) {
      onToast?.(err.message || 'Failed to load map requests.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter, wasteFilter]);

  useEffect(() => {
    if (!mapElRef.current || mapRef.current) return undefined;
    const map = L.map(mapElRef.current, { center: DEFAULT_CENTER, zoom: 12 });
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(map);
    layerGroupRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
    };
  }, []);

  const mappedRequests = requests.filter((r) => typeof r.lat === 'number' && typeof r.lng === 'number');
  const unmappedRequests = requests.filter((r) => typeof r.lat !== 'number' || typeof r.lng !== 'number');

  useEffect(() => {
    const map = mapRef.current;
    const lg = layerGroupRef.current;
    if (!map || !lg) return;
    lg.clearLayers();
    if (mappedRequests.length === 0) return;

    const bounds = [];
    mappedRequests.forEach((r) => {
      const marker = L.marker([r.lat, r.lng], { icon: createStatusPinIcon(r.status) });
      marker.bindPopup(
        `<div style="min-width:170px">
          <strong>CR-${r.id} · ${r.waste_type}</strong><br/>
          <span>${r.location}</span><br/>
          <small>Status: <b>${r.status}</b></small>
        </div>`
      );
      marker.addTo(lg);
      bounds.push([r.lat, r.lng]);
    });
    if (bounds.length === 1) {
      map.setView(bounds[0], 14);
    } else if (bounds.length > 1) {
      map.fitBounds(bounds, { padding: [32, 32] });
    }
  }, [mappedRequests]);

  return (
    <div style={{ display: 'grid', gap: '1.25rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem' }}>
        <div>
          <h1 className="page-title" style={{ fontSize: '1.75rem' }}>Geospatial Pickup Map</h1>
          <p className="text-muted" style={{ fontSize: '0.9rem' }}>
            Live OpenStreetMap plot of citizen requests with coordinates ({mappedRequests.length} pinned, {unmappedRequests.length} text-only).
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={loadData} loading={loading}>
          <RefreshCw size={14} /> Refresh
        </Button>
      </div>

      <GlassPanel className="admin-filter-bar">
        <div style={{ minWidth: 160 }}>
          <Select
            label="Status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            options={['All', 'submitted', 'accepted', 'scheduled', 'collected', 'completed', 'rejected']}
          />
        </div>
        <div style={{ minWidth: 160 }}>
          <Select
            label="Waste Type"
            value={wasteFilter}
            onChange={(e) => setWasteFilter(e.target.value)}
            options={['All', 'Organic', 'Plastic', 'Paper', 'Glass', 'Metal', 'E-Waste', 'Hazardous', 'Other']}
          />
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.65rem', marginLeft: 'auto', alignItems: 'center' }}>
          {Object.entries(STATUS_COLORS).map(([st, col]) => (
            <span key={st} style={{ display: 'inline-flex', alignItems: 'center', gap: '0.3rem', fontSize: '0.78rem', fontWeight: 600 }}>
              <span style={{ width: 9, height: 9, borderRadius: '50%', background: col }} />
              {st}
            </span>
          ))}
        </div>
      </GlassPanel>

      <div className="admin-map-layout">
        <GlassPanel className="card-pad" style={{ padding: '0.65rem' }}>
          <div ref={mapElRef} className="admin-leaflet-map" aria-label="Waste collection OpenStreetMap" />
        </GlassPanel>

        <GlassPanel className="card-pad" style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', maxHeight: 540, overflowY: 'auto' }}>
          <h2 style={{ fontSize: '1.02rem', fontWeight: 700 }}>
            Requests Without Coordinates ({unmappedRequests.length})
          </h2>
          {unmappedRequests.length === 0 ? (
            <EmptyState icon={MapPin} title="All filtered requests have GPS pins" description="Every matching request is plotted on the map." />
          ) : (
            unmappedRequests.map((r) => (
              <div
                key={r.id}
                style={{
                  padding: '0.7rem 0.85rem',
                  borderRadius: 'var(--radius-sm)',
                  background: 'var(--cream-50)',
                  border: 'var(--glass-border)',
                  display: 'grid',
                  gap: '0.35rem',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <strong>CR-{r.id}</strong>
                  <StatusPill status={r.status} />
                </div>
                <div style={{ fontSize: '0.86rem' }}>{r.location}</div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.78rem' }}>
                  <Badge tone="navy" dot={false}>{r.waste_type}</Badge>
                  <span className="text-muted">{formatDate(r.requested_at)}</span>
                </div>
              </div>
            ))
          )}
        </GlassPanel>
      </div>
    </div>
  );
}
