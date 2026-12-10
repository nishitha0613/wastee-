import React, { useEffect, useState } from 'react';
import { Camera, Truck, CheckCircle2, BookOpen, AlertCircle } from 'lucide-react';
import { collectionApi, wasteApi, healthApi } from '../services/api';
import { GlassPanel, Badge, Skeleton } from './ui';

export default function Stats() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [metrics, setMetrics] = useState({
    scansCount: 0,
    activeRequests: 0,
    completedPickups: 0,
    kbCount: null,
  });

  useEffect(() => {
    let active = true;
    async function loadSummary() {
      setLoading(true);
      setError(null);
      try {
        const [colRes, wasteRes, healthRes] = await Promise.all([
          collectionApi.getAll({ page: 1, limit: 100 }),
          wasteApi.getReports({ page: 1, limit: 100 }),
          healthApi.getStatus().catch(() => null),
        ]);

        if (!active) return;

        const collections = Array.isArray(colRes) ? colRes : colRes?.items || [];
        const scansTotal =
          typeof wasteRes?.total === 'number'
            ? wasteRes.total
            : Array.isArray(wasteRes)
            ? wasteRes.length
            : (wasteRes?.items || []).length;

        const completedPickups = collections.filter(
          (r) => String(r.status).toLowerCase() === 'completed'
        ).length;
        const activeRequests = collections.filter((r) =>
          ['submitted', 'accepted', 'scheduled', 'collected'].includes(
            String(r.status).toLowerCase()
          )
        ).length;

        const kbCount =
          healthRes?.kb_items ??
          healthRes?.kb_count ??
          healthRes?.taxonomy_classes ??
          null;

        setMetrics({
          scansCount: scansTotal,
          activeRequests,
          completedPickups,
          kbCount,
        });
      } catch (err) {
        if (!active) return;
        setError(err.message || 'Unable to load live activity summary.');
      } finally {
        if (active) setLoading(false);
      }
    }
    loadSummary();
    return () => {
      active = false;
    };
  }, []);

  const cards = [
    {
      id: 'scans',
      label: 'Your Waste Scans',
      value: metrics.scansCount,
      badge: 'AI Reports',
      tone: 'coral',
      icon: Camera,
    },
    {
      id: 'active',
      label: 'Active Pickup Requests',
      value: metrics.activeRequests,
      badge: 'In Progress',
      tone: 'amber',
      icon: Truck,
    },
    {
      id: 'completed',
      label: 'Completed Pickups',
      value: metrics.completedPickups,
      badge: 'Resolved',
      tone: 'eco',
      icon: CheckCircle2,
    },
    {
      id: 'kb',
      label: metrics.kbCount ? 'Disposal KB Entries' : 'API Classifier Status',
      value: metrics.kbCount ?? 'Live',
      badge: metrics.kbCount ? 'India BBMP' : 'Operational',
      tone: 'navy',
      icon: BookOpen,
    },
  ];

  return (
    <section className="stats-section" aria-label="Live Activity Summary">
      <div className="container">
        {error && (
          <div className="ui-alert ui-alert-warning" style={{ marginBottom: '1rem' }}>
            <AlertCircle size={18} style={{ flexShrink: 0 }} />
            <span>{error}</span>
          </div>
        )}

        <div className="stats-grid">
          {cards.map((item) => {
            const Icon = item.icon;
            return (
              <GlassPanel key={item.id} className="stat-card">
                <div className="stat-card-top">
                  <div className="stat-icon-box">
                    <Icon size={20} />
                  </div>
                  <Badge tone={item.tone} dot={false}>
                    {item.badge}
                  </Badge>
                </div>
                {loading ? (
                  <div>
                    <Skeleton height={30} width={80} style={{ marginBottom: 8 }} />
                    <Skeleton height={16} width={140} />
                  </div>
                ) : (
                  <div>
                    <div className="stat-value">{item.value}</div>
                    <div className="stat-label">{item.label}</div>
                  </div>
                )}
              </GlassPanel>
            );
          })}
        </div>
      </div>
    </section>
  );
}
