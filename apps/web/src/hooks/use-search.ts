"use client";

import { useEffect, useReducer } from "react";
import { API, type Listing, type Market, type MatchResult, type RiskReport, type StreamEvents, type StructuredQuery } from "@/lib/api";

export type Item = { listing: Listing; match?: MatchResult; risk?: RiskReport };
export type PlatformState = { status: "scanning" | "done" | "error"; count: number; message?: string | null; mock: boolean };
export type SearchState = {
  status: "idle" | "streaming" | "done" | "error";
  text?: string;
  query?: StructuredQuery;
  parser?: string;
  platforms: Record<string, PlatformState>;
  items: Record<string, Item>;
  order: string[];
  market?: Market | null;
  error?: string;
};

type Action =
  | { [K in keyof StreamEvents]: { type: K; data: StreamEvents[K] } }[keyof StreamEvents]
  | { type: "reset" }
  | { type: "failed"; message: string };

const initial: SearchState = { status: "idle", platforms: {}, items: {}, order: [] };
const EVENTS: (keyof StreamEvents)[] = ["parsed", "platform_started", "listing", "listing_scored", "platform_error", "platform_done", "done"];

export function reducer(s: SearchState, a: Action): SearchState {
  switch (a.type) {
    case "reset":
      return { ...initial, status: "streaming" };
    case "failed":
      return { ...s, status: "error", error: a.message };
    case "parsed":
      return { ...s, text: a.data.text, query: a.data.query, parser: a.data.parser };
    case "platform_started":
      return { ...s, platforms: { ...s.platforms, [a.data.platform]: { status: "scanning", count: 0, mock: a.data.mock } } };
    case "platform_error":
      return { ...s, platforms: { ...s.platforms, [a.data.platform]: { ...s.platforms[a.data.platform], status: "error", message: a.data.message } } };
    case "platform_done": {
      const prev = s.platforms[a.data.platform];
      const status = prev?.status === "error" ? "error" : "done";
      return { ...s, platforms: { ...s.platforms, [a.data.platform]: { ...prev, status, count: a.data.count, mock: a.data.mock } } };
    }
    case "listing": {
      const known = a.data.id in s.items;
      const p = s.platforms[a.data.platform];
      return {
        ...s,
        items: { ...s.items, [a.data.id]: { ...s.items[a.data.id], listing: a.data } },
        order: known ? s.order : [...s.order, a.data.id],
        platforms: p && !known ? { ...s.platforms, [a.data.platform]: { ...p, count: p.count + 1 } } : s.platforms,
      };
    }
    case "listing_scored": {
      const id = a.data.listing.id;
      return { ...s, items: { ...s.items, [id]: a.data }, order: id in s.items ? s.order : [...s.order, id] };
    }
    case "done":
      return { ...s, status: "done", market: a.data.market };
  }
}

/** Opens the SSE stream for a search and folds its events into one state object. */
export function useSearch(searchId: string | null): SearchState {
  const [state, dispatch] = useReducer(reducer, initial);
  useEffect(() => {
    if (!searchId) return;
    dispatch({ type: "reset" });
    const es = new EventSource(`${API}/api/search/${searchId}/stream`);
    let finished = false;
    for (const name of EVENTS) {
      es.addEventListener(name, (e) => {
        dispatch({ type: name, data: JSON.parse((e as MessageEvent).data) } as Action);
        if (name === "done") {
          finished = true;
          es.close();
        }
      });
    }
    es.onerror = () => {
      es.close(); // never auto-reconnect: that would re-run the search against the platforms
      if (!finished) dispatch({ type: "failed", message: "Lost connection to the Sift API." });
    };
    return () => es.close();
  }, [searchId]);
  return searchId ? state : initial;
}
