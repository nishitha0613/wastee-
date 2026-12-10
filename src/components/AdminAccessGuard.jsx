import React from 'react';
import { ShieldAlert, Home } from 'lucide-react';
import { GlassPanel, Badge, Button, Mascot } from './ui';

export default function AdminAccessGuard({ onNavigate, attemptedTab = 'Admin Portal' }) {
  return (
    <section className="access-guard-wrap">
      <GlassPanel className="access-guard-card">
        <Mascot state="warning" size={76} />
        <Badge tone="amber">
          <ShieldAlert size={14} />
          <span>Restricted Route · {attemptedTab}</span>
        </Badge>
        <h1 className="section-title">Administrator Access Required</h1>
        <p className="subheading" style={{ fontSize: '0.95rem' }}>
          Only verified administrators can access municipal operations, analytics, user governance, and audit logs.
        </p>
        <div className="ui-alert ui-alert-warning" style={{ textAlign: 'left', width: '100%' }}>
          <ShieldAlert size={18} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>
            You are signed in as a <strong>Citizen</strong>. Return to your citizen dashboard to scan waste, submit pickups, or browse disposal guides.
          </span>
        </div>
        <Button variant="primary" onClick={() => onNavigate('Home')}>
          <Home size={16} />
          <span>Return to Citizen Home</span>
        </Button>
      </GlassPanel>
    </section>
  );
}
