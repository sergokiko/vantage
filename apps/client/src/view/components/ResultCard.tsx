import { Check, Copy, Download, Eye, Navigation, ScanSearch, TriangleAlert } from 'lucide-react';
import { useState } from 'react';

import { useMap } from '../MapContext';
import { useSession } from '@/app/session/useSession';
import { formatLat, formatLon, formatMeters } from '@/core/format';
import { toCzml, toGeoJson, toKml } from '@/domain/exports';
import { takeNear } from '@/domain/track';
import { haversineM } from '@/domain/vec';
import type { Job, LocalizationResult } from '@/domain/model';

import { Button } from '../ui/Button';
import { Compass } from './Compass';
import { ConfidenceBadge } from './ConfidenceBadge';
import { DebugDialog } from './DebugDialog';

function download(name: string, mime: string, body: string) {
  const url = URL.createObjectURL(new Blob([body], { type: mime }));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-xl bg-white/4 px-3 py-2.5 ring-1 ring-white/6">
      <div className="text-[11px] font-medium tracking-wide text-ink-400 uppercase">{label}</div>
      <div className="tnum mt-0.5 text-[15px] font-semibold">{value}</div>
      {sub && <div className="tnum text-xs text-ink-400">{sub}</div>}
    </div>
  );
}

export function ResultCard({ job, result }: { job: Job; result: LocalizationResult }) {
  const { view } = useMap();
  const droneView = useSession((s) => s.droneView);
  const setDroneView = useSession((s) => s.setDroneView);
  const truth = useSession((s) => s.groundTruth);
  const playbackTime = useSession((s) => s.playbackTime);
  const [copied, setCopied] = useState(false);
  const [debugOpen, setDebugOpen] = useState(false);
  const estimate = result.photo ?? result.track?.samples[0] ?? null;
  if (!estimate) return null;
  const p = estimate.pose.position;
  const alt = estimate.altitude;
  const base = (job.media?.filename ?? 'location').replace(/\.[^.]+$/, '');

  const copy = async () => {
    await navigator.clipboard.writeText(`${p.lat.toFixed(7)}, ${p.lon.toFixed(7)}`);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <section className="space-y-3" data-testid="result">
      <div className="flex flex-wrap items-center gap-2">
        <ConfidenceBadge confidence={estimate.confidence} provenance={estimate.provenance} />
      </div>

      <div className="rounded-xl bg-white/4 p-3 ring-1 ring-white/6">
        <div className="flex items-start justify-between gap-2">
          <div>
            <div className="text-[11px] font-medium tracking-wide text-ink-400 uppercase">
              {result.track ? 'Flight start' : 'Camera position'}
            </div>
            <div className="tnum mt-0.5 font-mono text-[15px]" data-testid="coordinates">
              {formatLat(p.lat)}
              <br />
              {formatLon(p.lon)}
            </div>
          </div>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => void copy()}
            icon={copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
          >
            {copied ? 'Copied' : 'Copy'}
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <Stat
          label="Above ground"
          value={formatMeters(alt?.aglM)}
          sub={alt?.groundM != null ? `ground ${formatMeters(alt.groundM)} (ellipsoid)` : undefined}
        />
        <Stat
          label="Altitude"
          value={formatMeters(alt?.mslM ?? p.height)}
          sub={`${formatMeters(p.height)} ellipsoidal`}
        />
        {result.track ? (
          <>
            <Stat
              label="Flight"
              value={formatMeters(result.track.lengthM)}
              sub={
                result.track.breaks.length > 0
                  ? `${result.track.samples.length} positions · ${result.track.breaks.length + 1} takes`
                  : `${result.track.samples.length} positions`
              }
            />
            <Stat label="Duration" value={`${result.track.durationS.toFixed(1)} s`} />
          </>
        ) : (
          <>
            <div className="col-span-1 rounded-xl bg-white/4 px-3 py-2.5 ring-1 ring-white/6">
              <Compass heading={estimate.pose.heading} pitch={estimate.pose.pitch} />
            </div>
            <Stat
              label="Field of view"
              value={`${estimate.pose.hfov.toFixed(1)}°`}
              sub={estimate.quality ? `${estimate.quality.inliers} matched points` : 'from lens metadata'}
            />
          </>
        )}
      </div>

      {truth && result.photo && (
        <p className="rounded-lg bg-hint-400/10 px-3 py-2 text-xs text-hint-400" data-testid="truth-error">
          Demo ground truth: {haversineM(p, truth).toFixed(1)} m horizontal,{' '}
          {Math.abs(p.height - truth.height).toFixed(1)} m vertical off the true camera.
        </p>
      )}

      {result.warnings.length > 0 && (
        <ul className="space-y-1.5">
          {result.warnings.map((w) => (
            <li key={w} className="flex gap-2 rounded-lg bg-warn-400/8 px-3 py-2 text-xs text-warn-400">
              <TriangleAlert className="mt-px size-3.5 shrink-0" /> {w}
            </li>
          ))}
        </ul>
      )}

      <div className="grid grid-cols-2 gap-2">
        <Button
          variant="primary"
          size="sm"
          icon={<Navigation className="size-3.5" />}
          onClick={() =>
            result.photo
              ? view.flyToEstimate(result.photo)
              : result.track && view.flyToTrack(takeNear(result.track, playbackTime))
          }
        >
          Fly to drone
        </Button>
        {result.photo && (
          <Button
            size="sm"
            icon={<Eye className="size-3.5" />}
            onClick={() => setDroneView(!droneView)}
            aria-pressed={droneView}
          >
            {droneView ? 'Exit drone view' : 'View from drone'}
          </Button>
        )}
        {Object.keys(job.artifacts).some((k) => k === 'overlay' || k === 'matches') && (
          <Button size="sm" icon={<ScanSearch className="size-3.5" />} onClick={() => setDebugOpen(true)}>
            Why this pose?
          </Button>
        )}
        <ExportMenu
          onPick={(fmt) => {
            if (fmt === 'kml')
              download(`${base}.kml`, 'application/vnd.google-earth.kml+xml', toKml(result, base));
            if (fmt === 'geojson')
              download(`${base}.geojson`, 'application/geo+json', JSON.stringify(toGeoJson(result), null, 2));
            if (fmt === 'czml' && result.track)
              download(`${base}.czml`, 'application/json', JSON.stringify(toCzml(result.track), null, 2));
          }}
          hasTrack={!!result.track}
        />
      </div>
      {result.attributions.length > 0 && (
        <p className="text-[11px] text-ink-500">3D data: {result.attributions.join('; ')}</p>
      )}
      <DebugDialog
        open={debugOpen}
        onOpenChange={setDebugOpen}
        artifacts={job.artifacts}
        quality={estimate.quality}
      />
    </section>
  );
}

function ExportMenu({
  onPick,
  hasTrack,
}: {
  onPick: (fmt: 'kml' | 'geojson' | 'czml') => void;
  hasTrack: boolean;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div className="relative">
      <Button
        size="sm"
        className="w-full"
        icon={<Download className="size-3.5" />}
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
      >
        Export
      </Button>
      {open && (
        <div className="absolute right-0 bottom-10 z-20 w-40 overflow-hidden rounded-xl bg-ink-700 py-1 shadow-xl ring-1 ring-white/10">
          {(['kml', 'geojson', ...(hasTrack ? (['czml'] as const) : [])] as const).map((f) => (
            <button
              key={f}
              type="button"
              className="block w-full px-3 py-1.5 text-left text-[13px] hover:bg-white/8"
              onClick={() => {
                onPick(f);
                setOpen(false);
              }}
            >
              {f === 'kml' ? 'KML (Google Earth)' : f === 'geojson' ? 'GeoJSON' : 'CZML (Cesium)'}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
