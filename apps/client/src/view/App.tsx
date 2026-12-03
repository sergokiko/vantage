import { AnimatePresence } from 'motion/react';
import { useEffect, useState } from 'react';

import { useDeps } from '@/app/deps';
import { useJob, useServerConfig } from '@/app/jobs/queries';
import { useSession } from '@/app/session/useSession';

import { DroneViewOverlay } from './components/DroneViewOverlay';
import { FlightDock } from './components/FlightDock';
import { JobPanel } from './components/JobPanel';
import { MapCanvas } from './components/MapCanvas';
import { PairingWorkspace } from './components/PairingWorkspace';
import { StartPanel } from './components/StartPanel';
import { TopBar } from './components/TopBar';
import { ClipQuestionWorkspace, DraftTrimWorkspace } from './components/TrimWorkspace';
import { useMapSync } from './components/useMapSync';
import { useNarrowScreen } from './useNarrowScreen';
import { MapContext } from './MapContext';
import { TooltipProvider } from './ui/Tooltip';

export function App() {
  const config = useServerConfig();
  const { createMapView } = useDeps();
  const [view] = useState(createMapView);
  const [ready, setReady] = useState(false);
  useUrlJobSync();

  return (
    <TooltipProvider>
      <MapContext.Provider value={{ view, ready }}>
        <div className="relative h-full w-full overflow-hidden bg-ink-950">
          {config.data && <MapCanvas tileset={config.data.tileset} onReady={setReady} />}
          <TopBar config={config.data ?? null} />
          <Workspace />
        </div>
      </MapContext.Provider>
    </TooltipProvider>
  );
}

function Workspace() {
  const jobId = useSession((s) => s.jobId);
  const droneView = useSession((s) => s.droneView);
  const { data: job } = useJob(jobId);
  useMapSync(job ?? null);

  const pairing =
    job?.status === 'awaiting_input' && job.pendingInput?.kind === 'pair_points' ? job.pendingInput : null;
  const choosingClip =
    job?.status === 'awaiting_input' && job.pendingInput?.kind === 'choose_clip' ? job.pendingInput : null;
  const photo = job?.result?.photo ?? null;
  const track = job?.result?.track ?? null;
  const narrow = useNarrowScreen();
  // On a phone a question panel (pairing, which flight) takes the screen; the side panel only says
  // "see the panel" then, so it steps aside.
  const sheetAside = narrow && Boolean(pairing || choosingClip);
  return (
    <>
      <AnimatePresence mode="wait">
        {sheetAside ? null : job ? <JobPanel key={job.id} job={job} /> : <StartPanel key="start" />}
      </AnimatePresence>
      {droneView && photo && job?.media && <DroneViewOverlay estimate={photo} photoUrl={job.media.url} />}
      {track && job?.media && <FlightDock track={track} videoUrl={job.media.url} clip={job.clip} />}
      {pairing && job && <PairingWorkspace job={job} request={pairing} />}
      {!job && !narrow && <DraftTrimWorkspace />}
      {choosingClip && job && <ClipQuestionWorkspace key={job.id} job={job} request={choosingClip} />}
    </>
  );
}

/** Keep ?job=<id> in the address bar so a refresh (or a shared link) restores the job. */
function useUrlJobSync() {
  const jobId = useSession((s) => s.jobId);
  const startJob = useSession((s) => s.startJob);
  useEffect(() => {
    const fromUrl = new URLSearchParams(window.location.search).get('job');
    if (fromUrl && /^job_[0-9a-f]{16}$/.test(fromUrl)) startJob(fromUrl, null);
  }, [startJob]);
  useEffect(() => {
    const url = new URL(window.location.href);
    if (jobId) url.searchParams.set('job', jobId);
    else url.searchParams.delete('job');
    window.history.replaceState(null, '', url);
  }, [jobId]);
}
