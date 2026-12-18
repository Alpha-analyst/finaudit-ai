import { useEffect, useState } from "react";
import { Sidebar } from "./components/Sidebar";
import { AuditList } from "./components/AuditList";
import { NewAudit } from "./components/NewAudit";
import { AuditView } from "./components/AuditView";
import { api } from "./api";

function useRoute() {
  const [hash, setHash] = useState(window.location.hash || "#/");
  useEffect(() => {
    const on = () => setHash(window.location.hash || "#/");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash.slice(1);
}

export const go = (path: string) => { window.location.hash = path; };

export default function App() {
  const route = useRoute();
  const [ai, setAi] = useState("…");
  const [demo, setDemo] = useState<{ hours: number; mb: number } | null>(null);
  useEffect(() => {
    api.health().then((h) => { setAi(h.ai); if (h.demo) setDemo({ hours: h.demo_hours, mb: h.max_mb }); }).catch(() => setAi("unreachable"));
  }, []);

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.metaKey || e.ctrlKey || e.altKey || t.closest("input, textarea, select, [contenteditable]")) return;
      if (e.key === "n") go("/new");
      if (e.key === "g") go("/");
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, []);

  const auditId = route.match(/^\/audit\/([a-z0-9]+)/)?.[1];
  return (
    <div className="shell">
      <Sidebar route={route} ai={ai} />
      <main className="main" id="main">
        {demo && <p className="demo-note">Public demo. Your audits are visible only to you and deleted after {demo.hours} hours.
          Annual reports are public, but do not upload confidential models. Files up to {demo.mb} MB.</p>}
        {route === "/new" ? <NewAudit /> : auditId ? <AuditView id={auditId} key={auditId} /> : <AuditList />}
      </main>
    </div>
  );
}
