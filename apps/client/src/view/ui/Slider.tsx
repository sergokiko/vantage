import * as RadixSlider from '@radix-ui/react-slider';

export function Slider({
  value,
  onValueChange,
  min = 0,
  max = 1,
  step = 0.01,
  label,
}: {
  value: number;
  onValueChange: (v: number) => void;
  min?: number;
  max?: number;
  step?: number;
  label: string;
}) {
  return (
    <RadixSlider.Root
      className="relative flex h-5 w-full touch-none items-center select-none"
      value={[value]}
      min={min}
      max={max}
      step={step}
      onValueChange={(v) => onValueChange(v[0] ?? value)}
      aria-label={label}
    >
      <RadixSlider.Track className="relative h-1.5 grow overflow-hidden rounded-full bg-white/15">
        <RadixSlider.Range className="absolute h-full bg-accent-400" />
      </RadixSlider.Track>
      <RadixSlider.Thumb
        aria-label={label}
        className="block size-4 rounded-full bg-white shadow-md ring-2 ring-accent-400 transition-transform hover:scale-110"
      />
    </RadixSlider.Root>
  );
}
