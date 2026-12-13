"use client";

import { useEffect, useRef } from "react";

const FLASH_MS = 500;

/** Briefly add flash-up / flash-down to the element whenever `value` changes. */
export function useFlash<T extends HTMLElement>(value: number | null | undefined) {
  const ref = useRef<T>(null);
  const prev = useRef(value);

  useEffect(() => {
    const el = ref.current;
    const before = prev.current;
    prev.current = value;
    if (!el || before == null || value == null || before === value) return;
    const cls = value > before ? "flash-up" : "flash-down";
    el.classList.remove("flash-up", "flash-down");
    el.classList.add(cls);
    const timer = setTimeout(() => el.classList.remove(cls), FLASH_MS);
    return () => clearTimeout(timer);
  }, [value]);

  return ref;
}
