export interface NavItemManifest {
  id: string;
  label: string;
  href: string;
  iconKey: string;
  enabled: boolean;
  section: string;
  accent?: string;
  apiPrefix?: string;
  children?: NavItemManifest[];
}

export const navigation: NavItemManifest[] = [
  {
    id: "home",
    label: "Home",
    href: "/",
    iconKey: "house",
    enabled: true,
    section: "workspace",
  },
  {
    id: "meta-ads",
    label: "Meta Ads",
    href: "/meta-hierarchy/tree",
    iconKey: "chart-line",
    enabled: true,
    section: "workspace",
    accent: "#5B6EE1",
    apiPrefix: "/api/meta-hierarchy",
    children: [
      { id: "meta-hierarchy-tree", label: "Tree & Extract", href: "/meta-hierarchy/tree", iconKey: "folder-tree", enabled: true, section: "meta-hierarchy", apiPrefix: "/api/meta-hierarchy" },
      { id: "meta-hierarchy-explorer", label: "Explorer", href: "/meta-hierarchy", iconKey: "diagram-project", enabled: true, section: "meta-hierarchy", apiPrefix: "/api/meta-hierarchy" },
      { id: "meta-hierarchy-breakdowns", label: "Breakdowns", href: "/meta-hierarchy/breakdowns", iconKey: "table-cells", enabled: true, section: "meta-hierarchy", apiPrefix: "/api/meta-hierarchy" },
    ],
  },
  {
    id: "ads-configuration",
    label: "Connections",
    href: "/ads-configuration",
    iconKey: "plug",
    enabled: true,
    section: "workspace",
    accent: "#5B6EE1",
    children: [
      { id: "ads-providers", label: "Providers", href: "/ads-configuration", iconKey: "server", enabled: true, section: "configuration", apiPrefix: "/api/providers" },
      { id: "ads-variables", label: "Variables & Keys", href: "/ads-configuration/variables", iconKey: "key", enabled: true, section: "configuration", apiPrefix: "/api/providers" },
      { id: "ads-traffic", label: "Traffic & Shield", href: "/ads-configuration/traffic", iconKey: "shield-halved", enabled: true, section: "configuration", apiPrefix: "/api/gateway" },
      { id: "ads-health", label: "System Health", href: "/ads-configuration/health", iconKey: "heart-pulse", enabled: true, section: "configuration", apiPrefix: "/api/system" },
    ],
  },
  {
    id: "whatsapp-web",
    label: "WhatsApp Web",
    href: "/whatsapp-web",
    iconKey: "whatsapp",
    enabled: true,
    section: "workspace",
    accent: "#16A36A",
    apiPrefix: "/api/whatsapp-web",
    children: [
      { id: "whatsapp-inbox", label: "Inbox & Chat", href: "/whatsapp-web", iconKey: "inbox", enabled: true, section: "whatsapp", apiPrefix: "/api/whatsapp-web" },
      { id: "whatsapp-sessions", label: "Sessions & QR", href: "/whatsapp-web/sessions", iconKey: "qrcode", enabled: true, section: "whatsapp", apiPrefix: "/api/whatsapp-web" },
    ],
  },
  {
    id: "pages",
    label: "Pages",
    href: "/pages",
    iconKey: "file-lines",
    enabled: true,
    section: "workspace",
    apiPrefix: "/api/pages",
  },
  { id: "messaging", label: "Messaging", href: "/messaging", iconKey: "comments", enabled: true, section: "workspace", accent: "#16A36A", apiPrefix: "/api/messaging" },
  { id: "ai-agent", label: "AI Chat", href: "/ai-agent", iconKey: "robot", enabled: true, section: "workspace", accent: "#8B5CF6", apiPrefix: "/api/ai-agent" },
  { id: "settings", label: "Settings", href: "/settings", iconKey: "gear", enabled: true, section: "workspace" },
];
