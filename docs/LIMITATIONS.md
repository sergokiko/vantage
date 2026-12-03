# Limitations and honest caveats

## What has and has not been verified

- **Verified on the synthetic city:** metadata parsing, geoid conversion, render-and-match, the
  fallbacks, video tracking, the full UI and the API, by automated tests and a 20-photo benchmark.
- **Verified on real data** (Google Photorealistic 3D Tiles through Cesium ion, Claude for place
  recognition):
  - 29 openly licensed DJI photos from Wikimedia Commons, from the pixels alone: 11 located
    automatically, median 4.2 m from the photo's own GPS (p90 23 m), rotation 1.4° (p90 2.5°).
    No accepted answer was more than 30 m off; the other 18 end in a question
    ([report](accuracy-real-auto.md)). The previous run located 13. The vision model does not
    always name the same landmark first: the two photos missed this time started from a street
    and a skyscraper seen from afar, and both were located when run again. From a rough pin: 8 of 11, median 12.6 m
    ([report](accuracy-real.md)).
  - a 5-minute YouTube montage of Vienna without telemetry: 4 of its 33 takes located and tracked,
    the video frames lying on the 3D tiles when riding along.
  - Not verified: other tile sources against real data, and long or night videos.
- **Docker:** the image runs the live site on a 2-CPU, 4 GB Hetzner server behind Caddy
  ([ops/deploy](../ops/deploy/deploy.sh)). A headless server needed three fixes that CI could not show,
  because its machines carry desktop and developer packages: Mesa's EGL driver, the OpenGL library
  named by its runtime file name, and model weights stored where the app's user can read them.

## Where it works and where it won't

- **Works well:**
  - distinctive, well-mapped places;
  - oblique shots from 50–400 m;
  - zoomed-in skyline shots from a few kilometres away, when the vision model judges the lens
    and distance roughly right (London, below);
  - buildings filling a good part of the frame.
- **Works poorly or not at all** (the real-photo misses were of these kinds):
  - water, forest, fields, fog (a view of the Danube islands);
  - generic suburbs and housing estates with repetitive blocks (two Warsaw estates);
  - small villages, where Google's mesh is coarse (Pérouges);
  - places where Google has no 3D buildings, only an aerial photo on the terrain (Lviv and Kyiv,
    checked): photos looking steeply down can match, views across a skyline cannot;
  - places the vision model names wrongly (a Dresden campus taken for Erfurt);
  - very low shots (Google meshes are coarse at street level);
  - night;
  - heavy compression and motion blur;
  - nadir shots of featureless roofs.
- **Domain gap.** Google's meshes bake in one moment's lighting and season. Trees and cars are
  "melted" into the surface. Matching therefore relies on building edges, roofs and facades. The
  matcher (ALIKED + LightGlue) is chosen for robustness, and LoFTR is a dense fallback. A stronger
  dense matcher (RoMa, MASt3R) would help, but needs a GPU.

## Accuracy caveats

- **Metadata path:**
  - Consumer GNSS is good to about 2–5 m horizontally. Photos whose GPS was added by hand later (e.g. a
    Wikimedia "location" template) or rounded to whole arc-seconds (~30 m) are much worse.
  - DJI's `AbsoluteAltitude` was 60–80 m off on several real photos. When it disagrees with "3D ground
    below + take-off-relative altitude" by more than 25 m, the latter is used. That assumes the drone
    took off at about the height of the ground below the camera; from a hill or roof it is off by that
    difference (the visual check corrects it when it succeeds).
  - DJI's `GimbalYawDegree` was 30–190° off the compass heading on several consumer-drone photos
    (Mini 3 Pro, Mini 4 Pro, Mini SE, Air 2S). Their camera cannot turn that far from the airframe, so
    beyond 20° the compass heading (`FlightYawDegree`) is used; on drones with a freely turning gimbal
    (Zenmuse cameras) the gimbal yaw is kept. All-zero gimbal tags are treated as missing.
- **Focal length vs. distance.** With an unknown lens, focal length and distance trade off: a 1% FOV
  error moves the camera about 1% along its viewing axis. The FOV is estimated jointly and reported.
- **Lens distortion** is not modelled. DJI's built-in correction is usually on; wide action cameras
  would need a distortion model.
