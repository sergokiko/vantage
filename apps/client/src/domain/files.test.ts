import { splitFiles } from './files';

const f = (name: string, type = '') => new File(['x'], name, { type });

describe('splitFiles', () => {
  it('finds the media and its SRT sidecar regardless of order or case', () => {
    const out = splitFiles([f('DJI_0002.srt'), f('DJI_0002.MP4'), f('readme.md')]);
    expect(out.media?.name).toBe('DJI_0002.MP4');
    expect(out.sidecar?.name).toBe('DJI_0002.srt');
    expect(out.rejected.map((x) => x.name)).toEqual(['readme.md']);
  });
  it('trusts MIME types for extension-less files', () => {
    expect(splitFiles([f('blob', 'image/jpeg')]).media?.name).toBe('blob');
  });
});
