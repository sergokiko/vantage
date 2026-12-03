import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';

import type { Span } from '@/domain/clip';

import { VideoTrimmer } from './VideoTrimmer';

function Harness({
  initial = { start: 0, end: 60 },
  duration = 60,
  takes,
  onChange = () => undefined,
}: {
  initial?: Span | null;
  duration?: number | null;
  takes?: [number, number][];
  onChange?: (span: Span) => void;
}) {
  const [span, setSpan] = useState<Span | null>(initial);
  const [length, setLength] = useState(duration);
  return (
    <VideoTrimmer
      src="/api/media/med_1"
      duration={length}
      span={span}
      takes={takes}
      onDuration={(d) => {
        setLength(d);
        setSpan({ start: 0, end: d });
      }}
      onSpanChange={(s) => {
        setSpan(s);
        onChange(s);
      }}
    />
  );
}

/** jsdom has no layout: the strip is 600 px wide, starting at x = 0. */
function layOut() {
  const track = screen.getByTestId('trim-track');
  vi.spyOn(track, 'getBoundingClientRect').mockReturnValue({
    left: 0,
    top: 0,
    width: 600,
    height: 56,
    right: 600,
    bottom: 56,
    x: 0,
    y: 0,
    toJSON: () => ({}),
  });
}

const start = () => screen.getByRole('slider', { name: 'Start of the flight' });
const end = () => screen.getByRole('slider', { name: 'End of the flight' });

describe('VideoTrimmer', () => {
  it('drags a handle and shows the frame under it while dragging', () => {
    const changes: Span[] = [];
    render(<Harness onChange={(s) => changes.push(s)} />);
    layOut();

    fireEvent.pointerDown(start(), { clientX: -6, pointerId: 1 }); // the grip sits just left of the start
    expect(screen.getByTestId('trim-bubble')).toHaveTextContent('0:00.0');
    fireEvent.pointerMove(start(), { clientX: 144, pointerId: 1 });
    expect(changes.at(-1)).toEqual({ start: 15, end: 60 }); // no jump by the grab offset
    expect(screen.getByTestId('trim-bubble')).toHaveTextContent('0:15.0');
    expect(screen.getByText(/Starts at 0:15\.0/)).toBeInTheDocument();
    expect(screen.getByTestId('trim-preview')).toHaveProperty('currentTime', 15); // the preview follows

    fireEvent.pointerUp(start(), { pointerId: 1 });
    expect(screen.queryByTestId('trim-bubble')).not.toBeInTheDocument();
    const times = within(screen.getByTestId('trim-times'));
    expect(times.getByText('0:15.0')).toBeInTheDocument();
    expect(times.getByText('45.0 s of 1:00')).toBeInTheDocument();
    expect(times.getByText('1:00.0')).toBeInTheDocument();
  });

  it('puts the grips outside the chosen part, so they never cover it or each other', () => {
    render(<Harness initial={{ start: 10, end: 12 }} />);
    expect(start()).toHaveClass('right-full'); // left of the start edge
    expect(end()).toHaveClass('left-full'); // right of the end edge
  });

  it('keeps the two handles at least 2 s apart', () => {
    render(<Harness />);
    layOut();
    fireEvent.pointerDown(end(), { clientX: 606, pointerId: 1 }); // just right of the end
    fireEvent.pointerMove(end(), { clientX: -50, pointerId: 1 });
    expect(end()).toHaveAttribute('aria-valuenow', '2');
    expect(start()).toHaveAttribute('aria-valuenow', '0');
  });

  it('moves the handles from the keyboard', async () => {
    render(<Harness initial={{ start: 10, end: 40 }} />);
    const user = userEvent.setup();
    end().focus();
    await user.keyboard('{ArrowLeft}');
    expect(end()).toHaveAttribute('aria-valuenow', '39.9');
    await user.keyboard('{Shift>}{ArrowLeft}{/Shift}');
    expect(end()).toHaveAttribute('aria-valuenow', '38.9');
    expect(end()).toHaveAttribute('aria-valuetext', '0:38.9');
    start().focus();
    await user.keyboard('{End}');
    expect(start()).toHaveAttribute('aria-valuenow', '36.9'); // stops 2 s before the end
    await user.keyboard('{Home}');
    expect(start()).toHaveAttribute('aria-valuenow', '0');
  });

  it('marks the takes and selects one with a click', async () => {
    render(
      <Harness
        initial={{ start: 6, end: 20 }}
        duration={30}
        takes={[
          [0, 6],
          [6, 20],
          [20, 30],
        ]}
      />,
    );
    const user = userEvent.setup();
    const takes = screen.getByRole('group', { name: 'Takes' });
    expect(takes).toHaveTextContent('Take 1 · 0:00–0:06');
    expect(screen.getByRole('button', { name: 'Take 2 · 0:06–0:20' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await user.click(screen.getByRole('button', { name: 'Take 3 · 0:20–0:30' }));
    expect(start()).toHaveAttribute('aria-valuenow', '20');
    expect(end()).toHaveAttribute('aria-valuenow', '30');
  });

  it('learns the length from the video itself', () => {
    render(<Harness initial={null} duration={null} />);
    expect(screen.getByTestId('trim-times')).toHaveTextContent('Loading the video…');
    expect(screen.queryByRole('slider')).not.toBeInTheDocument();
    const video = screen.getByTestId('trim-preview');
    Object.defineProperty(video, 'duration', { configurable: true, value: 95 });
    fireEvent.loadedMetadata(video);
    expect(end()).toHaveAttribute('aria-valuenow', '95');
    expect(screen.getByTestId('trim-times')).toHaveTextContent('95.0 s of 1:35');
  });

  it('plays only the chosen part', async () => {
    render(<Harness initial={{ start: 10, end: 20 }} />);
    const user = userEvent.setup();
    const video = screen.getByTestId<HTMLVideoElement>('trim-preview');
    await user.click(screen.getByRole('button', { name: 'Play the chosen part' }));
    expect(video.currentTime).toBe(10);
    expect(screen.getByRole('button', { name: 'Pause' })).toBeInTheDocument();
    video.currentTime = 20.2;
    fireEvent.timeUpdate(video);
    expect(screen.getByRole('button', { name: 'Play the chosen part' })).toBeInTheDocument();
  });
});