- **Real-world error is measured against the photos' own tags.** On real photos, "error" against
  EXIF GPS measures disagreement between two noisy estimates, not the error of either one; vertical
  truth is the weakest (see the reports' notes).

## Coarse location is the hardest part

Without a usable starting area, matching against 3D data is hopeless: the planet can't be searched.

- **Automatic path.** The app auto-anchors on a **geocodable landmark** that agrees with any other
  clue (hint, video title). When the model is unsure (it said 0.5 for a correct answer in the real
  test), its likeliest landmark (confidence ≥ 0.3) is tried by matching before anyone is asked; a
  match there is its own proof. If it does not match, or nothing landmark-level was named, the
  question is "pick a place or drop a pin", with the other suggestions. A wrong automatic guess
  must never become an answer; it may only cost a minute of matching.
- **Model hints.** Claude also estimates the viewing direction, the camera's height and its
  distance to the subject. The first ~45 candidate viewpoints are placed from them: facing that
  direction, that far short of the subject, shifted sideways until the other landmarks it named sit
  evenly left and right. This matters for large subjects. Charles Bridge geocodes to its far end,
  outside a typical photo of it, and cameras aimed only at that point never matched. With the hints
  the photo matched among the first dozen viewpoints. The usual rings around the landmark follow,
  so a wrong heading costs time, not the answer.
- **Zoomed-in shots from far away.** A sunset shot of the City of London's towers, recognised
  correctly (0.93), matched no viewpoint, and the point pairs marked by hand were inconsistent.
  - The camera was 2.0 km north-east of the Gherkin, about 200 m up, with a 24° lens.
  - The search assumed a drone's ~75° lens and never tried one under 40°. It loaded the 3D city
    1.25 km around the anchor and rejected cameras farther out.
  - The photo itself was not the problem: rendered from the right spot with the right lens, it
    gave 402 verified matches, sunset, haze and compression included.

  Now the model also estimates the field of view. The viewpoints it suggests are rendered at that
  lens, with finer heading steps when the view is narrow, and distance steps of 30% of its
  distance. Its rough estimate said 1.3 km where the camera was 2.0 km away. The 3D city loads to
  twice that distance, up to 6 km, and the lens search goes down to 15°. A far shot the model gives
  no lens for is assumed zoomed in (30°). The photo then matched in 21 s: 225 verified matches,
  3.0 px, 23.5° lens. Without a lens hint the same search still fails, so the result depends on
  the model judging the lens.
- **The model's compass direction is often 15–25° off.** A sunset view of the London Eye and Big
  Ben was named correctly (0.97), but no viewpoint matched: the model said the camera faced 250°,
  it faced 227°. At its distance (1.8 km; the camera was 1.7 km away) that error placed every
  suggested camera about 760 m to the side, and turning them in place only swung the narrow view
  off the subject. Far or narrow shots now get cameras on an arc around the point the model's view
  is aimed at (every 8° up to 32° either way, at its distance, 25% nearer and 35% farther), each
  aimed at it. The photo then matched on the 35th viewpoint in 18 s (282 verified matches, 2.6 px).
  A good viewpoint is confirmed by re-rendering. Through a long lens at sunset that fit is 3–4 px,
  not the 2 px a close shot reaches, so a looser fit now confirms too, when re-rendering doubles the
  early-stop count (a wrong pose loses its matches, it does not double them). The City photo went
  from 64 s to 16 s this way.
- **A second, wider search before asking.** When the first search finds nothing convincing, the
  app searches again before asking for point pairs: up to 240 viewpoints all around the landmark,
  at half to twice the model's distance (300 m to 2.4 km without one), with the photo's own lens,
  the model's, and zoomed-in 45° and 28°, each aimed at the landmark, likeliest first. With the
  London Eye's hints made much worse (direction 73° off, half the distance, a 60° lens), the first
  214 viewpoints missed and the wider search found the camera 52 viewpoints in (55 s, 274
  matches). It costs up to about a minute of CPU, only when the first search fails, and no AI
  calls. It is skipped on a flat 3D map, where a skyline view cannot match anyway.
- **Geocoding decides the anchor.** A drone photo of the Church of Sts. Olha and Elizabeth in Lviv
  was named correctly (0.93) but searched 4.9 km away:
  - OpenStreetMap finds a place only when every word matches. It has "Church of *St.* Olha and
    Elizabeth"; the model wrote "Sts." and a romanised Ukrainian name, so nothing was found.
  - The model had also named Horodotska Street. OpenStreetMap returns one short piece of a street,
    and that piece was treated as a precise point.

  Google's geocoder, reached through Cesium ion when the Google key is browser-only, accepts such
  spellings: the same photo anchored on the church and matched automatically (157 verified
  matches, 3.3 px). Streets now count as areas a few kilometres across, never as anchors. With
  OpenStreetMap as the only geocoder (no Google key or ion token), loosely spelled landmarks are
  still missed, and the app asks instead.
- **Which landmark anchors.** A drone photo over Central, Hong Kong, looking west, anchored on
  Victoria Peak, the mountain behind the towers. That is 1.3 km from the camera, and no viewpoint
  around it matched. The model also lists what it sees in the distance, and only its first three
  landmarks were geocoded. Now it is asked to put the building the camera is aimed at first and to
  leave out mountains, water, districts and streets. Five landmarks are geocoded. A landmark that
  no other one (and not the model's own coordinates) lies within 600 m of yields to ones that agree.
  The photo then anchored on the Entertainment Building and matched with 212 verified matches. A
  model that names only one landmark, and the wrong one, still misleads the search; the matching
  then fails and the app asks.
- **A right anchor is not always enough: some cities have no 3D buildings.** A wide drone view
  over Lviv's Old Town, with the Dominican Church in the middle, anchored correctly but matched
  no viewpoint. The cause is the reference data:
  - Google models buildings in 3D only in some cities. In Lviv, even its finest tiles are an
    aerial photo draped over the terrain: within 150 m of the church the mesh varies by 22 m of
    terrain and has no towers or domes. Kyiv's Maidan is the same.
  - A photo looking steeply down still matches such a map, because roofs, streets and trees are
    in the aerial photo. The Lviv church photo matched this way.
  - A view across a skyline does not. 600 extra viewpoints around the right spot gave at most
    60 verified matches, and none survived re-rendering: the poses they implied ranged from a
    76° to a 112° field of view.

  The app now measures this before searching: one straight-down render of the 300 m around the
  anchor, and how far its surface rises above the lowest point within ~40 m (90th percentile).
  The draped cities measured 1.2–2.7 m. Modelled places measured 8 m (a village) to 108 m
  (Hong Kong). Below 4.5 m, the timeline says the 3D map is flat. If matching then fails, the
  point-pairing question asks for street-level spots, because a tower top on that map is only a
  picture lying on the street. It pre-fills no pairs, since the failed match's features are
  mostly roofs. Re-run: the Old Town photo now explains itself and asks; the Lviv church photo
  (also flat, 1.1 m) still matched automatically (199 verified matches); Hong Kong is unchanged.

## Video

- **No telemetry.** Tracking matches each sampled frame (about 2 per second, at most 120 per video)
  against renders around its neighbour's pose. Lost frames are skipped, not invented; playback
  interpolates between localized frames, never across a cut. After 3 lost frames in a row the next
  one is searched for once around the last good position (no wide sweep); after 8 in a row the
  track ends in that direction, so the rest of that take is not located. Before, a lost track ran
  the full ~400-view search on every remaining frame, which could hold the only worker for hours.
- **One flight, chosen by the user.** A video is trimmed to one flight before it is located: before
  the upload for a file, after the download for a link (the whole video is selected to begin with;
  the takes found are one click away).
  The trimmer's filmstrip and preview need the browser to decode the video; where it cannot (for
  example HEVC in some browsers), the handles still work on times alone, and an upload the browser
  could not read is sent whole so the server asks with its own list of takes. Takes are found by
  the cut detection below, so a cross-dissolve between two flights is not offered as a boundary.
  A take shorter than 2 s (the shortest part that can be located) joins the next one, so a fast-cut
  montage offers fewer, slightly mixed takes rather than ones that would be refused.
- **Edited videos (montages).** Most YouTube drone videos are montages of 5–15 s takes filmed in
  different places. Within the chosen part, they are handled as follows. Cuts are found on tiny frames sampled 4 times a second (a spike of change far
  above its neighbourhood). The longest take is anchored and tracked; then up to **4 more takes**
  (longest first, 8-minute budget) are each recognised again by the vision model, matched and
  tracked. Each costs a Claude call and a 3D-tiles load, so on a 33-take, 5-minute Vienna montage the
  result covers 4 takes (26 of 120 sampled frames, 8.5 min including the download), not the whole
  video. Takes the model cannot place (title cards, generic views) are skipped. Cross-dissolves are
  not detected as cuts; tracking just loses the camera there.
- **HUD overlays** (titles, watermarks) are not masked; an overlay costs some matches.
- **Links are YouTube only.** The server fetches a link itself, so it accepts only a YouTube video's
  link (and hands yt-dlp only the canonical watch URL) rather than letting anyone make it request
  internal addresses. Videos on other sites, or direct `.mp4` links, have to be uploaded as files.
- **YouTube refuses data-centre servers.** From the live server (Hetzner) YouTube answers "Sign in to
  confirm you're not a bot". That is YouTube's bot protection, and this project does not try to get
  around it, so the live site hides the link box (`LOCATOR_YOUTUBE_ENABLED=false`, set by
  `ops/deploy/deploy.sh`) and offers uploads only. Links work when the app runs on a home connection.
- **Long YouTube videos.** A video up to 20 minutes is downloaded whole (at most 1080p) and the user
  picks a flight anywhere in it. A longer one is cut to its first 20 minutes, so a flight later in it
  cannot be chosen (upload the file instead); that download is also slower and shows no progress,
  because yt-dlp then streams it through ffmpeg. The limit is `LOCATOR_YOUTUBE_MAX_MINUTES`.
- **Telemetry without gimbal angles.** The view direction follows the flight direction at an assumed
  −30° pitch, and the result says "position only".

## Performance

- **Matching runs on the CPU.** Torch's MPS backend aborts the process on macOS 14 for some
  LightGlue/ALIKED ops, so CPU is the default; `LOCATOR_DEVICE=cuda` uses an NVIDIA GPU.
- **Timings** (M1 Pro CPU, Google tiles through Cesium ion):
  - a photo that matches: 10–25 s from a rough area, including ~5 s of tile streaming; checking a
    GPS pose against the 3D city: 10–15 s;
  - a photo that does not match: about 2 min, because every candidate viewpoint is tried before giving up;
  - a 5-minute edited YouTube video: ~8.5 min (2.7 min download, ~1 min per located take).
  - on the live server (2 shared CPUs, 4 GB, no GPU, so OpenGL runs in software): a DJI photo's GPS
    pose checked against the 3D city in about 70 s, using 1.1 GB of memory.
- **Cesium ion's shared quota.** Google tiles through Cesium ion count against one per-minute quota
  shared by every ion user. At busy moments Google answers part of the requests with HTTP 429: the
  server retries them, but the browser map does not, so the city can show gaps until the page is
  reloaded. A Google key of your own (`LOCATOR_TILESET__KIND=google`) has its own quota.
- **Google's root-request quota.** Google limits "3D Tiles root requests per minute". One provider
  session is therefore shared by every scene a server opens for 30 minutes, instead of one per
  scene. Transient tile errors (HTTP 400/429/5xx, a few percent of requests at times) are retried.
- **One job at a time** per process by default (`LOCATOR_WORKERS`).

## Next steps

1. Grow the real-photo benchmark from 29 to hundreds of photos (and real flight logs with
   gimbal angles), then tune the confidence thresholds and the "try the likeliest place" rule on it.
2. Structure-from-Motion (pycolmap) for video. It gives a smooth relative path, Sim(3)-aligned to a
   few absolutely localized keyframes.
3. Locate every take of a montage: batch the place recognition (one vision-model call for many
   keyframes) and cache tiles per city within a job, so the cost per extra take drops from ~1 min.
4. Lens distortion estimation, and per-pose uncertainty from the PnP covariance (shown as ±m).
5. A GPU worker queue and a tile cache per city region within a session.
6. Production data: OpenStreetMap buildings, national orthophotos and 3D city models (e.g. Vienna
   Open Government Data), or licensed meshes.
