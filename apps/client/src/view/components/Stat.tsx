/** One figure on the result card: a label, the value, and an optional second line. */
export function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-xl bg-white/4 px-3 py-2.5 ring-1 ring-white/6">
      <div className="text-[11px] font-medium tracking-wide text-ink-400 uppercase">{label}</div>
      <div className="tnum mt-0.5 text-[15px] font-semibold">{value}</div>
      {sub && <div className="tnum text-xs text-ink-400">{sub}</div>}
    </div>
  );
}
