import { Check, MousePointerClick, Sparkles, Trash2 } from 'lucide-react';
import { useEffect, useMemo, useRef } from 'react';

import { useSubmitInput } from '@/app/jobs/queries';
import { completePairs } from '@/app/session/sessionStore';
import { useSession } from '@/app/session/useSession';
import type { Job, PairPointsRequest } from '@/domain/model';

import { useMap } from '../MapContext';
import { Button } from '../ui/Button';
import { Spinner } from '../ui/Spinner';

/**
 * The manual fallback: click a spot in the photo, then the same spot on the 3D map.
 * Suggestions from the partial automatic match can be accepted in one click.
 */
export function PairingWorkspace({ job, request }: { job: Job; request: PairPointsRequest }) {
  const { view, ready } = useMap();
  const pairs = useSession((s) => s.pairs);
  const active = useSession((s) => s.activePair);
  const setPixel = useSession((s) => s.setPairPixel);
  const setWorld = useSession((s) => s.setPairWorld);
  const addPair = useSession((s) => s.addPair);
  const removePair = useSession((s) => s.removePair);
  const selectPair = useSession((s) => s.selectPair);
  const clearPairs = useSession((s) => s.clearPairs);
  const submit = useSubmitInput(job.id);
  const img = useRef<HTMLImageElement>(null);
  const complete = useMemo(() => completePairs(pairs), [pairs]);

  useEffect(() => {
    if (!ready) return;
    view.flyToRegion(request.region);
  }, [ready, view, request.region]);
  useEffect(() => clearPairs, [clearPairs]);

  useEffect(() => {
    if (!ready) return undefined;
    return view.onSurfaceClick((p) => setWorld(p));
  }, [ready, view, setWorld]);

  useEffect(() => {
    if (!ready) return;
    view.setMarkers([
      ...pairs.flatMap((p, i) =>
        p.world ? [{ id: `p${i}`, position: p.world, label: String(i + 1), tone: 'accent' as const }] : [],
      ),
      ...request.suggestions.map((s, i) => ({
        id: `s${i}`,
        position: s.world,
        label: '',
        tone: 'suggestion' as const,
      })),
    ]);
  }, [ready, view, pairs, request.suggestions]);
  useEffect(() => () => view.setMarkers([]), [view]);

  const onPhotoClick = (e: React.MouseEvent<HTMLImageElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const x = ((e.clientX - box.left) / box.width) * request.imageWidth;
    const y = ((e.clientY - box.top) / box.height) * request.imageHeight;
    setPixel([x, y]);
  };

  const useSuggestions = () => {
    for (const s of request.suggestions) addPair({ pixel: [s.pixel[0], s.pixel[1]], world: s.world });
  };

  const send = () =>
    submit.mutate({ kind: 'point_pairs', pairs: complete.map((p) => ({ pixel: p.pixel, world: p.world })) });

  return (
    <div
      className="glass absolute top-20 right-4 bottom-10 z-10 flex w-[min(560px,calc(100vw-460px))] flex-col overflow-hidden max-md:inset-x-2 max-md:top-16 max-md:bottom-[42%] max-md:z-20 max-md:w-auto"
      data-testid="pairing"
    >
      <div className="border-b border-white/6 p-4">
        <h2 className="text-sm font-semibold">Pair points</h2>
        <p className="mt-1 text-xs leading-relaxed text-ink-300">{request.question}</p>
        <p className="mt-2 flex items-center gap-1.5 text-xs text-accent-300">
          <MousePointerClick className="size-3.5" /> Point {Math.min(active, pairs.length) + 1}: click it in
          the photo, then on the 3D map.
        </p>
      </div>
      <div className="relative bg-black/30 p-3">
        <div className="relative mx-auto w-fit">
          <img
            ref={img}
            src={request.imageUrl}
            alt="Photo to pair"
            onClick={onPhotoClick}
            className="max-h-[42vh] cursor-crosshair rounded-lg"
            draggable={false}
          />
          {request.suggestions.map((s, i) => (
            <span
              key={`s${i}`}
              className="pointer-events-none absolute size-3 -translate-1/2 rounded-full border-2 border-hint-400"
              style={{
                left: `${(s.pixel[0] / request.imageWidth) * 100}%`,
                top: `${(s.pixel[1] / request.imageHeight) * 100}%`,
              }}
            />
          ))}
          {pairs.map((p, i) =>
            p.pixel ? (
              <span
                key={`p${i}`}
                className={`pointer-events-none absolute grid size-5 -translate-1/2 place-items-center rounded-full text-[10px] font-bold ${i === active ? 'bg-white text-ink-950' : 'bg-accent-400 text-ink-950'}`}
                style={{
                  left: `${(p.pixel[0] / request.imageWidth) * 100}%`,
                  top: `${(p.pixel[1] / request.imageHeight) * 100}%`,
                }}
              >
                {i + 1}
              </span>
            ) : null,
          )}
        </div>
      </div>
      <div className="flex-1 overflow-y-auto p-3">
        <ul className="space-y-1.5">
          {pairs.map((p, i) => (
            <li key={i}>
              <button
                type="button"
                onClick={() => selectPair(i)}
                className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-[13px] ${i === active ? 'bg-white/10 ring-1 ring-accent-400/40' : 'bg-white/4'}`}
              >
                <span className="grid size-5 place-items-center rounded-full bg-accent-400 text-[10px] font-bold text-ink-950">
                  {i + 1}
                </span>
                <span className={p.pixel ? 'text-ink-100' : 'text-ink-500'}>photo {p.pixel ? '✓' : '…'}</span>
                <span className={p.world ? 'text-ink-100' : 'text-ink-500'}>map {p.world ? '✓' : '…'}</span>
                <Trash2
                  className="ml-auto size-3.5 text-ink-400 hover:text-bad-400"
                  onClick={(e) => {
                    e.stopPropagation();
                    removePair(i);
                  }}
                  aria-label={`Remove point ${i + 1}`}
                />
              </button>
            </li>
          ))}
        </ul>
        {request.suggestions.length > 0 && (
          <Button
            size="sm"
            variant="ghost"
            className="mt-2"
            onClick={useSuggestions}
            icon={<Sparkles className="size-3.5 text-hint-400" />}
          >
            Use {request.suggestions.length} suggested pairs
          </Button>
        )}
        {submit.error && (
          <p className="mt-2 text-xs text-bad-400" role="alert">
            {submit.error.message}
          </p>
        )}
      </div>
      <div className="border-t border-white/6 p-3">
        <Button
          variant="primary"
          className="w-full"
          disabled={complete.length < request.minPairs || submit.isPending}
          onClick={send}
          icon={submit.isPending ? <Spinner /> : <Check className="size-4" />}
        >
          {complete.length < request.minPairs
            ? `Pair ${request.minPairs - complete.length} more point${request.minPairs - complete.length === 1 ? '' : 's'}`
            : `Solve with ${complete.length} pairs`}
        </Button>
      </div>
    </div>
  );
}
