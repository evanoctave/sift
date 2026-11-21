"use client";

import { useState } from "react";
import { api, imageUrl, type Schemas } from "@/lib/api";
import { useSearch } from "@/hooks/use-search";

export default function Home() {
  const [text, setText] = useState("");
  const [searchId, setSearchId] = useState<string | null>(null);
  const search = useSearch(searchId);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const res = await api<Schemas["SearchCreated"]>("/api/search", { method: "POST", body: JSON.stringify({ text }) });
    setSearchId(res.search_id);
  }

  return (
    <main className="mx-auto max-w-5xl p-6">
      <form onSubmit={submit} className="flex gap-2">
        <input
          aria-label="Search"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="What are you hunting for?"
          className="flex-1 rounded-md border px-3 py-2"
        />
        <button className="rounded-md border px-4">Search</button>
      </form>
      <p className="mt-3 text-sm">
        {Object.entries(search.platforms).map(([p, st]) => `${p} ${st.status === "error" ? "degraded" : st.count}`).join(" · ")}
      </p>
      <ul className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        {search.order.map((id) => {
          const { listing, risk } = search.items[id];
          return (
            <li key={id} className="rounded-md border p-2 text-sm">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {listing.images[0] && <img src={imageUrl(listing.images[0])} alt="" className="aspect-[4/3] w-full rounded object-cover" />}
              <div className="mt-1 line-clamp-2">{listing.title}</div>
              <div className="font-mono">${listing.price} · trust {risk?.trust_score ?? "…"}</div>
            </li>
          );
        })}
      </ul>
    </main>
  );
}
