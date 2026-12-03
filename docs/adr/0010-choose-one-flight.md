# 10. The user chooses one flight out of a video

- **Status:** accepted
- **Context:**
  - The task is one drone flight. Videos on YouTube, and many uploads, are montages of several
    flights filmed in different places.
  - The cascade located the longest take and up to four more on their own (ADR 6 and the video
    service). That costs a vision-model call and a 3D-tiles load per take. It may also spend
    them on flights nobody asked about.
- **Decision:**
  - A video is located only within a `Clip` (start, end; no end means to the end of the video),
    chosen by the user. Frame sampling, cut detection, place recognition and a flight log are all
    limited to it.
  - **Upload:** picking a video opens a trimmer in the browser before anything is sent. It shows
    a filmstrip drawn from the local file, a start and an end handle, and the frame under a
    dragged handle in the preview and in a bubble above the handle. "Locate the camera" sends the
    part as `clipStart` and `clipEnd`.
  - **Link:** the video is not in the browser yet. After the download, the job asks a
    `choose_clip` question: the server finds the takes in one pass over tiny frames. The same
    trimmer opens with the whole video selected, marks every take and selects one in a click.
    (It first suggested the longest take; users expected the whole video and to narrow it themselves.)
  - **Any video job without a clip asks**, so API clients and browsers that cannot decode the
    video get the question too. The demo samples send the whole video.
  - A part shorter than 2 s, or outside the video, is refused with a clear error. A flight log
    that does not cover the part falls back to locating it visually, with a warning.
- **Consequences:**
  - One question more for links, no extra round trip for uploads.
  - Sampling stays capped at 120 frames, now spread over the chosen part, so a short flight is
    sampled more densely.
  - The server decodes a link's video twice: once to find the takes, once for the frames of the
    chosen part.
