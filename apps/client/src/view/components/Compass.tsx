import { compassPoint } from '@/core/format';

/** Heading dial with a pitch indicator: how the camera was pointed. */
export function Compass({ heading, pitch }: { heading: number; pitch: number }) {
  return (
    <div className="flex items-center gap-3">
      <svg
        viewBox="0 0 64 64"
        className="size-14 shrink-0"
        role="img"
        aria-label={`Heading ${heading.toFixed(0)} degrees`}
      >
        <circle cx="32" cy="32" r="29" fill="rgb(255 255 255 / 0.04)" stroke="rgb(255 255 255 / 0.12)" />
        {[0, 90, 180, 270].map((a) => (
          <text
            key={a}
            x={32 + 21 * Math.sin((a * Math.PI) / 180)}
            y={32 - 21 * Math.cos((a * Math.PI) / 180) + 3}
            textAnchor="middle"
            fontSize="8"
            fill={a === 0 ? '#5eead4' : '#6b7a99'}
            fontWeight={600}
          >
            {['N', 'E', 'S', 'W'][a / 90]}
          </text>
        ))}
        <g transform={`rotate(${heading} 32 32)`}>
          <path d="M32 9 L37 33 L32 30 L27 33 Z" fill="#5eead4" />
        </g>
        <circle cx="32" cy="32" r="2.5" fill="#f5f7fb" />
      </svg>
      <div className="text-[13px] leading-tight">
        <div className="tnum font-medium">
          {heading.toFixed(0)}° {compassPoint(heading)}
        </div>
        <div className="tnum text-ink-400">
          {pitch < 0 ? `${(-pitch).toFixed(0)}° down` : `${pitch.toFixed(0)}° up`}
        </div>
      </div>
    </div>
  );
}
