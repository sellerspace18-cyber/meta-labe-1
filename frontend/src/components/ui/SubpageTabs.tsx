"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { Icon } from "./Icon";

export interface SubpageTab {
  label: string;
  href: string;
  icon: string;
}

export function SubpageTabs({ tabs }: { tabs: SubpageTab[] }) {
  const pathname = usePathname();
  return (
    <nav className="subpage-tabs" aria-label="Page sections">
      {tabs.map((tab) => {
        const active = pathname === tab.href;
        return (
          <Link className={`subpage-tab ${active ? "active" : ""}`} href={tab.href} key={tab.href} aria-current={active ? "page" : undefined}>
            <Icon name={tab.icon} />
            <span>{tab.label}</span>
          </Link>
        );
      })}
    </nav>
  );
}
