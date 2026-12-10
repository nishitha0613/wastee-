import React from 'react';
import { Scan, MapPin, LineChart, ArrowRight } from 'lucide-react';
import { Badge, Button, Card } from './ui';

export default function HowItWorks({ onAction }) {
  const steps = [
    {
      num: '01',
      title: 'Scan or Search',
      icon: Scan,
      desc: 'Snap a waste item or search by name. View top-3 AI predictions, India BBMP bin colour, hazard alerts, and do/don’t checklists.',
      cta: 'Open Waste Scanner',
      target: 'Waste Scanner',
    },
    {
      num: '02',
      title: 'Pin & Request Pickup',
      icon: MapPin,
      desc: 'Need municipal pickup? Pin your exact coordinates with GPS or our interactive map and attach your scan report in one click.',
      cta: 'Request Collection',
      target: 'Report Waste',
    },
    {
      num: '03',
      title: 'Track Every Stage',
      icon: LineChart,
      desc: 'Follow your pickup lifecycle in real time from Submitted through Accepted, Scheduled, Collected, and Completed.',
      cta: 'View My Reports',
      target: 'My Reports',
    },
  ];

  return (
    <section className="how-section container">
      <div className="section-header-center">
        <Badge tone="navy" dot={false}>
          3-Step Citizen Workflow
        </Badge>
        <h2 className="section-title">How EcoCycle Works</h2>
        <p className="subheading">
          From uncertain packaging to verified disposal and scheduled community pickups—every step backed by live municipal data.
        </p>
      </div>

      <div className="steps-grid">
        {steps.map((step) => {
          const Icon = step.icon;
          return (
            <Card key={step.num} className="step-card">
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <div className="stat-icon-box">
                  <Icon size={21} />
                </div>
                <Badge tone="coral" dot={false}>
                  Step {step.num}
                </Badge>
              </div>
              <div>
                <h3 style={{ fontSize: '1.15rem', fontWeight: 700, marginBottom: '0.45rem' }}>
                  {step.title}
                </h3>
                <p className="text-muted" style={{ fontSize: '0.92rem', lineHeight: 1.6 }}>
                  {step.desc}
                </p>
              </div>
              <div style={{ marginTop: 'auto', paddingTop: '0.5rem' }}>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => onAction(step.target)}
                  style={{ width: '100%' }}
                >
                  <span>{step.cta}</span>
                  <ArrowRight size={15} />
                </Button>
              </div>
            </Card>
          );
        })}
      </div>

      <div className="cta-banner">
        <div style={{ maxWidth: 580 }}>
          <h3 style={{ color: 'var(--cream-50)', fontSize: '1.45rem', fontWeight: 800 }}>
            Unsure which bin your item belongs to?
          </h3>
          <p style={{ color: 'var(--text-on-navy-muted)', marginTop: '0.45rem', fontSize: '0.95rem' }}>
            Scan a photo or search our BBMP-aligned disposal knowledge base in seconds.
          </p>
        </div>
        <Button variant="coral" size="lg" onClick={() => onAction('Waste Scanner')}>
          <span>Launch Waste Scanner</span>
          <ArrowRight size={17} />
        </Button>
      </div>
    </section>
  );
}
