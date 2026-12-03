# Architecture

Both apps use the same ports-and-adapters layering as the reference CMS project. Dependencies point inwards, and
the build checks them:

```mermaid
flowchart TB
  subgraph server [apps/server · Python]
    direction TB
    root_s[root<br/>composition root] --> i12e_s[i12e<br/>adapters]
    root_s --> app_s
    i12e_s --> app_s[app<br/>use-case services + ports]
    app_s --> domain_s[domain<br/>entities, value objects, maths]
    domain_s --> core_s[core<br/>errors, clock, ids, progress, cancellation]
  end
  subgraph client [apps/client · TypeScript]
    direction TB
    root_c[root] --> view_c[view<br/>React components]
    root_c --> i12e_c[i12e<br/>HTTP, SSE, Cesium]
    view_c --> app_c[app<br/>hooks, session store, ports]
    i12e_c --> app_c
    app_c --> domain_c[domain<br/>contract types, camera maths, exports]
  end
  client -- OpenAPI contract --> server
```

- **Server:** `import-linter` forbids imports that go outward, and keeps frameworks (FastAPI,
  pydantic, torch, OpenGL, OpenCV...) out of `domain`/`core`. Both run in `make check` and in CI.
- **Client:** `eslint-plugin-boundaries` does the same.
- **One thing per file.** A server module holds one service or one adapter (each geocoder, matcher,
  runner and tile source has its own file); a client file holds one component or one hook. The only
  pairs kept together are a context with the hook that reads it, and the query hooks for one kind of
  server data.

## Server

| layer | what lives there | examples |
|---|---|---|
| `domain` | pure, framework-free model and maths | `geo/frames` (WGS84 ↔ ECEF ↔ ENU), `camera/pose` (the one canonical pose: ECEF position + camera→ECEF rotation, OpenCV axes), `camera/conventions` (DJI gimbal, Cesium heading/pitch/roll, OpenGL), `job/job` (the job state machine), `localization/confidence` |
| `app` | use cases; each feature owns its ports (one `Protocol` per file) | `cascade/run_cascade_service`, `metadata/extract_metadata_service`, `coarse/estimate_region_service`, `fine/localize_image_service`, `manual/solve_from_pairs_service`, `video/localize_video_service`, `verify/verify_altitude_service`, `jobs/create_job_service` |
| `i12e` | adapters named after their technology | `metadata/exiftool`, `telemetry/srt`, `geoid/pyproj`, `tiles/` (3D Tiles client, GLB decoder, synthetic city), `render/moderngl`, `matching/kornia`, `geoguess/anthropic`, `geocode`, `video/pyav`, `youtube/ytdlp`, `persistence/sqlite` + `fs`, `events/memory_broker`, `runner`, `transport/http` |
| `root` | the only place that knows concrete classes; settings choose adapters | `container.py` (Google tiles vs. Cesium ion vs. URL vs. the synthetic demo city) |

**Where seams are, and why.** Ports exist only where something really varies, or where a fake makes a test
possible:
- `ReferenceScene` (Google, ion, URL or the synthetic tileset; a headless-browser renderer was the planned fallback);
- `FeatureMatcher` (LightGlue, LoFTR);
- `GeoGuesser` and `Geocoder`;
- `JobStore`, `MediaStore`, `JobRunner`, `JobEvents`;
- `FrameExtractor`, `VideoDownloader`.

The PnP solver (`app/fine/pose_solver.py`) is plain OpenCV + SciPy with **no** port: nothing varies
there.

### The job: a resumable state machine

```
queued ──start──▶ running ──succeed──▶ done
   ▲                │  └──fail──▶ failed
   │              ask
   │                ▼
   └──answer── awaiting_input        (any non-terminal) ──cancel──▶ cancelled
```

- **Stages and questions.** `stage` names the cascade step: ingest → metadata → coarse → fine | track
  → verify. A stage either returns the next stage, or asks a typed question (`ChooseClipRequest`,
  `ChooseRegionRequest`, `PairPointsRequest`). Answering re-queues the job at the stage that asked.
  Only the cascade asks: the services return what they found (the video service, for instance,
  "the anchor frame needs point pairs"), so a question such as point pairing exists once, with its
  rules (street-level spots on a flat map) in one place. Point pairs that don't agree are asked for
  again, naming the pair that doesn't fit, rather than failing the job.
- **One entry point per situation.** `LocalizeImageService.anchor` searches with no pose to start
  from; `refine` perturbs a known one (GPS, the previous video frame). `VerifyAltitudeService` is the
  one place altitudes meet the 3D ground: a GPS pose before refining, a photo, a flight track.
- **Persistence and live updates.** The job and everything stages learned (`JobContext`) are saved to
  SQLite after every step. A generic, type-hint-driven codec does the saving, so the domain carries
  no serialisation code. Each save is pushed to the browser over Server-Sent Events. A refresh or a
  shared `?job=` link restores the state.
