import { Landmark, MapPin, Search } from 'lucide-react';
import { useEffect, useState, type KeyboardEvent } from 'react';

import { useSearchPlaces } from '@/app/places/queries';
import type { Place } from '@/domain/model';

import { Spinner } from '../ui/Spinner';

const DEBOUNCE_MS = 350;

/** "Search a city or landmark": finds places by name so the map can fly there. */
export function PlaceSearch({ onPick }: { onPick: (place: Place) => void }) {
  const [text, setText] = useState('');
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const results = useSearchPlaces(query);

  useEffect(() => {
    const t = setTimeout(() => setQuery(text.trim()), DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [text]);

  const pick = (place: Place) => {
    onPick(place);
    setText(place.label);
    setOpen(false);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Escape') setOpen(false);
    if (e.key !== 'Enter') return;
    e.preventDefault();
    const first = query === text.trim() ? results.data?.[0] : undefined;
    if (first) pick(first);
    else setQuery(text.trim()); // search now instead of waiting for the pause in typing
  };

  const places = results.data ?? [];
  const showList = open && query.length >= 2 && !results.isFetching && results.isSuccess;

  return (
    <div className="mt-3">
      <label className="flex items-center gap-2 rounded-xl bg-white/5 px-3 ring-1 ring-white/10 focus-within:ring-accent-400/60">
        <Search className="size-4 shrink-0 text-ink-400" />
        <input
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setOpen(true);
          }}
          onKeyDown={onKeyDown}
          placeholder="Search a city or landmark"
          aria-label="Search for a place"
          className="h-9 min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-ink-500"
        />
        {results.isFetching && <Spinner className="size-3.5" />}
      </label>
      {showList && (
        <ul
          aria-label="Places found"
          className="mt-1.5 overflow-hidden rounded-xl bg-ink-900/95 ring-1 ring-white/10"
        >
          {places.length === 0 && <li className="px-3 py-2 text-xs text-ink-400">No place by that name.</li>}
          {places.map((p) => (
            <li key={`${p.center.lat},${p.center.lon}`}>
              <button
                type="button"
                onClick={() => pick(p)}
                className="flex w-full items-start gap-2 px-3 py-2 text-left transition hover:bg-white/6"
              >
                {p.isLandmark ? (
                  <Landmark className="mt-0.5 size-3.5 shrink-0 text-accent-400" />
                ) : (
                  <MapPin className="mt-0.5 size-3.5 shrink-0 text-ink-400" />
                )}
                <span className="min-w-0">
                  <span className="block truncate text-[13px] text-ink-50">{p.label}</span>
                  {p.detail && <span className="block truncate text-xs text-ink-400">{p.detail}</span>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {results.error && <p className="mt-1.5 text-xs text-bad-400">{results.error.message}</p>}
    </div>
  );
}
