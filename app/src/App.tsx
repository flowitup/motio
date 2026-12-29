import { useQueryClient } from "@tanstack/react-query";
import { CircleNotchIcon, PlugsIcon } from "@phosphor-icons/react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router";
import { AppMenu } from "@/components/app-menu";
import { Empty } from "@/components/page";
import { PickBar } from "@/components/pick-bar";
import { Button } from "@/components/ui/button";
import { useApi } from "@/lib/api";
import { useEngine } from "@/lib/engine";
import { useGlowUrl } from "@/lib/shell";
import { t, useLang, type Messages } from "@/i18n";
import AccountPage from "@/pages/account";
import ClipsPage from "@/pages/clips";
import DubPage from "@/pages/dub";
import DubsPage from "@/pages/dubs";
import MarketPage from "@/pages/market";
import OptimizePage from "@/pages/optimize";
import PickedPage from "@/pages/picked";
import ScanPage from "@/pages/scan";
import TrendsPage from "@/pages/trends";
import DownloadsPage from "@/pages/downloads";
import JobsPage from "@/pages/jobs";
import SettingsPage from "@/pages/settings";

/** Trang cần engine: hiện trạng thái khởi động / lỗi thay vì nội dung. */
export function EngineGate({ children }: { children: ReactNode }) {
  const { info, restart } = useEngine();
  const navigate = useNavigate();
  if (info.status === "ready") return <>{children}</>;
  if (info.status === "starting")
    return (
      <div role="status" className="grid h-full place-items-center">
        <Empty icon={<CircleNotchIcon className="animate-spin" />} title={t.engine.starting} />
      </div>
    );
  return (
    <div role="alert" className="grid h-full place-items-center">
      <Empty
        icon={<PlugsIcon />}
        title={t.engine.error}
        action={
          <>
            <Button onClick={restart}>{t.engine.retry}</Button>
            <Button variant="secondary" onClick={() => navigate("/settings?tab=app")}>
              {t.engine.openSettings}
            </Button>
          </>
        }
      >
        {info.error && t.native(info.error)}
      </Empty>
    </div>
  );
}

/** The engine writes its errors in the app's language (UI_LANG in its settings). */
function useEngineLang() {
  const api = useApi();
  const lang = useLang();
  useEffect(() => {
    if (!api) return;
    api
      .settings()
      .then((s) => ((s.UI_LANG?.value || "en") === lang ? undefined : api.saveSettings({ UI_LANG: lang })))
      .catch(() => {}); // engine older than the language switch: it stays in English
  }, [api, lang]);
}

/** The window title follows the page. */
function useDocumentTitle() {
  const { pathname } = useLocation();
  const section = pathname.split("/")[1] as keyof Messages["nav"];
  const page = section in t.nav ? t.nav[section] : t.appName;
  useEffect(() => {
    document.title = `${page} · ${t.appName}`;
  }, [page]);
}

/** The light at the top of the window, from the picture the page chose. */
function Glow() {
  const url = useGlowUrl();
  return (
    <div aria-hidden className="glow pointer-events-none absolute inset-x-0 top-0 z-0 overflow-hidden">
      {url && <img key={url} src={url} alt="" referrerPolicy="no-referrer" className="animate-fade" />}
    </div>
  );
}

export default function App() {
  const { info } = useEngine();
  const qc = useQueryClient();
  // Đổi engine (khởi động lại, local ↔ từ xa) hoặc đổi ngôn ngữ (App dựng lại): tải lại dữ liệu.
  useEffect(() => {
    qc.resetQueries();
  }, [info.url, info.token, qc]);
  useEngineLang();
  useDocumentTitle();
  const main = useRef<HTMLElement>(null);
  const { pathname } = useLocation();
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    main.current?.scrollTo(0, 0); // no implicit return: newer browsers answer with a promise
  }, [pathname]);

  return (
    <div
      data-scrolled={scrolled ? "" : undefined}
      // clip, not hidden: the light is taller than a small window, and a focused card would scroll the whole app up
      className="relative isolate grid h-dvh grid-cols-[76px_minmax(0,1fr)] overflow-clip bg-ground text-ink"
    >
      {/* A button, not a #link: the hash is the router's. */}
      <button
        type="button"
        onClick={() => main.current?.focus()}
        className="sr-only focus-visible:not-sr-only focus-visible:fixed focus-visible:top-2 focus-visible:left-20 focus-visible:z-50 focus-visible:rounded-full focus-visible:bg-primary focus-visible:px-4 focus-visible:py-2 focus-visible:text-sm focus-visible:font-semibold focus-visible:text-on-primary"
      >
        {t.a11y.skip}
      </button>
      <Glow />
      <AppMenu />
      <main
        ref={main}
        tabIndex={-1}
        onScroll={(e) => setScrolled(e.currentTarget.scrollTop > 8)}
        className="relative z-1 min-w-0 overflow-x-hidden overflow-y-auto outline-none"
      >
        <Routes>
          <Route path="/" element={<Navigate to="/market" replace />} />
          <Route path="/market" element={<EngineGate><MarketPage /></EngineGate>} />
          <Route path="/scan" element={<EngineGate><ScanPage /></EngineGate>} />
          <Route path="/trends" element={<EngineGate><TrendsPage /></EngineGate>} />
          <Route path="/downloads" element={<EngineGate><DownloadsPage /></EngineGate>} />
          <Route path="/jobs" element={<EngineGate><JobsPage /></EngineGate>} />
          <Route path="/clips" element={<EngineGate><ClipsPage /></EngineGate>} />
          <Route path="/clips/:id" element={<EngineGate><AccountPage /></EngineGate>} />
          <Route path="/picked" element={<EngineGate><PickedPage /></EngineGate>} />
          <Route path="/dubs" element={<EngineGate><DubsPage /></EngineGate>} />
          <Route path="/dubs/:id" element={<EngineGate><DubPage /></EngineGate>} />
          <Route path="/optimize" element={<EngineGate><OptimizePage /></EngineGate>} />
          <Route path="/optimize/:id" element={<EngineGate><OptimizePage /></EngineGate>} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/market" replace />} /> {/* old links (projects, tools…) */}
        </Routes>
      </main>
      {/* A video opened from any page is drawn here: over the page, beside the menu (components/viewer.tsx). */}
      <div id="stage" className="contents" />
      <PickBar />
    </div>
  );
}
