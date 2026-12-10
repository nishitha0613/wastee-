import L from 'leaflet';

export const STATUS_COLORS = {
  submitted: '#D97706',
  accepted: '#0284C7',
  scheduled: '#7C3AED',
  collected: '#F26B5B',
  completed: '#2E855E',
  rejected: '#DC2626',
};

export function createStatusPinIcon(status = 'submitted', size = 28) {
  const color = STATUS_COLORS[String(status).toLowerCase()] || '#0F172A';
  const html = `
    <div style="
      width: ${size}px;
      height: ${size}px;
      border-radius: 50% 50% 50% 0;
      transform: rotate(-45deg);
      background: ${color};
      border: 2.5px solid #FFFFFF;
      box-shadow: 0 4px 10px rgba(15, 23, 42, 0.35);
      display: flex;
      align-items: center;
      justify-content: center;
    ">
      <div style="
        width: ${Math.round(size * 0.35)}px;
        height: ${Math.round(size * 0.35)}px;
        border-radius: 50%;
        background: #FFFFFF;
        transform: rotate(45deg);
      "></div>
    </div>
  `;
  return L.divIcon({
    html,
    className: 'ecocycle-map-pin',
    iconSize: [size, size],
    iconAnchor: [size / 2, size],
    popupAnchor: [0, -size + 4],
  });
}

export function createCoralPinIcon() {
  return createStatusPinIcon('collected', 32);
}
