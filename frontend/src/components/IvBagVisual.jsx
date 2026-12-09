import React from "react";

/**
 * Compact clinical SVG IV bag level gauge with animated liquid surface.
 */
export function IvBagVisual({ percent = 0, status = "Active", critical = false, warning = false }) {
  const clamped = Math.max(0, Math.min(100, percent));
  const fillHeight = (clamped / 100) * 58;
  const fillY = 74 - fillHeight;

  let fillColor = "#0284c7"; // medical sky-600
  let accentColor = "#38bdf8";
  if (critical || status === "Alert") {
    fillColor = "#ef4444";
    accentColor = "#fca5a5";
  } else if (warning) {
    fillColor = "#f59e0b";
    accentColor = "#fcd34d";
  } else if (status === "Paused" || status === "Idle") {
    fillColor = "#94a3b8";
    accentColor = "#cbd5e1";
  }

  return (
    <svg
      viewBox="0 0 64 96"
      className="h-20 w-14 shrink-0"
      aria-label={`IV bag ${Math.round(clamped)}% full`}
    >
      {/* Top hanger hook */}
      <circle cx="32" cy="8" r="3.5" fill="none" stroke="#94a3b8" strokeWidth="2.5" />
      <rect x="24" y="12" width="16" height="5" rx="2" fill="#cbd5e1" />

      {/* Clip path for IV bag interior */}
      <defs>
        <clipPath id={`bag-clip-${Math.round(clamped)}-${status}`}>
          <rect x="11" y="17" width="42" height="58" rx="9" />
        </clipPath>
      </defs>

      {/* Bag body background */}
      <rect
        x="10"
        y="16"
        width="44"
        height="60"
        rx="10"
        fill="#f8fafc"
        stroke={critical ? "#fca5a5" : "#cbd5e1"}
        strokeWidth="2"
      />

      {/* Liquid fill */}
      <g clipPath={`url(#bag-clip-${Math.round(clamped)}-${status})`}>
        <rect
          x="10"
          y={fillY}
          width="44"
          height={fillHeight + 4}
          fill={fillColor}
          fillOpacity="0.88"
          className="transition-all duration-500"
        />
        {clamped > 2 && (
          <ellipse
            cx="32"
            cy={fillY}
            rx="22"
            ry="2.5"
            fill={accentColor}
            fillOpacity="0.7"
            className="transition-all duration-500"
          />
        )}
      </g>

      {/* Measurement tick marks */}
      <line x1="15" y1="31" x2="21" y2="31" stroke="#64748b" strokeWidth="1.2" strokeOpacity="0.6" />
      <line x1="15" y1="45" x2="23" y2="45" stroke="#64748b" strokeWidth="1.2" strokeOpacity="0.6" />
      <line x1="15" y1="59" x2="21" y2="59" stroke="#64748b" strokeWidth="1.2" strokeOpacity="0.6" />

      {/* Bottom drip port & chamber */}
      <rect x="28" y="76" width="8" height="6" rx="1.5" fill="#cbd5e1" />
      <path d="M32 82 L32 92" stroke="#94a3b8" strokeWidth="2.2" strokeLinecap="round" />
      {status === "Active" && clamped > 0 && (
        <circle cx="32" cy="89" r="2.2" fill={fillColor} className="animate-pulse" />
      )}
    </svg>
  );
}
