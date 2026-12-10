import React, { useEffect, useState } from 'react';
import { BookOpen, Search, Recycle, AlertTriangle, CheckCircle2, XCircle } from 'lucide-react';
import { wasteApi } from '../services/api';
import { getBbmpTone } from '../utils/formatters';
import { Badge, GlassPanel, Input, Skeleton, EmptyState } from './ui';

export default function LearnRecycle() {
  const [query, setQuery] = useState('');
  const [items, setItems] = useState([]);
  const [taxonomy, setTaxonomy] = useState({ bins: [], classes: [] });
  const [selectedBin, setSelectedBin] = useState('All');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    async function init() {
      setLoading(true);
      try {
        const [taxRes, kbRes] = await Promise.all([
          wasteApi.getTaxonomy(),
          wasteApi.search('', 30),
        ]);
        if (!active) return;
        setTaxonomy(taxRes || { bins: [], classes: [] });
        setItems(kbRes?.items || []);
      } finally {
        if (active) setLoading(false);
      }
    }
    init();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const timer = setTimeout(async () => {
      try {
        const res = await wasteApi.search(query, 30);
        setItems(res?.items || []);
      } catch {
        // Keep current items if transient error
      }
    }, 220);
    return () => clearTimeout(timer);
  }, [query]);

  const filteredItems = items.filter(
    (it) => selectedBin === 'All' || it.india_bin === selectedBin
  );

  return (
    <section className="page-section">
      <div className="container">
        <div className="page-header">
          <Badge tone="eco">
            <BookOpen size={13} />
            <span>Bengaluru BBMP Segregation & Disposal Guide</span>
          </Badge>
          <h1 className="page-title" style={{ marginTop: '0.65rem' }}>
            Learn & Recycle Knowledge Base
          </h1>
          <p className="page-subtitle">
            Search 330+ everyday household and street items for exact bin placement, dos/don’ts, and safety precautions.
          </p>
        </div>

        <GlassPanel className="card-pad" style={{ marginBottom: '1.5rem' }}>
          <div style={{ display: 'grid', gap: '1rem' }}>
            <Input
              icon={Search}
              placeholder="Search any item (e.g., pizza box, CFL bulb, milk packet, lithium battery)..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              aria-label="Search waste knowledge base"
            />
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem' }}>
              {['All', ...(taxonomy.bins || [])].map((bin) => (
                <button
                  key={bin}
                  type="button"
                  onClick={() => setSelectedBin(bin)}
                  className={`ui-tab ${selectedBin === bin ? 'active' : ''}`}
                  style={{
                    borderRadius: 'var(--radius-pill)',
                    border: '1px solid rgba(15, 23, 42, 0.1)',
                    background: selectedBin === bin ? 'var(--navy-900)' : 'var(--cream-50)',
                    color: selectedBin === bin ? '#fff' : 'var(--navy-900)',
                    padding: '0.4rem 0.85rem',
                    fontSize: '0.82rem',
                  }}
                >
                  {bin}
                </button>
              ))}
            </div>
          </div>
        </GlassPanel>

        {loading ? (
          <div className="admin-reports-gallery">
            {[1, 2, 3, 4].map((i) => (
              <GlassPanel key={i} className="card-pad">
                <Skeleton height={22} width="65%" style={{ marginBottom: 10 }} />
                <Skeleton height={14} width="90%" />
              </GlassPanel>
            ))}
          </div>
        ) : filteredItems.length === 0 ? (
          <GlassPanel className="card-pad">
            <EmptyState
              icon={Recycle}
              title="No matching items found"
              description="Try another item keyword or reset the BBMP bin filter."
            />
          </GlassPanel>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(310px, 1fr))', gap: '1rem' }}>
            {filteredItems.map((item) => (
              <GlassPanel key={item.slug} className="card-pad" style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '0.5rem' }}>
                  <h2 style={{ fontSize: '1.05rem', fontWeight: 700 }}>{item.item_name}</h2>
                  <Badge tone={getBbmpTone(item.india_bin)}>{item.india_bin}</Badge>
                </div>
                <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                  <Badge tone="navy" dot={false}>{item.waste_type}</Badge>
                  {item.is_hazardous && (
                    <Badge tone="danger" dot={false}>
                      <AlertTriangle size={12} />
                      <span>Special Handling</span>
                    </Badge>
                  )}
                </div>
                {item.india_notes && (
                  <p style={{ fontSize: '0.88rem', color: 'var(--text-secondary)', lineHeight: 1.5 }}>
                    {item.india_notes}
                  </p>
                )}
                {item.do_steps?.length > 0 && (
                  <div style={{ fontSize: '0.82rem', color: 'var(--eco-700)', display: 'flex', gap: '0.35rem', alignItems: 'flex-start' }}>
                    <CheckCircle2 size={14} style={{ flexShrink: 0, marginTop: 2 }} />
                    <span>{item.do_steps[0]}</span>
                  </div>
                )}
                {item.dont_steps?.length > 0 && (
                  <div style={{ fontSize: '0.82rem', color: 'var(--red-700)', display: 'flex', gap: '0.35rem', alignItems: 'flex-start' }}>
                    <XCircle size={14} style={{ flexShrink: 0, marginTop: 2 }} />
                    <span>{item.dont_steps[0]}</span>
                  </div>
                )}
              </GlassPanel>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
