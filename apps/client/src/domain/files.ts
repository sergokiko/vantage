/** Sorting dropped files into the media to locate and an optional flight-log sidecar. */

const MEDIA = /\.(jpe?g|png|tiff?|webp|heic|dng|mp4|mov|m4v|mkv|webm|avi)$/i;

export function splitFiles(files: File[]): { media: File | null; sidecar: File | null; rejected: File[] } {
  const media =
    files.find((f) => MEDIA.test(f.name) || f.type.startsWith('image/') || f.type.startsWith('video/')) ??
    null;
  const sidecar = files.find((f) => /\.srt$/i.test(f.name)) ?? null;
  const rejected = files.filter((f) => f !== media && f !== sidecar);
  return { media, sidecar, rejected };
}
