import { useState } from 'react';
import { Coffee, Headphones, Laptop, Monitor, Smartphone, Watch } from 'lucide-react';
import type { Product } from '../../types';
import { cn } from '../../lib/utils';

interface ProductThumbnailProps {
  imageUrl?: string;
  alt: string;
  fallbackIcon: Product['fallbackIcon'];
  className?: string;
}

export function ProductThumbnail({
  imageUrl,
  alt,
  fallbackIcon,
  className,
}: ProductThumbnailProps) {
  const [failed, setFailed] = useState(false);

  const Icon =
    fallbackIcon === 'headphones'
      ? Headphones
      : fallbackIcon === 'smartphone'
        ? Smartphone
        : fallbackIcon === 'laptop'
          ? Laptop
          : fallbackIcon === 'watch'
            ? Watch
            : fallbackIcon === 'coffee'
              ? Coffee
              : Monitor;

  if (!imageUrl || failed) {
    return (
      <div
        className={cn(
          'flex flex-col items-center justify-center bg-gradient-to-br from-[#1E293B] to-[#0F172A] text-[#94A3B8] select-none',
          className
        )}
        role="img"
        aria-label={alt}
      >
        <Icon className="h-8 w-8 text-[#06B6D4]" strokeWidth={1.5} />
      </div>
    );
  }

  return (
    <img
      src={imageUrl}
      alt={alt}
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      className={cn('object-cover bg-[var(--bg-muted)]', className)}
    />
  );
}
