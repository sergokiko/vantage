import { Crosshair, MapPin } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';

import { useServerConfig } from '@/app/config/queries';
import { useSubmitInput } from '@/app/jobs/queries';
import type { ChooseRegionRequest, GeoPoint, Job, Place, Region } from '@/domain/model';

import { useMap } from '../MapContext';
import { Button } from '../ui/Button';
import { Spinner } from '../ui/Spinner';
import { PlaceSearch } from './PlaceSearch';

/** A search hit this small is a spot to search from, not just somewhere to fly to. */
const PINNABLE_RADIUS_M = 1500;
/** A city is framed on its centre, close enough to read district and landmark names. */
const CITY_VIEW_RADIUS_M = 4000;

/** "Where was this taken?": pick a suggested place, search for one, or click the map. */
export function RegionPrompt({ job, request }: { job: Job; request: ChooseRegionRequest }) {
  const submit = useSubmitInput(job.id);
  const { view, ready } = useMap();
  const placeSearch = useServerConfig().data?.placeSearch ?? false;
  const [picking, setPicking] = useState(request.candidates.length === 0);
  const [pin, setPin] = useState<{ at: GeoPoint; label: string } | null>(null);

  const placePin = useCallback(
    (at: GeoPoint, label: string) => {
      setPin({ at, label });
      view.setMarkers([{ id: 'pin', position: at, label: '', tone: 'accent' }]);
    },
    [view],
  );

  useEffect(() => {
    if (!ready || !picking) return undefined;
    return view.onSurfaceClick((p) => placePin(p, 'your pin'));
  }, [ready, picking, view, placePin]);
  useEffect(() => () => view.setMarkers([]), [view]);
  // The photorealistic city has no names on it: show place names and borders while one is chosen.
  useEffect(() => {
    if (!ready) return undefined;
    view.setPlaceLabels(true);
    return () => view.setPlaceLabels(false);
  }, [ready, view]);

  const goTo = (place: Place) => {
    view.flyToArea(place.center, Math.min(place.radiusM, CITY_VIEW_RADIUS_M));
    setPicking(true);
    if (place.isLandmark || place.radiusM <= PINNABLE_RADIUS_M) {
      placePin(place.center, place.label);
    } else {
      setPin(null); // a whole city: the user still clicks the spot
      view.setMarkers([]);
    }
  };

  const choose = (r: Region) =>
    submit.mutate({ kind: 'region', center: r.center, radiusM: Math.min(r.radiusM, 1500), label: r.label });

  return (
    <div className="rounded-xl bg-warn-400/8 p-3.5 ring-1 ring-warn-400/25" data-testid="region-prompt">
      <p className="text-sm font-medium text-ink-50">{request.question}</p>
      {request.candidates.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {request.candidates.map((c) => (
            <button
              key={`${c.center.lat},${c.center.lon}`}
              type="button"
              onClick={() => choose(c)}
              disabled={submit.isPending}
              className="rounded-full bg-white/8 px-3 py-1.5 text-[13px] ring-1 ring-white/10 transition hover:bg-accent-400/15 hover:ring-accent-400/40"
            >
              {c.label}
              <span className="ml-1.5 text-ink-400">{Math.round(c.confidence * 100)}%</span>
            </button>
          ))}
        </div>
      )}
      {placeSearch && <PlaceSearch onPick={goTo} />}
      <div className="mt-3 flex items-center gap-2">
        <Button
          size="sm"
          variant={picking ? 'primary' : 'secondary'}
          onClick={() => setPicking((p) => !p)}
          icon={<Crosshair className="size-3.5" />}
        >
          {picking ? 'Click the map…' : 'Drop a pin'}
        </Button>
        {pin && (
          <Button
            size="sm"
            variant="primary"
            disabled={submit.isPending}
            icon={submit.isPending ? <Spinner className="size-3.5" /> : <MapPin className="size-3.5" />}
            onClick={() =>
              submit.mutate({
                kind: 'region',
                center: { ...pin.at, height: 0 },
                radiusM: 400,
                label: pin.label,
              })
            }
          >
            Search here
          </Button>
        )}
      </div>
      {picking && (
        <p className="mt-2 text-xs text-ink-400">
          {pin
            ? 'Click the map to move the pin, or search from here. Within a few hundred metres is enough.'
            : 'Click near the main building or landmark in the picture. Within a few hundred metres is enough.'}
        </p>
      )}
      {submit.error && <p className="mt-2 text-xs text-bad-400">{submit.error.message}</p>}
    </div>
  );
}
