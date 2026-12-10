import React from 'react';

/**
 * Custom SVG Coral Eco-Bot Mascot (Verity Design Language)
 * Supports states: 'idle' | 'thinking' | 'success' | 'warning' | 'error'
 */
export function Mascot({ state = 'idle', size = 84, className = '' }) {
  const accentMap = {
    idle: '#F26B5B',
    thinking: '#F68779',
    success: '#2E855E',
    warning: '#D97706',
    error: '#DC2626',
  };
  const visorAccent = accentMap[state] || '#F26B5B';

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 120 120"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      role="img"
      aria-label={`Eco-Bot mascot in ${state} state`}
    >
      {/* Subtle aura */}
      <circle cx="60" cy="64" r="48" fill={visorAccent} fillOpacity="0.12" />

      {/* Antenna */}
      <line x1="60" y1="18" x2="60" y2="28" stroke="#0F172A" strokeWidth="4" strokeLinecap="round" />
      <circle cx="60" cy="14" r="6" fill={visorAccent} stroke="#0F172A" strokeWidth="3" />

      {/* Ears / Side Pods */}
      <rect x="16" y="50" width="10" height="24" rx="5" fill="#F26B5B" stroke="#0F172A" strokeWidth="3" />
      <rect x="94" y="50" width="10" height="24" rx="5" fill="#F26B5B" stroke="#0F172A" strokeWidth="3" />

      {/* Head Shell (Coral) */}
      <rect x="24" y="28" width="72" height="58" rx="22" fill="#F26B5B" stroke="#0F172A" strokeWidth="3.5" />

      {/* Highlight sheen */}
      <path d="M36 36H84" stroke="#FAD3CD" strokeWidth="3" strokeLinecap="round" strokeOpacity="0.7" />

      {/* Visor (Deep Navy) */}
      <rect x="33" y="42" width="54" height="32" rx="12" fill="#0F172A" />

      {/* Facial Expressions per State */}
      {state === 'idle' && (
        <>
          <circle cx="48" cy="56" r="4.5" fill="#FAF7F2" />
          <circle cx="72" cy="56" r="4.5" fill="#FAF7F2" />
          <circle cx="49.5" cy="54.5" r="1.5" fill="#F26B5B" />
          <circle cx="73.5" cy="54.5" r="1.5" fill="#F26B5B" />
          <path d="M52 65C55 68 65 68 68 65" stroke="#F68779" strokeWidth="2.8" strokeLinecap="round" />
        </>
      )}

      {state === 'thinking' && (
        <>
          <circle cx="46" cy="58" r="3" fill="#F68779" />
          <circle cx="60" cy="58" r="3" fill="#FAF7F2" />
          <circle cx="74" cy="58" r="3" fill="#F68779" />
        </>
      )}

      {state === 'success' && (
        <>
          <path d="M43 56L47 52L51 56" stroke="#4ADE80" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M69 56L73 52L77 56" stroke="#4ADE80" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M50 64C54 69 66 69 70 64" stroke="#4ADE80" strokeWidth="3" strokeLinecap="round" />
        </>
      )}

      {state === 'warning' && (
        <>
          <circle cx="48" cy="55" r="4" fill="#FBBF24" />
          <circle cx="72" cy="55" r="4" fill="#FBBF24" />
          <line x1="51" y1="66" x2="69" y2="66" stroke="#FBBF24" strokeWidth="3" strokeLinecap="round" />
        </>
      )}

      {state === 'error' && (
        <>
          <path d="M44 52L52 60M52 52L44 60" stroke="#F87171" strokeWidth="2.8" strokeLinecap="round" />
          <path d="M68 52L76 60M76 52L68 60" stroke="#F87171" strokeWidth="2.8" strokeLinecap="round" />
          <path d="M51 67C55 63 65 63 69 67" stroke="#F87171" strokeWidth="2.8" strokeLinecap="round" />
        </>
      )}

      {/* Collar & Eco Leaf Emblem */}
      <rect x="42" y="88" width="36" height="16" rx="8" fill="#0F172A" />
      <path
        d="M55 96C55 92.5 59 91 63 91C63 95 61 98.5 57.5 98.5C56 98.5 55 97.4 55 96Z"
        fill="#2E855E"
      />
    </svg>
  );
}

export default Mascot;
