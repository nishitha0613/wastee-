import React from 'react';
import { Inbox } from 'lucide-react';

export function EmptyState({
  icon: Icon = Inbox,
  title = 'Nothing here yet',
  description = 'Once data is available, it will appear right here.',
  action,
}) {
  return (
    <div className="ui-empty-state">
      <div className="ui-empty-icon">
        <Icon size={26} strokeWidth={1.9} />
      </div>
      <h3 style={{ fontSize: '1.08rem', fontWeight: 700 }}>{title}</h3>
      <p className="text-muted" style={{ fontSize: '0.9rem', maxWidth: 400 }}>
        {description}
      </p>
      {action && <div style={{ marginTop: '0.5rem' }}>{action}</div>}
    </div>
  );
}

export default EmptyState;
