import React, { useEffect, useState } from 'react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  LineChart,
  Line,
} from 'recharts';
import { BarChart3, RefreshCw } from 'lucide-react';
import { adminApi } from '../../services/api';
import { Badge, Button, EmptyState, GlassPanel, Skeleton, Table } from '../ui';

export default function AdminAnalytics({ onToast }) {
  const [period, setPeriod] = useState('30d');
  const [overview, setOverview] = useState(null);
  const [trend, setTrend] = useState([]);
  const [categories, setCategories] = useState([]);
  const [locations, setLocations] = useState([]);
  const [loading, setLoading] = useState(true);

  const loadAnalytics = async () => {
    setLoading(true);
    try {
      const [ov, tr, cat, loc] = await Promise.all([
        adminApi.getOverview(),
        adminApi.getTrend(period),
        adminApi.getWasteByCategory(),
        adminApi.getTopLocations(10),
      ]);
      setOverview(ov);
      setTrend(Array.isArray(tr) ? tr : []);
      setCategories(Array.isArray(cat) ? cat : []);
      setLocations(Array.isArray(loc) ? loc : []);
    } catch (err) {
      onToast?.(err.message || 'Failed to load analytics.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAnalytics();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [period]);

  const locationColumns = [
    { key: 'location', label: 'Location', render: (r) => <strong>{r.location}</strong> },
    { key: 'total_requests', label: 'Total Requests' },
    { key: 'pending_count', label: 'Active / Pending' },
    { key: 'completed_count', label: 'Completed' },
    { key: 'top_waste_type', label: 'Top Category', render: (r) => <Badge tone="navy" dot={false}>{r.top_waste_type || '—'}</Badge> },
  ];

  return (
    <div style={{ display: 'grid', gap: '1.35rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem' }}>
        <div>
          <h1 className="page-title" style={{ fontSize: '1.75rem' }}>Waste & Operations Analytics</h1>
          <p className="text-muted" style={{ fontSize: '0.9rem' }}>
            Category breakdown, time-series throughput, turnaround speed, and classifier feedback accuracy.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
          {['7d', '30d', '90d'].map((p) => (
            <Button
              key={p}
              size="sm"
              variant={period === p ? 'primary' : 'secondary'}
              onClick={() => setPeriod(p)}
            >
              {p.toUpperCase()}
            </Button>
          ))}
          <Button size="sm" variant="secondary" onClick={loadAnalytics}>
            <RefreshCw size={14} />
          </Button>
        </div>
      </div>

      {loading ? (
        <GlassPanel className="card-pad"><Skeleton height={220} /></GlassPanel>
      ) : (
        <>
          <div className="admin-kpi-grid">
            <GlassPanel className="stat-card">
              <div className="stat-value">{overview?.avg_completion_hours != null ? `${overview.avg_completion_hours}h` : '—'}</div>
              <div className="stat-label">Mean Completion Time</div>
            </GlassPanel>
            <GlassPanel className="stat-card">
              <div className="stat-value">
                {overview?.classification_accuracy_from_feedback != null ? `${overview.classification_accuracy_from_feedback}%` : '—'}
              </div>
              <div className="stat-label">Classification Accuracy (Feedback)</div>
            </GlassPanel>
            <GlassPanel className="stat-card">
              <div className="stat-value">{overview?.low_confidence_rate ?? 0}%</div>
              <div className="stat-label">Low-Confidence Rate</div>
            </GlassPanel>
          </div>

          <div className="admin-charts-grid">
            <GlassPanel className="card-pad">
              <h2 style={{ fontSize: '1.05rem', fontWeight: 700, marginBottom: '0.85rem' }}>
                Activity Trend ({period.toUpperCase()})
              </h2>
              <div style={{ width: '100%', height: 260 }}>
                <ResponsiveContainer>
                  <LineChart data={trend}>
                    <XAxis dataKey="date" tickFormatter={(d) => d.slice(5)} fontSize={11} />
                    <YAxis allowDecimals={false} fontSize={11} />
                    <Tooltip />
                    <Line type="monotone" dataKey="reports_count" name="Scans" stroke="#0F172A" strokeWidth={2.2} dot={false} />
                    <Line type="monotone" dataKey="requests_count" name="Requests" stroke="#F26B5B" strokeWidth={2.2} dot={false} />
                    <Line type="monotone" dataKey="completed_count" name="Completed" stroke="#2E855E" strokeWidth={2.2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </GlassPanel>

            <GlassPanel className="card-pad">
              <h2 style={{ fontSize: '1.05rem', fontWeight: 700, marginBottom: '0.85rem' }}>
                Category Share
              </h2>
              {categories.length === 0 ? (
                <EmptyState icon={BarChart3} title="No category data" description="Submit scans or requests to populate analytics." />
              ) : (
                <div style={{ width: '100%', height: 260 }}>
                  <ResponsiveContainer>
                    <BarChart data={categories}>
                      <XAxis dataKey="waste_type" fontSize={11} />
                      <YAxis allowDecimals={false} fontSize={11} />
                      <Tooltip />
                      <Bar dataKey="count" name="Count" fill="#F26B5B" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </GlassPanel>
          </div>

          <GlassPanel className="card-pad">
            <h2 style={{ fontSize: '1.05rem', fontWeight: 700, marginBottom: '0.85rem' }}>Top Hotspot Locations</h2>
            <Table
              columns={locationColumns}
              data={locations}
              rowKey="location"
              emptyTitle="No location data yet"
            />
          </GlassPanel>
        </>
      )}
    </div>
  );
}
