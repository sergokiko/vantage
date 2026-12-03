# Handoff: Drone Position Locator — discussion summary

This summarizes a discussion about the idea, its feasibility, and the decisions made so far. **Technical architecture, stack, and code structure are intentionally NOT decided here.** They are for the next conversation.

---

## 1. Context

- This is a **test task for a job application** (new role). Besides working functionality, judgment and clear documentation of limitations will likely be evaluated.
- **Idea:** a web app where anyone can provide an aerial **photo or video** (from a drone or a tall building), and the app shows **where the camera was in 3D space** on a 3D map. That means position (lat/lon/altitude), viewing direction, and for video the flight path.
- **Map:** Google **Map Tiles API (Photorealistic 3D Tiles)**. CesiumJS was mentioned as the usual renderer for it.
- Footage can come from **any city in the world**.
- **Priority:** maximum detection power and as much automation as possible (see the decision in section 5).

---

## 2. Agreed scope and order

1. **First:** the user **uploads** a photo or video file.
2. **Then:** add **YouTube link** support.
3. Detection follows a **semi-automatic cascade** (section 4): the app tries everything automatically and asks the user for a hint only when it fails or is unsure.

---

## 3. Key findings from the discussion

### 3.1 Case A: the file has metadata (easy)
- Original drone files often contain position data. Photos have EXIF/XMP: GPS lat/lon, absolute and relative altitude, gimbal yaw/pitch/roll, and focal length (DJI uses the `drone-dji` XMP namespace).
- DJI videos often come with a **`.SRT` telemetry file** that gives lat/lon/altitude per frame. Some models embed telemetry in the MP4.
- Files shared through messengers, social media or YouTube usually **lose this metadata**.
- Always check for metadata first. If it exists, the position can be shown directly.

### 3.2 Case B: no metadata (the core problem)
Recovering the camera position from image content is called **camera pose estimation / visual localization**. It works in two stages.

**Stage 1: rough location (which city or area?)**
- Hints from the user (city name, pin on the map), or video title/description/tags/`recordingDetails.location` (YouTube Data API).
- Vision AI models (general multimodal LLMs or specialized geolocation models such as GeoCLIP/StreetCLIP) are typically accurate only to the city or neighborhood level, roughly ±1–10 km.
- Text in the image (signs, shop names) via OCR.
- **This stage stays the hardest part no matter what data is used.** Without a reasonable starting area, matching against 3D data is hopeless, because the whole planet can't be searched.

**Stage 2: exact pose**
- **Automatic render-and-match against Google Photorealistic 3D Tiles** (chosen, see section 5): render candidate views around the rough location, match features between those renders and the photo (neural matchers such as **LightGlue, LoFTR**), lift the matched points to 3D using the rendered depth, then **PnP + RANSAC** → camera pose. Refine iteratively by re-rendering from the estimated pose.
- **Manual/semi-automatic fallback:** the user marks **4–6+ matching points** (building corners, tower tops, intersections) on the image and on the 3D map. A **PnP** solver computes the pose. Accuracy can be a few meters. Points should be spread across the image and at **different heights**. The camera's focal length is needed, either from metadata, from the drone model, or estimated.
- **Verification:** put the virtual 3D camera at the solved pose and overlay the photo semi-transparently. If the buildings line up, the result is right.
- **Matching limits:** photos and Google's meshes look quite different (lighting, season, cars and trees "melted" into the mesh, low detail at street level). Matching works best for higher-altitude shots of distinctive buildings.
- **Engineering effort:** render-and-match needs a pipeline that renders many candidate views, matches them on a GPU, and refines the pose. This is the largest piece of work in the project.

### 3.3 Video
- **YouTube videos are downloaded at full quality** (e.g., with yt-dlp, see section 5). This allows:
  - **Structure-from-Motion** (COLMAP, OpenDroneMap, Meshroom) on the frames → the full relative flight path and a point cloud.
  - Pinning that path to real coordinates by locating a few keyframes with stage 2 (automatic or user-assisted).
- Alternatively, locate frames one by one, starting each from the previous frame's pose (tracking).
- YouTube compression, motion blur and missing telemetry still limit accuracy.

### 3.4 Altitude pitfall
- Google 3D Tiles use **WGS84 ellipsoid heights**. Drone altitude is usually above sea level (geoid) or relative to the takeoff point.
- The difference is about **45–50 m in Austria** (it varies worldwide). If it isn't corrected, the drone appears inside buildings or floating too high.
- Fixes: apply a geoid model (EGM96/EGM2008), or use relative altitude plus the ground height at the takeoff point.
- Not an issue for poses solved against the 3D tiles, because those are computed directly in the map's own frame.

