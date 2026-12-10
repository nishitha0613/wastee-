export function formatDate(dateStr, includeTime = false) {
  if (!dateStr) return '—';
  const d = new Date(dateStr);
  if (Number.isNaN(d.getTime())) return String(dateStr);
  return includeTime
    ? d.toLocaleString('en-IN', {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
    : d.toLocaleDateString('en-IN', {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
      });
}

export function formatDateTime(dateStr) {
  return formatDate(dateStr, true);
}

export function formatPercent(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return '—';
  return `${Math.round(Number(val) * 100)}%`;
}

export function getBbmpTone(binName = '') {
  const b = String(binName).toLowerCase();
  if (b.includes('green') || b.includes('wet') || b.includes('compost')) return 'eco';
  if (b.includes('blue') || b.includes('dry') || b.includes('recycl')) return 'blue';
  if (b.includes('red') || b.includes('hazard') || b.includes('biomed') || b.includes('sanitary')) return 'red';
  if (b.includes('e-waste') || b.includes('ewaste') || b.includes('electronic')) return 'amber';
  return 'navy';
}

export function normalizeGuidance(raw) {
  if (!raw) return null;
  if (typeof raw === 'string') {
    try {
      return JSON.parse(raw);
    } catch {
      return null;
    }
  }
  return raw;
}
