/**
 * Seeks a video to the latest time asked for. Dragging a trim handle asks for new times far
 * faster than a video can seek, so requests made while a seek runs collapse into one, and
 * `onShown` runs each time a frame is on screen (to copy it into the handle's bubble).
 */
export class LatestSeek {
  private onShown: (video: HTMLVideoElement) => void = () => undefined;
  private video: HTMLVideoElement | null = null;
  private busy = false;
  private next: number | null = null;

  /** What to do each time a sought frame is on screen. */
  whenShown(callback: (video: HTMLVideoElement) => void): void {
    this.onShown = callback;
  }

  /** Follows the given element (or none); use as a ref callback. */
  attach(video: HTMLVideoElement | null): void {
    if (video === this.video) return;
    this.video?.removeEventListener('seeked', this.done);
    this.video?.removeEventListener('emptied', this.reset);
    this.video?.removeEventListener('error', this.reset);
    this.video = video;
    this.busy = false;
    this.next = null;
    video?.addEventListener('seeked', this.done);
    video?.addEventListener('emptied', this.reset);
    video?.addEventListener('error', this.reset);
  }

  seek(t: number): void {
    const v = this.video;
    if (!v) return;
    if (this.busy) {
      this.next = t;
      return;
    }
    // Before the metadata is in, the time is only remembered: no "seeked" will follow.
    this.busy = v.readyState >= HTMLMediaElement.HAVE_METADATA;
    v.currentTime = t;
  }

  private readonly done = () => {
    const v = this.video;
    if (!v) return;
    this.onShown(v);
    const t = this.next;
    this.next = null;
    if (t === null) this.busy = false;
    else v.currentTime = t;
  };

  private readonly reset = () => {
    this.busy = false;
  };
}
