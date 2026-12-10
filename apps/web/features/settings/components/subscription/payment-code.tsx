"use client";

import { useEffect, useRef, useState } from "react";

export function PaymentCode({ value, label }: { value: string; label: string }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    let active = true;
    void import("qrcode").then((qr) => {
      if (active && canvas.current) return qr.toCanvas(canvas.current, value, { width: 240, margin: 4 });
    }).catch(() => { if (active) setError(true); });
    return () => { active = false; };
  }, [value]);
  return <div>{error ? <p role="alert">{label}: {value}</p> : <canvas ref={canvas} role="img" aria-label={label} className="max-w-full" />}</div>;
}
