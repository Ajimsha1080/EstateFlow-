"use client";

import { useId } from "react";
import { cn } from "@/lib/utils";

type BrandLogoProps = {
  className?: string;
  size?: "sm" | "md";
};

/** Custom EstateFlow AI architectural + flow + AI spark brand mark. */
export function BrandLogo({ className, size = "sm" }: BrandLogoProps) {
  const uid = useId().replace(/:/g, "");
  const bgId = `ef-bg-${uid}`;
  const shineId = `ef-shine-${uid}`;
  const dims = size === "md" ? "h-9 w-9 rounded-[10px]" : "h-8 w-8 rounded-[9px]";

  return (
    <div
      className={cn(
        "relative flex shrink-0 items-center justify-center overflow-hidden shadow-[0_2px_8px_rgba(79,70,229,0.35),inset_0_1px_0_rgba(255,255,255,0.28)]",
        dims,
        className,
      )}
    >
      <svg
        viewBox="0 0 36 36"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="h-full w-full"
        aria-hidden="true"
      >
        <defs>
          <linearGradient id={bgId} x1="2" y1="2" x2="34" y2="34" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#6366F1" />
            <stop offset="52%" stopColor="#4F46E5" />
            <stop offset="100%" stopColor="#7C3AED" />
          </linearGradient>
          <linearGradient id={shineId} x1="18" y1="0" x2="18" y2="20" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.22" />
            <stop offset="100%" stopColor="#FFFFFF" stopOpacity="0" />
          </linearGradient>
        </defs>

        <rect width="36" height="36" rx="9" fill={`url(#${bgId})`} />
        <rect width="36" height="20" rx="9" fill={`url(#${shineId})`} />

        {/* Architectural skyline / twin tower silhouette */}
        <path
          d="M10.5 24.5V15.2L15 11.5L19.5 15.2V24.5"
          stroke="#FFFFFF"
          strokeWidth="2.1"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d="M19.5 17.5L23.5 14.5L26 16.5V24.5"
          stroke="#FFFFFF"
          strokeOpacity="0.88"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />

        {/* Flow curve sweeping across the base */}
        <path
          d="M7.5 24.5C11.5 22 15.5 26.8 20.5 24.3C23.5 22.8 26 23.4 28.5 24.5"
          stroke="#E0E7FF"
          strokeWidth="2"
          strokeLinecap="round"
        />

        {/* AI 4-point spark */}
        <path
          d="M25.5 7.5L26.2 9.5L28.2 10.2L26.2 10.9L25.5 12.9L24.8 10.9L22.8 10.2L24.8 9.5L25.5 7.5Z"
          fill="#FFFFFF"
        />
      </svg>
    </div>
  );
}
