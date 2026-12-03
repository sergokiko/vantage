import type { ButtonHTMLAttributes, ReactNode } from 'react';

import { cn } from '@/core/format';

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger';
type Size = 'sm' | 'md' | 'lg';

const VARIANT: Record<Variant, string> = {
  primary: 'bg-accent-400 text-ink-950 hover:bg-accent-300 shadow-[0_8px_24px_-8px_rgb(94_234_212/0.6)]',
  secondary: 'bg-white/8 text-ink-50 hover:bg-white/14 ring-1 ring-white/10',
  ghost: 'text-ink-200 hover:bg-white/8 hover:text-ink-50',
  danger: 'bg-bad-400/15 text-bad-400 hover:bg-bad-400/25 ring-1 ring-bad-400/30',
};
const SIZE: Record<Size, string> = {
  sm: 'h-8 px-3 text-[13px] gap-1.5 rounded-lg',
  md: 'h-10 px-4 text-sm gap-2 rounded-xl',
  lg: 'h-12 px-5 text-[15px] gap-2 rounded-xl',
};

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  icon?: ReactNode;
}

export function Button({
  variant = 'secondary',
  size = 'md',
  icon,
  className,
  children,
  type = 'button',
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(
        'inline-flex items-center justify-center font-medium transition-all duration-150 select-none',
        'disabled:pointer-events-none disabled:opacity-40 active:scale-[0.98]',
        VARIANT[variant],
        SIZE[size],
        className,
      )}
      {...rest}
    >
      {icon}
      {children}
    </button>
  );
}
