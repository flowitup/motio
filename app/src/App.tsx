import { useQueryClient } from "@tanstack/react-query";
import { Loader2, TriangleAlert } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router";
import { AppMenu } from "@/components/app-menu";
import { Button } from "@/components/ui/button";
import { useApi } from "@/lib/api";
import { useEngine } from "@/lib/engine";
import { t, useLang, type Messages } from "@/i18n";
import AccountPage from "@/pages/account";
import ClipsPage from "@/pages/clips";
import DubPage from "@/pages/dub";
import DubsPage from "@/pages/dubs";
import MarketPage from "@/pages/market";
import OptimizePage from "@/pages/optimize";
import PickedPage from "@/pages/picked";
import ScanPage from "@/pages/scan";
import SettingsPage from "@/pages/settings";

/** Trang cần engine: hiện trạng thái khởi động / lỗi thay vì nội dung. */
export function EngineGate({ children }: { children: ReactNode }) {
  const { info, restart } = useEngine();
  const navigate = useNavigate();
  if (info.status === "ready") return <>{children}</>;
  return (
    <div role={info.status === "starting" ? "status" : "alert"} className="flex h-full flex-col items-center justify-center gap-4 text-center">
      {info.status === "starting" ? (
        <>
          <Loader2 className="size-8 animate-spin text-muted-foreground" />
          <p className="text-muted-foreground">{t.engine.starting}</p>
        </>
      ) : (
        <>
          <TriangleAlert className="size-8 text-destructive" />
          <p className="font-medium">{t.engine.error}</p>
          {info.error && <p className="max-w-md text-sm text-muted-foreground">{t.native(info.error)}</p>}
          <div className="flex gap-2">
            <Button onClick={restart}>{t.engine.retry}</Button>
            <Button variant="outline" onClick={() => navigate("/settings")}>
              {t.engine.openSettings}
            </Button>
          </div>
        </>
      )}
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

  return (
    <div className="app-shell flex h-screen bg-background text-foreground">
      {/* A button, not a #link: the hash is the router's. */}
      <button
        type="button"
        onClick={() => main.current?.focus()}
        className="sr-only focus-visible:not-sr-only focus-visible:fixed focus-visible:top-2 focus-visible:left-16 focus-visible:z-50 focus-visible:rounded-lg focus-visible:bg-raised focus-visible:px-3 focus-visible:py-2 focus-visible:text-[13px] focus-visible:font-semibold"
      >
        {t.a11y.skip}
      </button>
      <AppMenu />
      <main ref={main} tabIndex={-1} className="app-main min-h-0 min-w-0 flex-1 overflow-y-auto pb-24 outline-none">
        <Routes>
          <Route path="/" element={<Navigate to="/market" replace />} />
          <Route path="/market" element={<EngineGate><MarketPage /></EngineGate>} />
          <Route path="/scan" element={<EngineGate><ScanPage /></EngineGate>} />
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
    </div>
  );
}
