import { expect, test } from "vitest";
import { reducer, type SearchState } from "./use-search";

const listing = { id: "ebay:1", platform: "ebay", title: "RTX 3090" } as never;
const start: SearchState = { status: "streaming", platforms: {}, items: {}, order: [] };

test("folds stream events into state without duplicating cards", () => {
  let s = reducer(start, { type: "platform_started", data: { platform: "ebay", count: 0, message: null, mock: true } });
  s = reducer(s, { type: "listing", data: listing });
  s = reducer(s, { type: "listing", data: listing });
  expect(s.order).toEqual(["ebay:1"]);
  expect(s.platforms.ebay).toMatchObject({ status: "scanning", count: 1 });
  s = reducer(s, { type: "listing_scored", data: { listing, match: { score: 90, notes: [], hidden_reason: null }, risk: { trust_score: 80 } as never } });
  expect(s.items["ebay:1"].risk?.trust_score).toBe(80);
  expect(s.order).toHaveLength(1);
});

test("a platform error survives platform_done and the search still finishes", () => {
  let s = reducer(start, { type: "platform_started", data: { platform: "facebook", count: 0, message: null, mock: false } });
  s = reducer(s, { type: "platform_error", data: { platform: "facebook", count: 0, message: "login required", mock: false } });
  s = reducer(s, { type: "platform_done", data: { platform: "facebook", count: 0, message: null, mock: false } });
  expect(s.platforms.facebook).toMatchObject({ status: "error", message: "login required" });
  s = reducer(s, { type: "done", data: { total: 0, hidden: 0, market: null } });
  expect(s.status).toBe("done");
});
