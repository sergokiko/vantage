# Vantage: where was this drone shot taken?

Drop in an aerial **photo or drone video** (or paste a YouTube link). Vantage finds **where the camera
was in 3D**: latitude, longitude and altitude, viewing direction and field of view. For a video it finds
the **flight path**. It shows the result on photorealistic 3D tiles, where you can look **through the
drone's camera** with the photo laid exactly over the 3D city. It works on phones too (the side panel becomes a
bottom sheet), and the panel folds away to show the whole map.

![Photo located by matching it to the 3D city](docs/images/05-auto-matched.png)

| Drone photo with GPS | View from the drone | Flight video synced to its 3D path |
|---|---|---|
| ![](docs/images/02-photo-located.png) | ![](docs/images/03-view-from-drone.png) | ![](docs/images/07-flight-track.png) |

**On real data** (Google Photorealistic 3D Tiles, a 5-minute YouTube montage of Vienna with no
telemetry): the app recognised the place, split the video into its 33 takes, and located and tracked
4 of them across the city. Riding along at 2:08, the video frame lies exactly on the 3D city
(map data © Google):

| A located take at the Prater | Riding along: the video frame over the 3D tiles |
|---|---|
| ![](docs/images/08-youtube-montage.png) | ![](docs/images/09-youtube-ride-along.png) |

## How it works

The app tries the cheapest reliable method first. It asks you only when it is unsure, and then for the smallest
useful hint. Every result says how it was found and how sure it is.

```mermaid
flowchart LR
  A[photo / video / link] --> M{metadata?<br/>EXIF, DJI XMP, .SRT,<br/>embedded telemetry}
  M -- GPS --> V[verify against<br/>3D ground]
  M -- none --> C[rough area<br/>hint · title · AI · geocoding]
  C -- unsure --> Q1[/ask: pick a place<br/>or drop a pin/]
  Q1 --> F
  C -- landmark --> F[render & match<br/>vs 3D tiles → PnP]
  F -- weak --> Q2[/ask: pair 4-6 points,<br/>pre-filled/]
  Q2 --> V
  F -- confident --> V
  V --> R[pose + confidence<br/>+ “why this pose?”]
```

1. **Metadata.** ExifTool reads GPS, DJI's `drone-dji` XMP (gimbal yaw, pitch and roll; absolute and
   relative altitude) and the telemetry some drones embed in their MP4s. A parser reads DJI `.SRT`
   flight logs (bracketed and legacy layouts, including the `longtitude` misspelling; legacy logs
   carry only the height above take-off, which is placed on the 3D ground at take-off). A video's
   own GPS tag is one point, not a flight path: it sets the search area and the frames are located
   from there.
   Sea-level altitudes are converted to the WGS84 ellipsoid with EGM96, because 3D tiles live on the
   ellipsoid; the difference is about 45 m in Vienna and over 100 m elsewhere. The result is then
   checked against the 3D ground below the drone. Real DJI tags contradict each other surprisingly
   often, so two rules (each confirmed by rendering the 3D tiles from both candidate poses) decide:
   on consumer drones, whose camera cannot turn far from the airframe, a gimbal yaw more than 20°
   off the compass heading is overruled (seen up to 180° off); and when the absolute altitude
   disagrees with "3D ground + take-off-relative altitude", the latter wins (seen 60–80 m off).
   By default a photo's GPS pose is then **checked against the 3D city** (render-and-match seeded
   from it), which also corrects heading and altitude; if that match is not confident, the GPS pose
   stands, with a warning.
