# 2. Render-and-match on the server, with a Python 3D Tiles renderer

- **Status:** accepted
- **Context:** To find a photo's pose without metadata, we compare it to the 3D city. This needs
  rendered views of the tiles from arbitrary cameras, plus a way to turn a matched pixel into a 3D
  point.
- **Options considered:**
  - **Render in the user's browser with Cesium.** This couples matching to the UI and can't run
    headless or in tests.
  - **A headless Chromium + Cesium on the server.** This means a heavy dependency, flaky timing, and
    depth readback point by point.
  - **A small Python 3D Tiles client plus OpenGL (moderngl).**
- **Decision:** the Python client and OpenGL renderer.
  - It traverses the tileset once per job by distance-based LOD, decodes the Draco GLBs and renders
    offscreen.
  - Each render has a second target holding per-pixel ENU XYZ, so lifting a pixel to 3D is a lookup.
  - The renderer sits behind a `ReferenceScene` port whose `RenderedView` exposes `image` and
    `lift(pixels)`. A headless-Cesium adapter remains possible.
- **Consequences:**
  - It is exactly testable: projection, XYZ and decoding are verified to sub-pixel accuracy.
  - The same code renders Google tiles and the synthetic city, so the golden test exercises the real
    path.
  - Tiles live only in memory for one job.
  - On headless Linux it renders through Mesa EGL (`LOCATOR_GL_BACKEND=egl`).
