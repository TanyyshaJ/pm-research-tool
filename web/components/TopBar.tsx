"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, getToken, setToken, type Me } from "@/lib/api";

export default function TopBar() {
  const path = usePathname();
  const [me, setMe] = useState<Me | null>(null);

  useEffect(() => {
    if (!getToken() || path === "/login" || path === "/signup") return;
    api<Me>("/me").then(setMe).catch(() => setMe(null));
  }, [path]);

  return (
    <header className="topbar">
      <Link href="/" className="brand">PM Research</Link>
      {me ? (
        <div className="row small">
          {!me.live_model && <span className="badge warn" title="LLM_BACKEND=fake on the server">Demo model</span>}
          <span className="muted" title="Runs are free; the daily limit shares free model quotas fairly">
            {me.usage.runs_left_today} of {me.usage.daily_run_limit} free runs left today
          </span>
          <span className="muted">{me.workspace.name}</span>
          <button
            className="ghost"
            onClick={() => {
              setToken(null);
              window.location.href = "/login";
            }}
          >
            Sign out
          </button>
        </div>
      ) : null}
    </header>
  );
}
