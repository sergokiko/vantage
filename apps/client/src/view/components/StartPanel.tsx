import {
  ArrowRight,
  Building2,
  Crosshair,
  FileVideo,
  ImageUp,
  Link2,
  MapPin,
  Scissors,
  UploadCloud,
  X,
} from 'lucide-react';
import { useCallback, useEffect, useRef, useState, type DragEvent } from 'react';

import { useCreateLinkJob, useCreateUploadJob, useServerConfig } from '@/app/jobs/queries';
import { useSession } from '@/app/session/useSession';
import { formatBytes } from '@/core/format';
import { formatClock, toClip } from '@/domain/clip';
import { splitFiles } from '@/domain/files';
import type { Clip, GeoPoint, Sample } from '@/domain/model';
import { youtubeVideoId } from '@/domain/youtube';

import { Button } from '../ui/Button';
import { Spinner } from '../ui/Spinner';
import { Switch } from '../ui/Switch';
import { Panel } from './Panel';
import { SampleChips } from './SampleChips';
import { VideoTrimmer } from './VideoTrimmer';
import { useNarrowScreen } from '../useNarrowScreen';

function RemoveButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      className="-mr-1 grid size-6 shrink-0 place-items-center rounded-md text-ink-400 hover:bg-white/10 hover:text-ink-50"
    >
      <X className="size-3.5" />
    </button>
  );
}

