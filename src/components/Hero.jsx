import React from 'react';
import { Camera, MapPin, Sparkles, CheckCircle2, Search } from 'lucide-react';
import { Badge, Button, Mascot } from './ui';

export default function Hero({ onAction }) {
  return (
    <section className="hero-section">
      <div className="container hero-grid">
        <div className="hero-content">
          <div>
            <Badge tone="coral" dot={false} style={{ marginBottom: '1rem' }}>
              <Sparkles size={14} />
              <span>Verity Smart Waste Assistant</span>
            </Badge>
            <h1 className="heading-display">
              Identify Waste Fast.{' '}
              <span className="text-coral">Sort With Confidence.</span>
            </h1>
          </div>

          <p className="subheading" style={{ maxWidth: '560px' }}>
            Snap a photo or type any household item to get instant AI classification, India BBMP bin placement, hazard alerts, and door-step municipal pickup scheduling.
          </p>

          <div className="hero-cta-row">
            <Button variant="coral" size="lg" onClick={() => onAction('Waste Scanner')}>
              <Camera size={18} />
              <span>Scan Waste Item</span>
            </Button>
            <Button variant="secondary" size="lg" onClick={() => onAction('Report Waste')}>
              <MapPin size={18} className="text-coral" />
              <span>Request Collection</span>
            </Button>
          </div>

          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: '1.25rem',
              paddingTop: '1rem',
              borderTop: '1px solid rgba(15, 23, 42, 0.08)',
              fontSize: '0.86rem',
              color: 'var(--text-secondary)',
              fontWeight: 500,
            }}
          >
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem' }}>
              <CheckCircle2 size={16} className="text-eco" />
              <span>Calibrated Top-3 AI Predictions</span>
            </span>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem' }}>
              <Search size={16} className="text-coral" />
              <span>BBMP Bin & Item Search</span>
            </span>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem' }}>
              <MapPin size={16} className="text-eco" />
              <span>GPS-Pinned Pickups</span>
            </span>
          </div>
        </div>

        <div className="hero-visual-card">
          <div className="hero-visual-grid">
            <div className="hero-mascot-stage">
              <div>
                <span
                  style={{
                    fontSize: '0.72rem',
                    fontWeight: 700,
                    textTransform: 'uppercase',
                    letterSpacing: '0.08em',
                    color: 'var(--coral-400)',
                  }}
                >
                  Eco-Bot Ready
                </span>
                <div style={{ fontSize: '1.15rem', fontWeight: 700, marginTop: '0.25rem' }}>
                  Live AI Waste Triage
                </div>
                <div style={{ fontSize: '0.84rem', color: 'var(--text-on-navy-muted)', marginTop: '0.25rem' }}>
                  Wet, Dry, Hazardous & E-Waste guidance
                </div>
              </div>
              <Mascot state="idle" size={76} className="animate-float" />
            </div>

            <div className="hero-photo-frame">
              <img
                src="/hero-visual.jpg"
                alt="Community waste sorting and sustainable collection"
                loading="eager"
              />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