2. **Rough area.** Clues are fused in order of trust:
   - your optional hint;
   - the video's title, description, tags and location (YouTube);
   - a vision model (Claude) that names the place and the **geocodable landmarks** it sees.

   Only a landmark that geocodes counts as a precise anchor. When the model names several, one that
   others agree with beats a lone one, such as a mountain kilometres behind the city. Coordinates a
   language model states itself are weak evidence. The model's other observations (the direction the camera faces, the lens (a zoomed-in skyline from kilometres away is far narrower than a drone's), its
   height, the distance to the subject, the other landmarks in view) place the first viewpoints of
   the 3D search. If the model is unsure, its likeliest landmark is still **tried** by
   matching: a wrong place cannot produce a confident 3D match, so this costs time, never correctness.
   Only if that fails, or there is no landmark at all, do you get suggested places or drop a pin.
   The map then shows place names and borders over the 3D city, and a search box flies to a city or
   landmark by name. A landmark is pinned for you; for a city, you click the spot.
3. **Exact pose: render and match.** Around the anchor, the server loads 3D tiles once (fine LOD near
   the anchor, coarse further out).
   - It renders candidate drone viewpoints offscreen with OpenGL. Each render also writes, per pixel,
     the 3D point that pixel sees.
   - Features are matched (ALIKED + LightGlue), so every matched pixel becomes a 2D→3D pair.
   - PnP + RANSAC solves the camera pose, estimating the focal length too if it is unknown.
   - A promising viewpoint is **confirmed** by re-rendering from its solved pose. Repetitive facades
     fool single views, but a wrong pose loses its matches when re-rendered.
   - It then refines by re-rendering from the estimate.

   Physically implausible poses (rolled, underground, far from the area) are rejected. Confidence comes
   from the number of inliers, the reprojection error and how much of the image the matches cover.
   If nothing convincing turns up, a second, wider search runs before you are asked anything: all
   round the landmark, nearer and farther, zoomed in and out (up to a minute of CPU, no AI calls).
4. **Fallback: point pairing.** If matching isn't convincing, you click 4–6 spots in the photo and
   on the 3D map, with pairs pre-filled from the partial match. PnP solves the pose. If the pairs
   don't agree, the question comes back naming the pair that doesn't fit, with your pairs offered
   again, instead of failing the job.
5. **One flight per video.** Drone videos are often several flights cut together, and the task is
   one flight. Picking a video opens a trimmer before anything is uploaded, like a phone's video
   editor: a filmstrip of the whole video with a start and an end handle, and while a handle is
   dragged the preview and a bubble above it show the frame under it. For a link, the server
   downloads the video, finds its takes and asks with the same trimmer, the whole video selected
   and every take one click away. Everything after that (frames, cuts, place recognition, a flight
   log) only looks at the chosen part.
6. **Video without telemetry.** The cuts between takes are found first (edited drone videos are
   montages). A keyframe of the longest take is anchored as above; the other frames of that take are
   tracked both ways, each seeded from its neighbour's pose with the focal length fixed. If tracking
   is lost, the frame is searched for once around the last good position; if that fails too, the
   track stops in that direction rather than searching on every remaining frame. Then the next-longest takes are each recognised, anchored and
   tracked on their own. The result is one flight path per take, never joined across a cut.
7. **Verify.** The app checks the altitude against the 3D ground. A flight log that starts at
   take-off puts the whole path on the 3D ground there, even when the chosen part starts mid-air.
   "View from drone" puts the map camera at the pose with your photo overlaid (opacity slider and
   swipe), so you can see whether it lines up.

## Accuracy

There are two kinds of evidence, and they mean different things:

| | data | horizontal error (median / p90) | rotation error (median / p90) |
|---|---|---|---|
| Synthetic benchmark ([report](docs/accuracy-synthetic.md)) | 20 random drone shots of a procedural city, photometrically degraded; pin 150 m off; focal length unknown | **0.03 m / 0.08 m** (20/20 located) | **0.04° / 0.07°** |
| Golden test (CI) | four fixed cases incl. a pin 260 m off | 0.1–0.4 m | < 0.07° |
| Video without telemetry | 12 s demo flight, compared with its hidden SRT log | 0.36 m median, 0.67 m max (24/24 frames) | — |
| **Real photos, from nothing** ([report](docs/accuracy-real-auto.md)) | 29 CC-licensed DJI photos from Wikimedia Commons vs Google 3D Tiles; only the pixels: the vision model recognises the place; focal length unknown | **4.2 m / 23 m** (11/29 located automatically in the latest run, 13/29 in the one before: the vision model does not always name the same landmark first. Every other photo ends in a question, none in a wrong answer) | **1.4° / 2.5°** |
| Real photos, from a rough pin ([report](docs/accuracy-real.md)) | the 11 of them whose gimbal angles allow placing a pin 150 m off what the camera looks at | 12.6 m / 33 m (8/11) | 1.9° / 5.2° |

The synthetic numbers prove the geometry and the search work end to end. They were re-measured
after a matcher fix (LightGlue's confidence had been read as a distance, so most of the best matches
were thrown away): the median error went from 0.22 m to 0.03 m, with about 15 times more verified
matches per photo, and a confidently wrong pose (SYN_0017, 103 m off) is now found to 2 cm. The
real-photo runs below predate that fix and have not been re-run yet (`make eval-real`, about an
hour, needs the tile and Anthropic keys). The real-photo numbers are the honest ones: against Google's meshes (other lighting and season, trees and cars "melted"
into the surface) and measured against the photos' own GPS, which is itself only good to a few
metres (rotation is scored only where the gimbal tags are usable). Most misses are generic places
(housing estates, a river), small villages with coarse meshes, or places the model named wrongly;
they end in "pick a place" or point pairing. Some cities (Lviv and Kyiv, checked) have no 3D
buildings in Google's tiles at all, only an aerial photo on the terrain. The app detects this and
says so: there, only photos looking steeply down can match. Read [docs/LIMITATIONS.md](docs/LIMITATIONS.md)
before trusting a number.

## Quick start

**Demo mode** needs no keys. A synthetic city stands in for Google tiles, with sample photo and
video files that carry ground truth:

```bash
make setup          # uv sync + npm install  (needs: uv, Node 22, ExifTool)
make dev-demo       # API on :8000 (generates the demo city on first start)
make dev-client     # UI on http://localhost:5173 → "Try a sample"
```

**With real data:** copy `apps/server/.env.example` to `apps/server/.env` and set:

| variable | what for |
|---|---|
| `LOCATOR_GOOGLE_MAPS_API_KEY` | Photorealistic 3D Tiles (Map Tiles API) for display *and* matching. Google returns 403 for projects billed in the EEA; use `LOCATOR_TILESET__KIND=ion` with `LOCATOR_CESIUM_ION_TOKEN` as an alternative. |
| `LOCATOR_ANTHROPIC_API_KEY` | optional: AI place recognition (`claude-opus-5-5`, structured output) |

```bash
make dev-server
make dev-client
```

Run it in Docker (linux/amd64, CPU):

```bash
LOCATOR_DEMO=1 docker compose -f ops/docker/compose.yml up --build
```

Then open http://localhost:8000.

**Put it online** on an Ubuntu server with root SSH access (2 CPUs and 4 GB of memory are enough):

```bash
make deploy SERVER=root@SERVER_IP
```

The first run installs Docker, copies the keys from `apps/server/.env` and puts the app behind Caddy,
which adds HTTPS and a password (saved on your machine in `ops/deploy/secrets/`, which git ignores).
The address is `https://vantage.<ip-with-dashes>.sslip.io`, a free name for the server's IP, unless
you pass `SITE=your.domain`. Later runs ship the current code and restart it
([ops/deploy/deploy.sh](ops/deploy/deploy.sh)). YouTube refuses downloads from data-centre servers,
so the online version takes uploads only; YouTube links work when you run it on your own machine.

