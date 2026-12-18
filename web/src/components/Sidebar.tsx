import { FilePlus2, ListChecks, Cpu } from "lucide-react";

export function Sidebar({ route, ai }: { route: string; ai: string }) {
  const items = [
    { href: "#/", label: "Audits", key: "G", icon: ListChecks, active: route === "/" || route.startsWith("/audit") },
    { href: "#/new", label: "New audit", key: "N", icon: FilePlus2, active: route === "/new" },
  ];
  return (
    <aside className="sidebar" aria-label="Main">
      <a className="brand" href="#/">
        <svg width="22" height="22" viewBox="0 0 32 32" aria-hidden="true">
          <rect width="32" height="32" rx="7" fill="var(--ink)" />
          <rect x="7" y="14" width="18" height="6" rx="1.5" fill="var(--mark)" />
          <rect x="7" y="9" width="12" height="2.5" rx="1" fill="#fff" />
          <rect x="7" y="22.5" width="15" height="2.5" rx="1" fill="#fff" />
        </svg>
        FinAudit AI
      </a>
      <nav>
        {items.map((i) => (
          <a key={i.href} href={i.href} className={i.active ? "nav active" : "nav"} aria-current={i.active ? "page" : undefined}>
            <i.icon size={16} strokeWidth={1.75} aria-hidden="true" />
            <span>{i.label}</span>
            <kbd>{i.key}</kbd>
          </a>
        ))}
      </nav>
      <div className="side-foot">
        <p className="ai"><Cpu size={14} strokeWidth={1.75} aria-hidden="true" /> AI: {ai === "off" ? "off (rules only)" : ai}</p>
        <p>Numbers are recalculated in exact decimal arithmetic. AI never supplies a figure.</p>
      </div>
    </aside>
  );
}
