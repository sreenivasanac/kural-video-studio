import type { SVGProps } from 'react';

export interface KuralMarkProps extends SVGProps<SVGSVGElement> {
  size?: number;
}

/**
 * Geometric 5-pillar acoustic brand mark for Kural Video Studio.
 * Crisp at 16px, 24px, 32px, and app-icon sizes.
 */
export function KuralMark({ size = 18, ...props }: KuralMarkProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.1"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...props}
    >
      <path d="M12 3v18" />
      <path d="M7 7v10" />
      <path d="M17 7v10" />
      <path d="M2.5 10.5v3" />
      <path d="M21.5 10.5v3" />
    </svg>
  );
}
