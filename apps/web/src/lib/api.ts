import type { components } from "./api.gen";

type S = components["schemas"];
export type Listing = S["ListingOut"];
export type Seller = S["SellerOut"];
export type RiskReport = S["RiskReport"];
export type Signal = S["Signal"];
export type MatchResult = S["MatchResult"];
export type Scored = S["ScoredListing"];
export type StructuredQuery = S["StructuredQuery"];
export type Market = S["MarketOut"];
export type StreamEvents = S["StreamEvents"];
export type Schemas = S;

export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(API + path, {
    ...init,
    headers: { "content-type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `${res.status} ${res.statusText}`);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

/** Mock images are served by the API under a relative path. */
export const imageUrl = (u: string) => (u.startsWith("/") ? API + u : u);
