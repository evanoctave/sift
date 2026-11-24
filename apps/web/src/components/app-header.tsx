"use client";

import { Moon, Sun } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/", label: "Search" },
  { href: "/watchlists", label: "Watchlists" },
  { href: "/settings", label: "Settings" },
];

export function focusSearch() {
  const el = document.getElementById("sift-search") as HTMLInputElement | null;
  el?.focus();
  el?.select();
  return !!el;
}

function toggleTheme() {
  const dark = document.documentElement.classList.toggle("dark");
  localStorage.setItem("sift-theme", dark ? "dark" : "light");
}

export function AppHeader({ children }: { children?: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();

  // Cmd/Ctrl+K focuses the search box from anywhere; from other pages it goes home first.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (!focusSearch()) router.push("/?focus=1");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [router]);

  return (
    <header className="sticky top-0 z-30 border-b border-border bg-background/85 backdrop-blur-md">
      <div className="mx-auto flex min-h-14 max-w-[1400px] flex-wrap items-center gap-x-3 px-4 sm:px-6">
        <Link href="/" className="group flex items-center gap-2 rounded-md font-heading text-[21px] font-medium leading-none tracking-tight" aria-label="Sift home">
          {/* A sieve with one find dropping through; the same drawing is src/app/icon.svg. */}
          <svg width="26" height="26" viewBox="0 0 24 24" aria-hidden className="transition-transform duration-300 ease-out group-hover:-rotate-6 group-hover:scale-110">
            <rect x="1" y="1" width="22" height="22" rx="7" fill="var(--primary)" />
            <path d="M5.5 7h13M7.5 10.75h9M9.5 14.5h5" stroke="var(--primary-foreground)" strokeWidth="1.9" strokeLinecap="round" />
            <path d="M12 16.9l1.9 1.9-1.9 1.9-1.9-1.9z" fill="var(--primary-foreground)" className="animate-drop [animation-delay:150ms]" />
          </svg>
          Sift
        </Link>
        <div className="hidden min-w-0 flex-1 sm:block">{children}</div>
        <nav aria-label="Main" className="ml-auto flex items-center gap-0.5">
          {NAV.map((n) => (
            <Link
              key={n.href}
              href={n.href}
              aria-current={pathname === n.href ? "page" : undefined}
              className={cn(
                "rounded-md px-2.5 py-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground",
                pathname === n.href && "bg-muted text-foreground",
                n.href === "/" && "max-sm:hidden",
              )}
            >
              {n.label}
            </Link>
          ))}
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Switch between dark and light theme"
            className="ml-1 grid size-8 place-items-center rounded-md text-muted-foreground transition-[color,background-color,transform] duration-300 hover:rotate-45 hover:bg-muted hover:text-foreground active:scale-90"
          >
            <Sun className="hidden size-4 dark:block" />
            <Moon className="size-4 dark:hidden" />
          </button>
        </nav>
        {children && <div className="w-full pb-2.5 sm:hidden">{children}</div>}
      </div>
    </header>
  );
}
