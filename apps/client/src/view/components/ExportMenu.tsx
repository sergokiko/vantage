import { Download } from 'lucide-react';
import { useState } from 'react';

import { toCzml, toGeoJson, toKml } from '@/domain/exports';
import type { LocalizationResult } from '@/domain/model';

import { saveFile } from '../saveFile';
import { Button } from '../ui/Button';

type Format = 'kml' | 'geojson' | 'czml';

const LABEL: Record<Format, string> = {
  kml: 'KML (Google Earth)',
  geojson: 'GeoJSON',
  czml: 'CZML (Cesium)',
};

/** Saves a result for other tools: KML, GeoJSON, and CZML for a flight track. */
export function ExportMenu({ result, name }: { result: LocalizationResult; name: string }) {
  const [open, setOpen] = useState(false);
  const formats: Format[] = result.track ? ['kml', 'geojson', 'czml'] : ['kml', 'geojson'];

  const save = (format: Format) => {
    if (format === 'kml')
      saveFile(`${name}.kml`, 'application/vnd.google-earth.kml+xml', toKml(result, name));
    if (format === 'geojson')
      saveFile(`${name}.geojson`, 'application/geo+json', JSON.stringify(toGeoJson(result), null, 2));
    if (format === 'czml' && result.track)
      saveFile(`${name}.czml`, 'application/json', JSON.stringify(toCzml(result.track), null, 2));
    setOpen(false);
  };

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
          {formats.map((f) => (
            <button
              key={f}
              type="button"
              className="block w-full px-3 py-1.5 text-left text-[13px] hover:bg-white/8"
              onClick={() => save(f)}
            >
              {LABEL[f]}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
