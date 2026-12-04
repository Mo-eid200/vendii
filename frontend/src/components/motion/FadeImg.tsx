"use client";

import { useState, type ImgHTMLAttributes } from "react";

/** An <img> that fades in when it has loaded instead of popping in line by line. */
export function FadeImg({ className = "", onLoad, ...rest }: ImgHTMLAttributes<HTMLImageElement>) {
  const [loaded, setLoaded] = useState(false);
  return (
    // eslint-disable-next-line @next/next/no-img-element, jsx-a11y/alt-text -- sized variants from the media CDN; alt passed through
    <img {...rest} className={`fade-img ${className}`} data-loaded={loaded}
         ref={(el) => { if (el?.complete && el.naturalWidth) setLoaded(true); }}
         onLoad={(e) => { setLoaded(true); onLoad?.(e); }} />
  );
}
