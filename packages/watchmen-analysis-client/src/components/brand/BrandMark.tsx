import React from 'react';
import { cn } from '@/lib/utils';

// The four-point star that stands for the product. One path, shared by the sidebar and the sign-in pages.
export const BRAND_STAR_PATH = 'M12 2L14.4 9.6L22 12L14.4 14.4L12 22L9.6 14.4L2 12L9.6 9.6L12 2Z';

interface BrandMarkProps {
  className?: string;
}

const BrandMark: React.FC<BrandMarkProps> = ({ className }) => (
  <div
    className={cn(
      'flex shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-purple-500 to-purple-600 text-white',
      className,
    )}
  >
    <svg
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={BRAND_STAR_PATH} />
    </svg>
  </div>
);

export default BrandMark;
