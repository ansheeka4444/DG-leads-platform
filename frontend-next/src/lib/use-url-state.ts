"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useMemo } from "react";

/**
 * Typed state stored in the URL query string (shareable, survives refresh).
 * Keys equal to their default are omitted from the URL.
 */
export function useUrlState<T extends Record<string, string>>(defaults: T) {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();

  const state = useMemo(() => {
    const result = { ...defaults };
    for (const key of Object.keys(defaults) as Array<keyof T>) {
      const value = params.get(String(key));
      if (value !== null) result[key] = value as T[keyof T];
    }
    return result;
    // `defaults` is a module constant at every call site.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);

  const setState = useCallback(
    (patch: Partial<T>) => {
      const next = new URLSearchParams(params.toString());
      for (const [key, value] of Object.entries(patch)) {
        if (value === undefined || value === defaults[key]) next.delete(key);
        else next.set(key, String(value));
      }
      const query = next.toString();
      router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [params, pathname, router],
  );

  return [state, setState] as const;
}

export function useDebouncedCallback<A extends unknown[]>(fn: (...args: A) => void, wait = 300) {
  const ref = useMemo(() => ({ timer: undefined as ReturnType<typeof setTimeout> | undefined }), []);
  return useCallback(
    (...args: A) => {
      clearTimeout(ref.timer);
      ref.timer = setTimeout(() => fn(...args), wait);
    },
    [fn, ref, wait],
  );
}
