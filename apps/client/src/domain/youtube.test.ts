import { youtubeVideoId } from './youtube';

describe('which links the server fetches', () => {
  it.each([
    'https://www.youtube.com/watch?v=k7Fd2pQx9Lm',
    'http://youtube.com/watch?v=k7Fd2pQx9Lm&t=42s',
    'https://m.youtube.com/watch?v=k7Fd2pQx9Lm',
    'https://music.youtube.com/watch?v=k7Fd2pQx9Lm',
    'https://www.youtube.com/watch?v=k7Fd2pQx9Lm&list=PLx7Hq2',
    'https://youtu.be/k7Fd2pQx9Lm',
    'https://youtu.be/k7Fd2pQx9Lm?si=Qw8pZr3',
    'https://www.youtube.com/shorts/k7Fd2pQx9Lm',
    'https://www.youtube.com/live/k7Fd2pQx9Lm?feature=share',
    'https://www.youtube-nocookie.com/embed/k7Fd2pQx9Lm',
  ])('one YouTube video: %s', (link) => {
    expect(youtubeVideoId(link)).toBe('k7Fd2pQx9Lm');
  });

  it.each([
    'http://169.254.169.254/latest/meta-data/',
    'http://10.0.0.5/internal/report.mp4',
    'http://localhost:8000/api/media/med_1',
    'https://youtube.com@10.0.0.5/watch?v=k7Fd2pQx9Lm',
    'https://www.youtube.com:8080/watch?v=k7Fd2pQx9Lm',
    'https://youtube.com.evil.example/watch?v=k7Fd2pQx9Lm',
    'https://vimeo.com/123456789',
    'https://www.youtube.com/playlist?list=PLx7Hq2',
    'https://www.youtube.com/watch?v=short',
    'https://youtu.be/k7Fd2pQx9Lm/extra',
    'hong kong drone',
  ])('anything else: %s', (link) => {
    expect(youtubeVideoId(link)).toBeNull();
  });
});
