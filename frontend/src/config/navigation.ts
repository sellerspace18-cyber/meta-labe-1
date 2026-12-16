export interface NavItemManifest {
  id: string;
  label: string;
  href: string;
  iconKey: string;
  enabled: boolean;
  section: string;
}

export const navigation: NavItemManifest[] = [
  { id: "ads", label: "Ads & Compare", href: "/ads", iconKey: "ads", enabled: true, section: "workspace" },
  { id: "ads-configuration", label: "Noyau / Connections", href: "/ads-configuration", iconKey: "providers", enabled: true, section: "workspace" },
  { id: "messaging", label: "Messaging", href: "/messaging", iconKey: "messaging", enabled: true, section: "workspace" },
  { id: "whatsapp-web", label: "WhatsApp Web", href: "/whatsapp-web", iconKey: "whatsapp", enabled: true, section: "workspace" },
  { id: "pages", label: "Pages", href: "/pages", iconKey: "pages", enabled: true, section: "workspace" },
  { id: "sandbox", label: "Sandbox Ads", href: "/sandbox", iconKey: "sandbox", enabled: true, section: "workspace" },
  { id: "ai-agent", label: "AI Agent", href: "/ai-agent", iconKey: "ai", enabled: true, section: "workspace" },
  { id: "settings", label: "Settings", href: "/settings", iconKey: "settings", enabled: true, section: "workspace" },
];