export function StartPanel() {
  const config = useServerConfig().data;
  const startJob = useSession((s) => s.startJob);
  const [progress, setProgress] = useState<number | null>(null);
  const upload = useCreateUploadJob(setProgress);
  const link = useCreateLinkJob();
  const [media, setMedia] = useState<File | null>(null);
  const [sidecar, setSidecar] = useState<File | null>(null);
  const [url, setUrl] = useState('');
  const [hint, setHint] = useState('');
  const [refineGps, setRefineGps] = useState(true);
  const [dragging, setDragging] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const draft = useSession((s) => s.videoDraft);
  const setVideoDraft = useSession((s) => s.setVideoDraft);
  const setDraftSpan = useSession((s) => s.setDraftSpan);
  const setDraftDuration = useSession((s) => s.setDraftDuration);
  // On a phone the trimmer sits in this sheet, next to "Locate the camera", not in a panel of its own.
  const narrow = useNarrowScreen();

  // A picked video opens the trimmer on the right, before anything is uploaded.
  useEffect(() => {
    setVideoDraft(media?.type.startsWith('video') ? URL.createObjectURL(media) : null);
  }, [media, setVideoDraft]);

  const accept = useCallback((files: File[]) => {
    const split = splitFiles(files);
    if (split.media) setMedia(split.media);
    if (split.sidecar) setSidecar(split.sidecar);
    setNotice(split.rejected.length ? `Ignored ${split.rejected.map((f) => f.name).join(', ')}` : null);
  }, []);

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    accept(Array.from(e.dataTransfer.files));
  };

  const busy = upload.isPending || link.isPending;
  const error = upload.error ?? link.error;
  const aiMissing = config !== undefined && !config.aiGeolocation; // known only once the config is in
  const isPhoto = media?.type.startsWith('image') ?? false;

  // Place recognition is always on: the server uses it whenever it has a vision model, so a file
  // without GPS is never sent straight to "drop a pin" because a switch was left off.
  // `mutate` (not mutateAsync): failures surface through `upload.error` / `link.error`, never as unhandled rejections.
  const uploadFiles = (
    file: File,
    log: File | null,
    truth: GeoPoint | null = null,
    refine = refineGps,
    clip?: Clip,
  ) => {
    upload.mutate(
      {
        file,
        sidecar: log ?? undefined,
        hint: hint || undefined,
        allowAi: true,
        refineGps: refine && file.type.startsWith('image'),
        clip: file.type.startsWith('video') ? clip : undefined,
      },
      { onSuccess: (job) => startJob(job.id, URL.createObjectURL(file), truth) },
    );
  };

  // Samples show each method on its own: the GPS sample stays a pure metadata result.
  const runSample = (files: File[], sample: Sample) => {
    const split = splitFiles(files);
    if (split.media)
      uploadFiles(split.media, split.sidecar, sample.truth ?? null, false, { startS: 0, endS: null });
  };

  const locate = () => {
    if (!media) return;
    // The part chosen in the trimmer; if the browser could not read the video, the server asks.
    const clip = draft?.span && draft.duration ? toClip(draft.span, draft.duration) : undefined;
    uploadFiles(media, sidecar, null, refineGps, clip);
  };

  const linkReady = youtubeVideoId(url) !== null;
  const fetchLink = () => {
    if (!linkReady || busy) return;
    link.mutate(
      { url, hint: hint || undefined, allowAi: true },
      { onSuccess: (job) => startJob(job.id, null) },
    );
  };

  /** Forget a picked file (the trimmer closes with it), so another file, a photo or a link can follow. */
  const removeMedia = () => {
    setMedia(null);
    setNotice(null);
    if (input.current) input.current.value = ''; // picking the same file again must still register
  };

  return (
    <Panel label="Find where it was shot">
      <div
        className="flex-1 overflow-y-auto p-5"
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        <h1 className="text-xl font-semibold tracking-tight">Find where it was shot</h1>
        <p className="mt-1.5 text-[13px] leading-relaxed text-ink-300">
          Drop an aerial photo or drone video. Vantage reads its GPS if present, otherwise recognises the
          place and aligns the image with a photorealistic 3D city to recover the camera's exact position and
          view.
        </p>

        <button
          type="button"
          onClick={() => input.current?.click()}
          className={`mt-5 flex w-full flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed px-4 py-7 text-center transition-colors ${
            dragging
              ? 'border-accent-400 bg-accent-400/8'
              : 'border-white/12 hover:border-white/25 hover:bg-white/3'
          }`}
          data-testid="dropzone"
        >
          <UploadCloud className={`size-8 ${dragging ? 'text-accent-400' : 'text-ink-400'}`} />
          <span className="text-sm font-medium">
            {narrow ? 'Choose a photo or video' : 'Drop a photo or video here'}
          </span>
          <span className="text-xs text-ink-400">
            JPEG, PNG, MP4, MOV · add the DJI .SRT log for videos · up to {config?.maxUploadMb ?? 1024} MB
          </span>
        </button>
        <input
          ref={input}
          type="file"
          multiple
          className="hidden"
          accept="image/*,video/*,.srt"
          data-testid="file-input"
          onChange={(e) => accept(Array.from(e.target.files ?? []))}
        />
        <p className="mt-3 flex gap-2 text-xs leading-relaxed text-ink-400" data-testid="coverage-note">
          <Building2 className="mt-0.5 size-3.5 shrink-0 text-ink-300" aria-hidden />
          <span>
            Works best where the map shows 3D buildings. In places without them, or outside towns, finding the
            camera is much harder unless the file has GPS.
          </span>
        </p>

        {(media || sidecar) && (
          <ul className="mt-3 space-y-1.5" aria-label="Selected files">
            {media && (
              <li className="flex items-center gap-2 rounded-lg bg-white/5 px-3 py-2 text-[13px]">
                {media.type.startsWith('video') ? (
                  <FileVideo className="size-4 text-accent-400" />
                ) : (
                  <ImageUp className="size-4 text-accent-400" />
                )}
                <span className="truncate">{media.name}</span>
                <span className="ml-auto text-ink-400">{formatBytes(media.size)}</span>
                <RemoveButton label={`Remove ${media.name}`} onClick={removeMedia} />
              </li>
            )}
            {media?.type.startsWith('video') && (
              <li className="flex items-center gap-2 rounded-lg bg-warn-400/8 px-3 py-2 text-[13px] text-warn-400 ring-1 ring-warn-400/20">
                <Scissors className="size-4" />
                <span data-testid="chosen-part">
                  {draft?.span && draft.duration
                    ? draft.span.start <= 0.05 && draft.span.end >= draft.duration - 0.05
                      ? `Whole video, ${formatClock(draft.duration)}`
                      : `Flight ${formatClock(draft.span.start)}–${formatClock(draft.span.end)} of ${formatClock(draft.duration)}`
                    : 'Choose the flight on the right'}
                </span>
              </li>
            )}
            {sidecar && (
              <li className="flex items-center gap-2 rounded-lg bg-white/5 px-3 py-2 text-[13px]">
                <MapPin className="size-4 text-accent-400" />
                <span className="truncate">{sidecar.name}</span>
                <span className="ml-auto text-ink-400">flight log</span>
                <RemoveButton label={`Remove ${sidecar.name}`} onClick={() => setSidecar(null)} />
              </li>
            )}
          </ul>
        )}
        {narrow && draft && (
          <div className="mt-3">
            <VideoTrimmer
              src={draft.url}
              duration={draft.duration}
              span={draft.span}
              onSpanChange={setDraftSpan}
              onDuration={setDraftDuration}
            />
          </div>
        )}
        {notice && <p className="mt-2 text-xs text-warn-400">{notice}</p>}

        {config?.demo && !media && !url && (
          <SampleChips samples={config.samples} onPick={runSample} disabled={busy} />
        )}

        {config?.youtube && !media && (
          <div className="mt-4">
            <div className="flex items-center gap-3 text-[11px] font-semibold tracking-wide text-ink-500 uppercase">
              <span className="h-px flex-1 bg-white/8" />
              <span className="whitespace-nowrap">or YouTube drone flight video link</span>
              <span className="h-px flex-1 bg-white/8" />
            </div>
            <form
              className="mt-3 flex items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                fetchLink();
              }}
            >
              <label className="flex min-w-0 flex-1 items-center gap-2 rounded-xl bg-white/5 px-3 ring-1 ring-white/8 focus-within:ring-accent-400/60">
                <Link2 className="size-4 shrink-0 text-ink-400" />
                <input
                  value={url}
                  onChange={(e) => setUrl(e.target.value.trim())}
                  placeholder="https://youtube.com/watch?v=…"
                  className="h-10 min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-ink-500"
                  aria-label="Video link"
                  aria-describedby={url && !linkReady ? 'link-hint' : undefined}
                />
              </label>
              <Button
                type="submit"
                variant={linkReady ? 'primary' : 'secondary'}
                disabled={!linkReady || busy}
                icon={link.isPending ? <Spinner /> : <ArrowRight className="size-4" />}
              >
                Fetch
              </Button>
            </form>
            {url && !linkReady && (
              <p id="link-hint" className="mt-2 text-xs text-ink-400">
                Only YouTube video links can be fetched; upload other videos as a file.
              </p>
            )}
          </div>
        )}

        <label className="mt-4 block">
          <span className="text-[13px] font-medium text-ink-200">
            Where was it taken? <span className="font-normal text-ink-500">(optional)</span>
          </span>
          <input
            value={hint}
            onChange={(e) => setHint(e.target.value)}
            maxLength={200}
            placeholder="e.g. Prague, or Charles Bridge"
            className="mt-1.5 h-10 w-full rounded-xl bg-white/5 px-3 text-sm ring-1 ring-white/8 outline-none placeholder:text-ink-500 focus:ring-accent-400/60"
          />
        </label>

        {/* Only what the user can act on: the photo switch, or a server without place recognition. */}
        {(aiMissing || isPhoto) && (
          <div className="mt-4 rounded-xl bg-white/3 p-3 ring-1 ring-white/6">
            {aiMissing && (
              <p className="text-[13px] text-ink-400" data-testid="ai-notice">
                AI place recognition is not set up on this server. If the file has no GPS, you'll drop a pin
                roughly where it was taken.
              </p>
            )}
            {isPhoto && (
              <div className={aiMissing ? 'mt-3 border-t border-white/6 pt-3' : undefined}>
                <Switch
                  checked={refineGps}
                  onCheckedChange={setRefineGps}
                  label={
                    <span className="inline-flex items-center gap-1.5">
                      <Crosshair className="size-3.5 text-accent-400" />
                      Check GPS against the 3D city
                    </span>
                  }
                  description="Drones often record the camera's heading or altitude wrongly. Matching the photo to the 3D city corrects them (adds about 20 s)."
                />
              </div>
            )}
          </div>
        )}

        {error && (
          <p className="mt-3 rounded-lg bg-bad-400/10 px-3 py-2 text-[13px] text-bad-400" role="alert">
            {error.message}
          </p>
        )}
      </div>

      <div className="border-t border-white/6 p-4">
        <Button
          variant="primary"
          size="lg"
          className="w-full"
          disabled={busy || !media}
          onClick={locate}
          icon={upload.isPending ? <Spinner /> : <MapPin className="size-4" />}
        >
          {upload.isPending
            ? progress !== null
              ? `Uploading ${(progress * 100).toFixed(0)}%`
              : 'Starting…'
            : 'Locate the camera'}
        </Button>
      </div>
    </Panel>
  );
}