YouTube links use yt-dlp, and only links to one YouTube video are accepted (the server never fetches
any other URL). A video up to 20 minutes is downloaded whole, at most 1080p, with its progress
shown; a longer one is cut to its first 20 minutes. YouTube hides its video
formats behind a JavaScript challenge: the solver (yt-dlp-ejs) is a dependency, and it runs on
whichever JavaScript runtime the server has, Node.js 22+ (on most developer machines, and in the
Docker image) or deno. Without one, links fail with a clear "upload the file instead" message.

## Architecture

The repository is a monorepo in the same ports-and-adapters shape as the reference CMS project: `domain`, `app` (use-case services with
one port per file), `i12e` (adapters), `root` (composition root, constructor injection) and `core`.
Import rules **enforce** the layers: `import-linter` on the server and `eslint-plugin-boundaries`
on the client. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and the [ADRs](docs/adr).

```
apps/server     Python 3.12 · FastAPI · OpenGL (moderngl) · kornia · OpenCV · PyAV · yt-dlp · anthropic
apps/client     React 19 · TypeScript (strict) · CesiumJS · TanStack Query · Zustand · Tailwind · Radix
packages/api-contract   OpenAPI generated from the server → typed client (CI fails on drift)
tests/e2e       Playwright against demo mode (real backend, production build, WebGL)
ops/docker      single image: API + built client
ops/deploy      the live server: Caddy (HTTPS, login) in front of that image
docs            architecture, limitations, data sources & privacy, accuracy reports, ADRs
```

## Quality gates

| | |
|---|---|
| server | ruff (lint + format), mypy `--strict`, import-linter layer contracts, **309 pytest tests**: unit (geodesy and pose conventions property-tested with Hypothesis against pyproj; parsers on fixtures; every cascade branch with hand-written fakes), integration (renderer projection, 3D Tiles decoding, geoid, HTTP API end to end), golden render-and-match pipeline; coverage gate 80% overall (domain/app/core at 90%) |
| client | strict TypeScript, ESLint (`strictTypeChecked` + layer boundaries), Prettier, **133 Vitest tests** with fake ports (domain maths, view models, components); coverage gate 80% lines |
| end to end | **4 Playwright journeys** against the real backend in demo mode: photo with GPS, drop a pin and auto-match, video with flight log, trim a video to one flight |
| CI | `.github/workflows/ci.yml`: server · client · contract drift · e2e |

```bash
make check       # all fast gates, both apps
make test-slow   # rendering, matching and API end-to-end tests (~1 min, CPU)
make coverage    # the whole server suite with the 80% coverage gate, as CI runs it
make e2e         # Playwright
```

## Data sources, terms and privacy

This is a prototype. By decision it **uses Google Photorealistic 3D Tiles beyond their terms**: for
render-and-match as well as display, and YouTube videos are downloaded with yt-dlp. Both are
deliberate trade-offs for detection power. The risks, the mitigations already in place (tiles held in
memory for one job only, attribution always shown, uploads deleted after 24 h, AI use limited to
files without GPS) and a production path on open or licensed data are written up in
[docs/DATA_SOURCES_AND_PRIVACY.md](docs/DATA_SOURCES_AND_PRIVACY.md).

## Run the real-world evaluation

```bash
make eval-photos   # 29 CC-licensed DJI photos from Wikimedia Commons (~30 MB, not committed)
make eval-real     # needs the tiles + Anthropic keys in apps/server/.env; about an hour on a laptop CPU
```

The photos keep their GPS (and, where Wikimedia served it, the gimbal angles); the pipeline only
sees the pixels. `docs/accuracy-real.md` starts from a rough pin 150 m off what the camera looks
at; `docs/accuracy-real-auto.md` starts from nothing: the vision model must recognise the place.

## What's next

The full list is in [docs/LIMITATIONS.md](docs/LIMITATIONS.md#next-steps). In short:
- a larger real-photo benchmark, and tuning the confidence thresholds on it;
- Structure-from-Motion for smoother video paths;
- lens distortion;
- a GPU worker queue instead of the in-process runner;
- licensed reference data for production.
