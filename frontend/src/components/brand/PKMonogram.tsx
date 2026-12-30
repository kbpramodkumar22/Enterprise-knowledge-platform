export function PKMonogram({ size = 34 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 48 48"
      fill="none"
      aria-label="PK Monogram"
      style={{ flexShrink: 0, filter: "drop-shadow(0 0 10px rgba(34, 211, 238, 0.45))" }}
    >
      <defs>
        <linearGradient id="pk-hex-grad" x1="4" y1="4" x2="44" y2="44" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#22d3ee" />
          <stop offset="55%" stopColor="#3b82f6" />
          <stop offset="100%" stopColor="#8b5cf6" />
        </linearGradient>
      </defs>
      <polygon
        points="24,3 42,13.5 42,34.5 24,45 6,34.5 6,13.5"
        fill="rgba(10, 20, 48, 0.9)"
        stroke="url(#pk-hex-grad)"
        strokeWidth="2.2"
      />
      <path
        d="M14 32V16H20.5C23.5 16 25.3 17.6 25.3 20.2C25.3 22.8 23.5 24.4 20.5 24.4H16.8V32H14ZM16.8 22H20.2C21.8 22 22.7 21.3 22.7 20.2C22.7 19.1 21.8 18.4 20.2 18.4H16.8V22Z"
        fill="#f8fafc"
      />
      <path
        d="M27.2 32V16H30V23.2L35.6 16H39L32.8 23.7L39.3 32H35.8L30 24.4V32H27.2Z"
        fill="#22d3ee"
      />
    </svg>
  );
}
