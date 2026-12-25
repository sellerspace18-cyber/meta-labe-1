"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Icon } from "@/components/ui";
import { useAuth } from "@/features/auth/AuthProvider";
import { listSessions } from "@/features/whatsapp-web/api";
import type { CSSProperties } from "react";

const modules = [
  { label: "WhatsApp", href: "/whatsapp-web", icon: "whatsapp", brand: true, accent: "#16A36A" },
  { label: "Meta Ads", href: "/meta-hierarchy/tree", icon: "chart-line", accent: "#5B6EE1" },
  { label: "AI Chat", href: "/ai-agent", icon: "robot", accent: "#8B5CF6" },
  { label: "Connections", href: "/ads-configuration", icon: "plug", accent: "#5B6EE1" },
  { label: "Settings", href: "/settings", icon: "gear" },
];

export default function HomePage() {
  const { user } = useAuth();
  const [query, setQuery] = useState("");
  const [sessions, setSessions] = useState<number | null>(null);
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    let active = true;
    listSessions()
      .then((items) => {
        if (active) setSessions(items.filter((item) => item.status === "connected").length);
      })
      .catch(() => {
        if (active) setSessions(null);
      });
    return () => { active = false; };
  }, []);

  const matches = modules.filter((item) => item.label.toLowerCase().includes(query.trim().toLowerCase()));

  return (
    <div className="home-page">
      <header className="home-heading">
        <p className="eyebrow">WORKSPACE</p>
        <h1>Good {now.getHours() < 12 ? "morning" : now.getHours() < 18 ? "afternoon" : "evening"}{user ? `, ${user.username}` : ""}</h1>
      </header>

      <form className="quick-jump" onSubmit={(event) => {
        event.preventDefault();
        const match = matches[0];
        if (match) window.location.assign(match.href);
      }}>
        <Icon name="magnifying-glass" />
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search or quick jump"
          aria-label="Search or quick jump"
        />
      </form>

      <div className="module-grid">
        {matches.map((item) => (
          <Link className="module-card" href={item.href} key={item.label} style={{ "--module-accent": item.accent } as CSSProperties}>
            <span className="module-icon"><Icon name={item.icon} type={item.brand ? "brands" : "solid"} /></span>
            <span>{item.label}</span>
            <Icon name="arrow-right" className="module-arrow" />
          </Link>
        ))}
        {user?.role === "ADMIN" && (
          <Link className="module-card" href="/admin">
            <span className="module-icon"><Icon name="sliders" /></span>
            <span>Admin &amp; System</span>
            <Icon name="arrow-right" className="module-arrow" />
          </Link>
        )}
      </div>

      <section className="overview-strip" aria-label="Workspace overview">
        <article className="overview-card">
          <p>WhatsApp Sessions</p>
          <strong className="numeric-readout">{sessions ?? "—"}</strong>
          <Link className="button button-secondary" href="/whatsapp-web">Open WhatsApp</Link>
        </article>
        <article className="overview-card">
          <p>Meta Ads Pulse</p>
          <div className="pulse-readout"><span><small>Spend</small><strong className="numeric-readout">—</strong></span><span><small>Results</small><strong className="numeric-readout">—</strong></span></div>
          <Link className="button button-secondary" href="/meta-hierarchy/tree">Open Meta Ads</Link>
        </article>
        <article className="overview-card">
          <p>Workspace Clock</p>
          <strong className="numeric-readout clock-readout">{now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</strong>
          <div className="ai-status"><span className="status-dot" /> AI socket <strong>Ready</strong></div>
          <Link className="button button-secondary" href="/ai-agent">Open AI Chat</Link>
        </article>
      </section>
    </div>
  );
}
