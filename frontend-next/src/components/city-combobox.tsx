"use client";

import { MapPin, X } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { formatNumber } from "@/lib/format";
import { cn } from "./ui";

interface CityOption {
  name: string;
  state: string;
  total: number;
}

const MAX_VISIBLE = 60;

/**
 * Searchable city/town picker (thousands of localities don't fit a <select>).
 * Enter on free text filters by that exact locality name.
 */
export function CityCombobox({
  options,
  value,
  stateFilter,
  onSelect,
}: {
  options: CityOption[];
  value: string;
  stateFilter: string;
  onSelect: (city: string, state?: string) => void;
}) {
  const [query, setQuery] = useState(value);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const listId = useId();
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => setQuery(value), [value]);

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node)) {
        setOpen(false);
        setQuery(value);
      }
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [value]);

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = q && q !== value.toLowerCase() ? options.filter((o) => o.name.toLowerCase().includes(q)) : options;
    // Prefix matches first, then by lead count (already sorted by the API).
    return q ? [...list].sort((a, b) => Number(!a.name.toLowerCase().startsWith(q)) - Number(!b.name.toLowerCase().startsWith(q))) : list;
  }, [options, query, value]);
  const visible = matches.slice(0, MAX_VISIBLE);

  const choose = (option?: CityOption) => {
    setOpen(false);
    if (option) {
      onSelect(option.name, option.state);
    } else if (query.trim()) {
      onSelect(query.trim());
    }
  };

  return (
    <div ref={root} className="relative">
      <MapPin size={15} className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-muted" />
      <input
        role="combobox"
        aria-label="City or town"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={open && visible[active] ? `${listId}-${active}` : undefined}
        className={cn("field pl-8", value && "pr-8 font-semibold")}
        placeholder={stateFilter ? `Any city in ${stateFilter}` : `Any city · ${formatNumber(options.length)}+`}
        value={query}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setQuery(e.target.value);
          setActive(0);
          setOpen(true);
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setOpen(true);
            setActive((i) => Math.min(i + 1, visible.length - 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((i) => Math.max(i - 1, 0));
          } else if (e.key === "Enter") {
            e.preventDefault();
            const exact = matches.find((o) => o.name.toLowerCase() === query.trim().toLowerCase());
            choose(open ? (visible[active] ?? exact) : exact);
          } else if (e.key === "Escape") {
            setOpen(false);
            setQuery(value);
          }
        }}
      />
      {value && (
        <button
          type="button"
          aria-label="Clear city"
          className="absolute top-1/2 right-2 grid size-6 -translate-y-1/2 place-items-center rounded-md text-muted hover:bg-surface-2 hover:text-fg"
          onClick={() => {
            setQuery("");
            onSelect("");
          }}
        >
          <X size={14} />
        </button>
      )}

      {open && (
        <ul
          id={listId}
          role="listbox"
          className="animate-in absolute z-20 mt-1.5 max-h-80 w-full min-w-64 overflow-auto rounded-xl border border-border bg-surface p-1 shadow-xl"
        >
          {visible.length === 0 && (
            <li className="px-3 py-2.5 text-sm text-muted">
              No listed match — press <kbd className="rounded border border-border px-1">Enter</kbd> to search “{query}”
            </li>
          )}
          {visible.map((option, index) => (
            <li
              key={`${option.state}|${option.name}`}
              id={`${listId}-${index}`}
              role="option"
              aria-selected={index === active}
              onMouseEnter={() => setActive(index)}
              onMouseDown={(e) => {
                e.preventDefault();
                choose(option);
              }}
              className={cn(
                "flex cursor-pointer items-center justify-between gap-3 rounded-lg px-3 py-2 text-sm",
                index === active && "bg-brand-soft text-brand",
              )}
            >
              <span className="min-w-0 truncate">
                <span className="font-medium">{option.name}</span>
                {!stateFilter && option.state && <span className="text-muted">, {option.state}</span>}
              </span>
              <span className="shrink-0 text-xs text-muted tabular-nums">{formatNumber(option.total)}</span>
            </li>
          ))}
          {matches.length > MAX_VISIBLE && (
            <li className="px-3 py-2 text-xs text-muted">
              {formatNumber(matches.length - MAX_VISIBLE)} more — keep typing to narrow down
            </li>
          )}
        </ul>
      )}
    </div>
  );
}