### 3.5 Accuracy expectations
- Good: cities with distinctive, well-mapped buildings; higher-altitude shots.
- Poor or impossible: water, forests, fog, generic suburbs, very low-quality frames.

---

## 4. Detection cascade (semi-automatic, human-in-the-loop)

The app tries the cheapest automatic method first and only asks the user when its confidence is too low. At each step it asks for the **smallest useful hint**, not for everything.

**Step 1: Metadata** (automatic, near-certain)
- Read EXIF/XMP, `.SRT`, embedded telemetry → if GPS is present, done.
- No data → step 2.

**Step 2: Rough location** (automatic, with a confidence score)
- Combine clues: YouTube metadata, OCR of signs, AI geolocation on a few frames.
- Clues agree (e.g., title says "Prague" and the AI says Prague) → high confidence → fly the map there.
- Clues disagree or confidence is low → **ask the user**: "Looks like Prague or Budapest. Which one, or drop a pin?" One click or a city name is enough.

**Step 3: Exact pose** (automatic where possible)
- Automatic render-and-match against Google 3D Tiles around the rough location + PnP.
- Check the result: enough matched points, low reprojection error, plausible pose (above ground, not inside a building, sensible distance).
- Passes → show the result labeled "found automatically".
- Fails → **ask the user to pair 4–6 points**. Pre-fill suggestions from the partial matches, so the user only confirms or fixes them.

**Step 4: Verification** (always)
- "View from drone" overlay. The user can accept it, or adjust it if it's slightly off.
- **Video:** after a few frames are located, the app tries the frames in between automatically, starting from the neighbors' poses (or uses SfM). It only asks again where tracking is lost.

**Confidence labels on every result:** e.g., "from GPS metadata", "auto-matched, reprojection error X px / ~Y m", "user-assisted". This makes accuracy transparent.

---

## 5. Decision on legal / ToS constraints

**The user decided to prioritize detection power over Google's and YouTube's terms.** Concretely:
- **Google Photorealistic 3D Tiles** are used **both for display and as reference data for automatic matching** (rendering views and depth, extracting points).
- **YouTube videos are downloaded** (e.g., yt-dlp) for full-frame analysis and SfM. The YouTube Data API is used for metadata.

Known risks, recorded so the next agent and the reviewer aren't surprised:
- Google policy says the Map Tiles API must be used for map visualizations only. It prohibits geodata extraction, unauthorized caching/storage, and creating content based on Google Maps content. Possible consequence: API key or account suspension. Keep caching and storage of tiles to the minimum needed during a single run.
- Downloading violates YouTube's Terms of Service, and YouTube actively blocks downloaders. yt-dlp may break or need updates and cookies. Plan for failures.
- Attribution must still be visible whenever Google tiles are displayed.
- Suggestion: say openly in the README that this is a prototype that uses these sources beyond their terms. Describe a production path using open or licensed reference data (OpenStreetMap buildings, national orthophotos / 3D city models such as Vienna Open Government Data and basemap.at, commercial 3D data, or permission from Google) and official video access.

### Privacy (still recommended, independent of ToS)
- "Upload any photo from a tall building" can also mean "find the window someone shot from".
- Ideas: don't store uploads longer than needed, limit requests, consider restrictions for low-altitude or indoor shots, be transparent in the UI.
- If AI geolocation sends images to a third-party service, disclose it.

---

## 6. Intended end-to-end flows (product level)

**Uploaded photo/video**
1. Upload → step 1 (metadata / `.SRT`).
2. If no metadata → step 2 (rough location, ask the user only if unsure) → step 3 (auto-match, fall back to point pairing) → step 4 (verification).
3. Result: drone marker, altitude, viewing direction / view cone, "view from drone" photo overlay, confidence label. For video: flight path synced with playback.

**YouTube link**
1. Paste link → metadata via YouTube Data API + download of the video.
2. Same cascade as uploads, using the full frames. SfM for the full flight path.

---

## 7. Suggested README themes (for the test task)
- What it does and how: metadata path, cascade, render-and-match, PnP, SfM.
- Confidence labels and accuracy and limitations (sections 3.4, 3.5).
- Honest note on data sources and terms (section 5) + production path with open or licensed data.
- Privacy considerations.
- Future work: geoid correction, lens distortion calibration, better global coarse geolocation, scaling the matching pipeline.

---

## 8. Open questions for the next conversation
- Time budget and any stack requirements from the employer.
- Frontend/backend split and project structure. Render-and-match, feature matching and SfM likely need server-side compute or a GPU.
- Whether a Google Maps API key with Map Tiles API enabled is available. The YouTube Data API needs a key too.
- How far to take automatic matching in the first version (e.g., proof of concept on one city first) vs. describing it.
- Which AI geolocation provider/model to use for step 2.