- **Cancellation and errors.** Cancellation is cooperative: a token is checked between steps and
  inside long loops, so a running job is never overwritten. Unexpected exceptions fail the job with a
  generic message, and the details are logged.
- **Scaling path.** Jobs run on a small in-process worker pool (`ThreadJobRunner`). To scale out, swap
  that adapter for a queue (Redis/arq, Celery) feeding GPU workers. The app layer does not change.

### Render-and-match in one picture

```
photo ──resize──▶ query (640 px) ─┐
                                  ├─ ALIKED + LightGlue ─▶ 2D↔2D ─ lift via XYZ buffer ─▶ 2D↔3D ─▶ PnP-RANSAC
anchor ─▶ candidate cameras ─▶ OpenGL render (RGB + per-pixel ENU XYZ + sky mask) ┘
            (ring: azimuth × distance × pitch)

promising viewpoint ─▶ solve ─▶ re-render from the solution ─▶ still matches tightly? ─▶ stop searching
best ─▶ joint PnP (+ focal) ─▶ 2-3 × (re-render at 1024 px ─▶ match ─▶ PnP) ─▶ plausibility + confidence
```

- **Shared frame.** All geometry is in a local East-North-Up frame with a float64 origin, so float32
  GPU buffers keep millimetre precision.
- **Tiles.** They load once per job, in distance bands (fine near the anchor, coarse for the skyline),
  are held only in memory, and are dropped when the job ends. Transient tile-server errors are
  retried; a nested tileset or tile that keeps failing only leaves its own area out (above 10%
  missing, the area is reported as unavailable).

### Video: takes, anchors, tracks

```
video ─▶ one decode pass ─▶ frames every ~2.5 s (1280 px, for matching)
                         └▶ thumbnails 4/s (96 px) ─▶ cut detection ─▶ take of every frame
longest take ─▶ keyframe ─▶ anchor (render-and-match, or the cascade's pairs) ─▶ track both ways
                 lost 3 frames in a row ─▶ one search around the last good pose ─▶ still lost ─▶ stop
next-longest takes ─▶ recognise place (vision model) ─▶ anchor ─▶ track      (≤ 4 takes, time-boxed)
                                                   └▶ FlightTrack(samples, breaks = where takes start)
```

`FlightTrack.breaks` keeps takes apart end to end: verification loads 3D ground per take, the client
never interpolates or draws a line across a break, and exports write one line (KML/GeoJSON) or one
entity (CZML) per take.

## Client

| layer | what lives there |
|---|---|
| `domain` | the generated API contract (`contract.gen.ts`, the shared vocabulary, like the CMS's shared domain package); camera maths (`camera.ts`: frustum corners, fitting the photo over the 3D view), `track.ts` (pose at any video time, takes, never across a cut), `exports.ts` (KML/GeoJSON/CZML), `cascade.ts` (how stages are presented) |
| `app` | ports (`JobsApi`, `JobEvents`, `MapView`), TanStack Query hooks (server state, kept live by SSE with a polling fallback), the Zustand session store (UI state: drone view, pairing, playback) |
| `i12e` | `HttpJobsApi` (openapi-fetch; XHR for upload progress), `SseJobEvents` (zod-validated stream), `CesiumMapView` (lazy-loaded; render-on-demand) |
| `view` | components; they only talk to ports through hooks |
| `root` | `AppRoot`: picks the adapters; `Providers`: the contexts every screen needs (tests reuse it with fakes) |

- **Map orientation.** Cesium is driven with ECEF direction/up vectors from the server, never with
  re-derived Euler angles. So there is exactly one orientation convention in the system, and it is
  property-tested.
- **Photo fit.** "View from drone" letterboxes the photo in the canvas, then sets Cesium's FOV so the
  photo's field of view covers exactly that rectangle (`fitDroneView`, unit-tested).

## Testing strategy

| level | how |
|---|---|
| domain maths | Hypothesis property tests (round trips across DJI / ENU / Cesium / OpenGL / OpenCV; ECEF vs. pyproj) |
| app services | hand-written fakes per port (`tests/fakes`), one test per cascade branch |
| adapters | real libraries on fixtures: ExifTool JSON, SRT files, a generated Draco tileset, OpenGL projection exactness, the EGM96 grid |
| pipeline | golden render-and-match on a procedural city, from degraded "photos" with known pose; real numbers asserted |
| API | the composed app in demo mode through HTTP: photo, video+SRT, pin → auto-match, video without telemetry, errors, SSE |
| client | Vitest + Testing Library with fake ports (no WebGL needed) |
| end to end | Playwright: production build + real backend in demo mode + WebGL (SwiftShader) |
| accuracy | `eval/run_eval.py`: hides metadata of photos with known pose, reports error statistics |
