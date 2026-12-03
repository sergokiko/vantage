# Data sources, terms of service, and privacy

## The decision, stated plainly

This is a prototype built to show how far automatic detection can go. To maximise detection power,
it **knowingly uses two sources beyond their terms of service**:

| source | how it is used | what the terms say | risk |
|---|---|---|---|
| Google Photorealistic 3D Tiles (Map Tiles API) | displayed in the browser **and** rendered on the server as reference views for feature matching (colour + depth → 3D points) | the Map Tiles API is for map visualisation; extracting geodata, caching or storing tiles, and creating content from Maps content are prohibited | API key or account suspension |
| YouTube | videos are downloaded with yt-dlp for frame analysis; title, description and tags are read as location clues | downloading is not allowed by YouTube's Terms of Service; YouTube actively blocks downloaders | downloads break; yt-dlp needs updates or a JS runtime |

Google's tiles can also be reached **through Cesium ion** (asset 2275207, `LOCATOR_TILESET__KIND=ion`).
That is the same Google content under the same terms, plus Cesium ion's own terms (the free tier
shows "Upgrade for commercial use"); it was the route used for the real-world tests, because the
Google key available during development was restricted to browser referrers.

### Evaluation photos

The real-photo accuracy test uses 29 openly licensed DJI photos from **Wikimedia Commons** (CC BY,
CC BY-SA, CC0), listed in `apps/server/eval/commons_photos.txt`. `make eval-photos` downloads 1920 px
renditions (a standard size Wikimedia asks automated clients to use), takes the camera's GPS from
Commons' metadata API and, where Wikimedia allows it, the gimbal angles from the first 128 KB of the
original. Requests are spaced out and back off on HTTP 429. The photos are **not committed**
(`ops/eval/data/` is git-ignored); authors and licences are written to `ATTRIBUTION.md` next to them.

## Mitigations in the code

- **Minimal tile retention.** Tiles are fetched for one job's area, held **in memory only**, and
  dropped when the job ends. Nothing is written to disk.
- **Attribution.** Google's copyright strings (`asset.copyright` of every tile used) are collected
  and shown with every result. The Google and Cesium logos and credits stay on the map.
- **Geocoder pairing.** Google's terms allow its tiles next to Google's geocoder only. The browser
  creates the Google tileset with `onlyUsingWithGoogleGeocoder: true`. Landmark names and the place
  search in the "where was this taken?" prompt are geocoded on the server, in this order:
  1. Google Geocoding with `LOCATOR_GOOGLE_MAPS_API_KEY`. Google refuses a key restricted to
     browser referrers, so a deployment sets an unrestricted server key there and the restricted
     one in `LOCATOR_PUBLIC_MAPS_API_KEY`.
  2. Google's geocoder through Cesium ion (`/v1/geocode/search?geocoder=google`) with
     `LOCATOR_CESIUM_ION_TOKEN`. This is what answers during development, where the only Google key
     is referrer-restricted.
  3. OpenStreetMap Nominatim, only when neither Google route is configured, both refuse, or both
     find nothing. Its answers sit next to Google tiles, which is outside Google's terms.

  `LOCATOR_GEOCODER` pins one of them (`google`, `ion`, `nominatim`) or turns geocoding off (`none`).
- **Place names on the map.** Photorealistic tiles carry no names or borders. While the app asks
  where a photo was taken, Google's 2D roadmap overlay (Map Tiles API 2D tiles, transparent except
  for names, roads and borders) is draped over the 3D tiles, then removed. Through ion it is asset
  3830184. The synthetic demo city has no overlay.
- **EEA.** Google returns 403 for Photorealistic 3D Tiles on projects with an EEA billing address.
  The tileset source is pluggable: Google directly, Cesium ion, any 3D Tiles URL, or a local folder.
- **YouTube:**
  - videos are downloaded at most at 1080p, and ones longer than 20 minutes are cut to their first 20;
  - live streams and playlists are refused;
  - failures end with "upload the file instead".

## A production path

1. **Reference data with matching rights.** Options:
   - commercial photogrammetry licences;
   - national and city 3D models, e.g. Vienna's Open Government Data 3D city model, basemap.at
     orthophotos, Swiss swisstopo 3D, Japan's PLATEAU;
   - OpenStreetMap buildings extruded to LOD1 for coarse matching;
   - or Google's written permission.

   The `TilesetSource`/`ReferenceScene` adapters make this a configuration change. Any OGC 3D Tiles
   source works.
2. **Video.** Accept uploads only, or use official APIs and content partnerships. The YouTube Data
   API alone gives metadata, not frames.
3. **Display.** Keep Google tiles for display only, where the terms allow it.

## Privacy

"Upload any photo from a tall building" can also mean "find the window someone shot from". What the
prototype does about it:

- **Retention.** Uploads and per-job files are deleted after `LOCATOR_MEDIA_TTL_HOURS` (default
  24 h); a purge runs hourly.
- **AI geolocation is on whenever the server has a key.** A photo or video without usable GPS
  sends up to 4 frames to the provider (Anthropic). The interface no longer says so: the upload
  panel's note and the header's Privacy panel were removed at the product owner's request, to keep
  the screen to what the user acts on. A public deployment must disclose it elsewhere, in its
  privacy policy. It used to be a switch, but a switch left off sent a recognisable city straight
  to "drop a pin", so it is now a server decision: without `LOCATOR_ANTHROPIC_API_KEY` (or with
  `allowAi=false` on the API), nothing leaves the server except tile and geocoding requests.
- **Geocoding.** Only place names are sent: hints, landmark names the model returned, or what you
  type in the place search. They go to Google, to Cesium ion (which passes them on to Google), or to
  OpenStreetMap Nominatim, in the order above. Nominatim gets a generic User-Agent, no personal
  data, and at most one request per second.
- **Prompt injection.** Text that comes with media (titles, descriptions) is passed to the model
  explicitly as untrusted *clues*, never as instructions.
- **Links fetch YouTube videos only.** A link must point to one YouTube video (youtube.com/watch,
  youtu.be, /shorts/, /live/, /embed/). The server rebuilds it as
  `https://www.youtube.com/watch?v=<id>` before yt-dlp sees it, and yt-dlp may use only its YouTube
  extractor. A posted URL therefore cannot make the server fetch an internal address (SSRF), such
  as a cloud metadata endpoint or a machine on the LAN.
- **Not done yet:** rate limiting per client, authentication, and refusing or blurring very low
  indoor-looking shots. These belong in front of any public deployment.
