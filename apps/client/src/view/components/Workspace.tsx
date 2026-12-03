import { AnimatePresence } from 'motion/react';

import { useJob } from '@/app/jobs/queries';
import { useSession } from '@/app/session/useSession';
import { pendingQuestion } from '@/domain/questions';

import { useNarrowScreen } from '../useNarrowScreen';
import { ClipQuestionWorkspace } from './ClipQuestionWorkspace';
import { DraftTrimWorkspace } from './DraftTrimWorkspace';
import { DroneViewOverlay } from './DroneViewOverlay';
import { FlightDock } from './FlightDock';
import { JobPanel } from './JobPanel';
import { PairingWorkspace } from './PairingWorkspace';
import { StartPanel } from './StartPanel';
import { useMapSync } from './useMapSync';

/**
 * Everything over the map that follows the current job: the side panel (start or job) and the
 * question or result views beside it.
 */
export function Workspace() {
  const jobId = useSession((s) => s.jobId);
  const droneView = useSession((s) => s.droneView);
  const { data: job } = useJob(jobId);
  const narrow = useNarrowScreen();
  useMapSync(job ?? null);

  const pairing = pendingQuestion(job, 'pair_points');
  const choosingClip = pendingQuestion(job, 'choose_clip');
  const photo = job?.result?.photo ?? null;
  const track = job?.result?.track ?? null;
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
