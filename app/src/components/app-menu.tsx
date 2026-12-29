import {
  BookmarkSimpleIcon,
  CloudArrowDownIcon,
  DownloadSimpleIcon,
  FireIcon,
  GearSixIcon,
  ListChecksIcon,
  MagnifyingGlassIcon,
  MicrophoneIcon,
  PaperPlaneTiltIcon,
  SparkleIcon,
  TrendUpIcon,
  UsersThreeIcon,
  type Icon,
} from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link, useLocation } from "react-router";
import { useApi } from "@/lib/api";
import { useEngine } from "@/lib/engine";
import { useUpdater } from "@/lib/updater";
import { cn } from "@/lib/utils";
import { t, type Messages } from "@/i18n";

const NAV: { to: string; label: keyof Messages["nav"]; icon: Icon; weight?: "bold" }[] = [
  { to: "/market", label: "market", icon: TrendUpIcon, weight: "bold" },
  { to: "/clips", label: "clips", icon: UsersThreeIcon },
  { to: "/trends", label: "trends", icon: FireIcon },
  { to: "/scan", label: "scan", icon: MagnifyingGlassIcon },
  { to: "/picked", label: "picked", icon: BookmarkSimpleIcon },
  { to: "/dubs", label: "dubs", icon: MicrophoneIcon },
  { to: "/optimize", label: "optimize", icon: SparkleIcon },
  { to: "/downloads", label: "downloads", icon: CloudArrowDownIcon },
  { to: "/jobs", label: "jobs", icon: ListChecksIcon },
];

function Item({ to, label, icon: Icon, weight = "regular", title, children }: { to: string; label: string; icon: Icon; weight?: "regular" | "bold"; title?: string; children?: ReactNode }) {
  const { pathname } = useLocation();
  const on = pathname === to || pathname.startsWith(`${to}/`);
  return (
    <Link
      to={to}
      title={title}
      aria-current={on ? "page" : undefined}
      className={cn(
        "relative flex h-[60px] w-[68px] shrink-0 flex-col items-center justify-center gap-[5px] rounded-xl text-center text-xs leading-[14px] font-medium transition-colors focus-visible:-outline-offset-2",
        on ? "text-white" : "text-ink-3 hover:bg-white/5 hover:text-white",
      )}
    >
      <Icon weight={weight} className="size-6" />
      <span className="line-clamp-2 max-w-full">{label}</span>
      {children}
    </Link>
  );
}

/** How many picked videos wait for the Content project, on the bookmark. */
function PickedCount() {
  const api = useApi();
  const { data } = useQuery({
    queryKey: ["picked", "counts"],
    queryFn: () => api!.picked("waiting"),
    enabled: !!api,
    refetchInterval: 60_000,
  });
  const n = data?.counts.waiting ?? 0;
  if (!n) return null;
  return (
    <b className="absolute top-[5px] left-[39px] h-[18px] min-w-[18px] rounded-full bg-ink px-[5px] text-center text-xs leading-[18px] font-semibold text-on-primary">
      {n > 99 ? "99+" : n}
      <span className="sr-only"> {t.nav.waiting}</span>
    </b>
  );
}

/** The menu: a column on the left, icon over name. The page keeps everything to its right. */
export function AppMenu() {
  const { info } = useEngine();
  const { result } = useUpdater();
  const engineDown = info.status === "error";
  return (
    <nav aria-label={t.nav.label} className="relative z-3 flex min-h-0 flex-col items-center gap-1 overflow-y-auto pt-4 pb-3 [scrollbar-width:none]">
      <Link to="/market" aria-label={t.appName} title={t.appName} className="mb-3.5 grid size-10 shrink-0 place-items-center rounded-xl text-white">
        <PaperPlaneTiltIcon weight="fill" className="size-[30px]" />
      </Link>
      {NAV.map(({ to, label, icon, weight }) => (
        <Item key={to} to={to} label={t.nav[label]} icon={icon} weight={weight}>
          {to === "/picked" && <PickedCount />}
        </Item>
      ))}
      <span className="flex-1" />
      {result?.version && <Item to="/settings?tab=app" label={t.nav.update} title={t.update.available(result.version)} icon={DownloadSimpleIcon} weight="bold" />}
      <Item
        to="/settings"
        label={t.nav.settings}
        icon={GearSixIcon}
        title={engineDown ? `${t.engine.error}${info.error ? `: ${t.native(info.error)}` : ""}` : undefined}
      >
        {engineDown && (
          <span className="absolute top-[9px] left-[42px] size-2.5 rounded-full bg-danger ring-2 ring-ground">
            <span className="sr-only">{t.engine.error}</span>
          </span>
        )}
      </Item>
    </nav>
  );
}
