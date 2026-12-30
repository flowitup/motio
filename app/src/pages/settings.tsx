import { ArrowCounterClockwiseIcon, ArrowsClockwiseIcon, CheckIcon, CircleNotchIcon, CopyIcon, DownloadSimpleIcon, PlugsIcon, SignOutIcon, WarningIcon } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useLocation, useSearchParams } from "react-router";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Choice, Pills, Row } from "@/components/form";
import { ExternalA } from "@/components/external-link";
import { HeadRow, HeadTabs, Notice, PageHead } from "@/components/page";
import { SaveBar } from "@/components/save-bar";
import { Section } from "@/components/section";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { Switch } from "@/components/ui/switch";
import { useUnsavedGuard } from "@/hooks/use-unsaved-guard";
import { useApi, type Api, type DriveSignIn, type Settings } from "@/lib/api";
import { inTauri, openExternal, useEngine, type EngineConfig } from "@/lib/engine";
import { useUpdater } from "@/lib/updater";
import { cn } from "@/lib/utils";
import { LANGS, setLang, t, useLang, type Lang } from "@/i18n";

type Draft = Record<string, string | boolean>;

/** The tabs of the page, in order. Each one holds what a person looks for together; the technical options sit last. */
const TABS = ["general", "connector", "dub", "app", "advanced"] as const;
type TabId = (typeof TABS)[number];

/** Which tab a setting lives on (to mark a tab that holds unsaved changes). */
function tabOf(key: string): TabId {
  if (/^(REFRESH_EVERY_MIN|SOURCE_QUALITY|YOUTUBE_API_KEY|DRIVE_CLIENT_ID|DRIVE_CLIENT_SECRET)$/.test(key)) return "general";
  if (/^CONNECTOR_/.test(key)) return "connector";
  if (/^(ANTHROPIC_|LLM_MODEL|ELEVENLABS_|WHISPER_|ASR_)/.test(key)) return "dub";
  return "advanced";
}

const isOn = (v?: string) => ["1", "true", "yes", "on"].includes((v ?? "").toLowerCase());
const WIDE = "w-[300px] shrink-0"; // every box of the page has one width, so they line up
const toTop = () => document.querySelector("main")?.scrollTo(0, 0);

/** The controls every tab shares: they read and write the one draft of the page. */
function useKit(s: Settings, draft: Draft, setDraft: (f: (d: Draft) => Draft) => void) {
  const val = (k: string) => (k in draft ? String(draft[k]) : (s[k]?.value ?? ""));
  const bool = (k: string) => (k in draft ? draft[k] === true : isOn(s[k]?.value));
  const set = (k: string, v: string | boolean) => setDraft((d) => ({ ...d, [k]: v }));
  const text = (k: string, placeholder?: string) => <Input value={val(k)} placeholder={placeholder} spellCheck={false} onChange={(e) => set(k, e.target.value)} className={WIDE} />;
  // A saved key only shows its last characters. Typing replaces it; an emptied box removes it.
  const secret = (k: string, empty = t.settings.keyEmpty) => (
    <Input
      type="password"
      autoComplete="new-password"
      value={k in draft ? String(draft[k]) : ""}
      placeholder={draft[k] === "" && s[k]?.value ? t.settings.keyRemoved : s[k]?.value || empty}
      onChange={(e) => set(k, e.target.value)}
      className={WIDE}
    />
  );
  const keyState = (k: string) => <State on={!!s[k]?.value}>{t.settings.keyState(!!s[k]?.value)}</State>;
  /** What a setting is for; one that comes from the .env file says so. */
  const hint = (k: string, about?: ReactNode) =>
    s[k]?.source === "env" ? (
      <>
        {about} <span className="text-ink-2">{t.settings.fromEnv}</span>
      </>
    ) : (
      about
    );
  return { val, bool, set, text, secret, keyState, hint };
}
type Kit = ReturnType<typeof useKit>;

const DRIVE_STEPS = "https://github.com/flowitup/motio/blob/master/docs/GOOGLE_DRIVE.md";

/** A small readout at the right of a service's title: is it set up? */
function State({ on, children }: { on: boolean; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span aria-hidden className={cn("size-2 rounded-full", on ? "bg-rise" : "border border-ink-3")} />
      {children}
    </span>
  );
}

const Problem = ({ children }: { children: ReactNode }) => (
  <p role="alert" className="border-t border-line py-3 text-[13px] text-danger">
    {children}
  </p>
);

/** The language also rebuilds every screen, so unsaved settings would be lost: ask first. */
function LanguageRow({ unsaved }: { unsaved: number }) {
  const lang = useLang();
  const [next, setNext] = useState<Lang | null>(null);
  return (
    <>
      <Row label={t.settings.language}>
        <Pills value={lang} onChange={(v) => (unsaved ? setNext(v) : setLang(v))} options={LANGS} label={t.settings.language} />
      </Row>
      <ConfirmDialog
        open={next !== null}
        onOpenChange={(o) => !o && setNext(null)}
        title={t.confirm.langTitle}
        description={t.confirm.langBody(unsaved)}
        confirmLabel={t.confirm.langSwitch}
        destructive={false}
        onConfirm={() => next && setLang(next)}
      />
    </>
  );
}

/** How often the followed accounts are checked, in minutes; 0 = by hand. A value set elsewhere joins the list. */
const EVERY = [0, 15, 30, 60, 180, 360, 720, 1440];

function gigabytes(n?: string) {
  const v = Number(n);
  return Number.isFinite(v) ? `${(v / 1e9).toLocaleString(undefined, { maximumFractionDigits: v > 1e12 ? 0 : 1 })} GB` : "";
}

/** Google Drive: the owner's own OAuth client, then Google's device sign-in (a code typed at google.com/device). */
function Drive({ api, kit, dirty }: { api: Api; kit: Kit; dirty: boolean }) {
  const { text, secret, hint } = kit;
  const qc = useQueryClient();
  const st = useQuery({ queryKey: ["drive"], queryFn: () => api.drive() });
  const d = st.data;
  const [code, setCode] = useState<DriveSignIn | null>(null);
  const [outcome, setOutcome] = useState<"denied" | "expired" | null>(null);
  const start = useMutation({
    mutationFn: () => api.driveSignIn(),
    onSuccess: (c) => {
      setOutcome(null);
      setCode(c);
    },
  });
  const signOut = useMutation({ mutationFn: () => api.driveSignOut(), onSuccess: (s) => qc.setQueryData(["drive"], s) });
  // While a code is shown, ask the engine every few seconds whether Google has the answer.
  useEffect(() => {
    if (!code) return;
    const id = setInterval(async () => {
      try {
        const { state } = await api.driveSignInCheck();
        if (state === "pending") return;
        setCode(null);
        if (state === "ok") qc.invalidateQueries({ queryKey: ["drive"] });
        else setOutcome(state);
      } catch {
        setCode(null);
        setOutcome("expired");
      }
    }, Math.max(code.interval, 3) * 1000);
    return () => clearInterval(id);
  }, [api, code, qc]);
  const free = d?.quota?.limit ? gigabytes(String(Number(d.quota.limit) - Number(d.quota.usage ?? 0))) : "";
  const ready = !dirty && !!d?.client;
  const linked = !!d?.signed_in && !d.error;
  const error = start.error?.message ?? signOut.error?.message ?? d?.error;

  // signed in: the account comes first; before that, it is the last of three steps
  const account = d?.signed_in ? (
    <Row label={d.email ?? t.settings.driveSignedIn} hint={[t.settings.driveHint, free && t.settings.driveSpace(free)].filter(Boolean).join(" ")}>
      <Button variant="secondary" size="sm" onClick={() => signOut.mutate()} disabled={signOut.isPending}>
        {signOut.isPending ? <CircleNotchIcon className="animate-spin" /> : <SignOutIcon weight="bold" />}
        {t.settings.driveSignOut}
      </Button>
    </Row>
  ) : code ? (
    <Row label={t.settings.driveCode} hint={t.settings.driveCodeHint}>
      <span role="status" className="flex shrink-0 items-center gap-3">
        <CircleNotchIcon aria-label={t.settings.driveWaiting} className="size-4 animate-spin text-ink-3" />
        <code className="rounded-[10px] bg-fill px-3.5 font-sans text-lg leading-10 font-semibold tracking-[0.12em] select-text">{code.code}</code>
        <Button onClick={() => openExternal(code.url)}>{code.url.replace(/^https:\/\/(www\.)?/, "")}</Button>
      </span>
    </Row>
  ) : (
    <Row label={t.settings.driveAccount} hint={outcome === "denied" ? t.settings.driveDenied : outcome === "expired" ? t.settings.driveExpired : ready ? t.settings.driveHint : t.settings.driveSaveFirst}>
      <Button variant={ready ? "default" : "secondary"} onClick={() => start.mutate()} disabled={!ready || start.isPending}>
        {start.isPending && <CircleNotchIcon className="animate-spin" />}
        {t.settings.driveSignIn}
      </Button>
    </Row>
  );
  const driveSteps = (
    <>
      {t.settings.driveClientHint}{" "}
      <ExternalA href={DRIVE_STEPS} className="font-medium text-ink-2 underline decoration-ink-3 underline-offset-4 hover:text-white">
        {t.settings.driveSteps}
      </ExternalA>
    </>
  );
  return (
    <Section id="drive" title={t.settings.drive} aside={<State on={linked}>{t.settings.driveState(linked)}</State>}>
      {d?.signed_in && account}
      <Row label={t.settings.driveClientId} hint={hint("DRIVE_CLIENT_ID", driveSteps)}>
        {text("DRIVE_CLIENT_ID", "….apps.googleusercontent.com")}
      </Row>
      <Row label={t.settings.driveClientSecret} hint={hint("DRIVE_CLIENT_SECRET")}>
        {secret("DRIVE_CLIENT_SECRET")}
      </Row>
      {!d?.signed_in && account}
      {error && <Problem>{error}</Problem>}
    </Section>
  );
}

function General({ api, kit, unsaved }: { api: Api | null; kit: Kit | null; unsaved: number }) {
  const every = Number(kit?.val("REFRESH_EVERY_MIN") || 0);
  return (
    <>
      <Section id="general">
        <LanguageRow unsaved={unsaved} />
        {kit && (
          <>
            <Row label={t.settings.sourceQuality} hint={kit.hint("SOURCE_QUALITY", t.settings.sourceQualityHint)}>
              <Pills
                value={kit.val("SOURCE_QUALITY") || "1080"}
                onChange={(v) => kit.set("SOURCE_QUALITY", v)}
                options={["720", "1080", "1440"].map((q): [string, string] => [q, `${q}p`])}
                label={t.settings.sourceQuality}
              />
            </Row>
            <Row label={t.settings.refreshEvery} hint={kit.hint("REFRESH_EVERY_MIN", t.settings.refreshHint)}>
              <Choice
                value={String(every)}
                onChange={(v) => kit.set("REFRESH_EVERY_MIN", v)}
                options={[...new Set([...EVERY, every])].sort((a, b) => a - b).map((n): [string, string] => [String(n), t.settings.every(n)])}
                className="w-[200px] shrink-0"
              />
            </Row>
          </>
        )}
      </Section>
      {api && kit && (
        <>
          <Drive api={api} kit={kit} dirty={unsaved > 0} />
          <Section id="youtube-api" title={t.settings.youtubeKey} aside={kit.keyState("YOUTUBE_API_KEY")}>
            <Row label={t.settings.youtubeKeyLabel} hint={kit.hint("YOUTUBE_API_KEY", t.settings.youtubeKeyHint)}>
              {kit.secret("YOUTUBE_API_KEY")}
            </Row>
          </Section>
        </>
      )}
    </>
  );
}

/** Connector for Claude: switch, server address, password, then the MCP address to paste in claude.ai and who is signed in. */
function Connector({ api, kit, dirty }: { api: Api; kit: Kit; dirty: boolean }) {
  const { text, secret, hint, bool, set } = kit;
  const qc = useQueryClient();
  const [copied, setCopied] = useState(false);
  const [asking, setAsking] = useState(false);
  const { data: st } = useQuery({ queryKey: ["connector"], queryFn: () => api.connector(), refetchInterval: 30_000 });
  const revoke = useMutation({
    mutationFn: () => api.connectorRevoke(),
    onSuccess: () => {
      setAsking(false);
      qc.invalidateQueries({ queryKey: ["connector"] });
    },
  });
  const ready = !!st?.enabled && !!st.mcp_url && st.password_set;
  const copy = async () => {
    if (!st?.mcp_url) return;
    await navigator.clipboard.writeText(st.mcp_url);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <>
      <Section id="connector" title={t.settings.connector} aside={<State on={ready}>{t.settings.connectorState(ready)}</State>}>
        <Row label={t.settings.connectorOn} hint={hint("CONNECTOR_ENABLED", t.settings.connectorOnHint)}>
          <Switch checked={bool("CONNECTOR_ENABLED")} onCheckedChange={(v) => set("CONNECTOR_ENABLED", v)} />
        </Row>
        <Row label={t.settings.connectorUrl} hint={hint("CONNECTOR_URL", t.settings.connectorUrlHint)}>
          {text("CONNECTOR_URL", "https://motio.example.com")}
        </Row>
        <Row label={t.settings.connectorPassword} hint={hint("CONNECTOR_PASSWORD", t.settings.connectorPasswordHint)}>
          {secret("CONNECTOR_PASSWORD", t.settings.passwordEmpty)}
        </Row>
      </Section>
      {bool("CONNECTOR_ENABLED") && (
        <Section id="connector-claude" title={t.settings.connectorClaude}>
          <Row label={t.settings.connectorAddress} hint={dirty || !ready ? t.settings.connectorSaveFirst : t.settings.connectorAddressHint}>
            {!dirty && ready && (
              <span className="flex shrink-0 gap-2">
                <Input readOnly value={st?.mcp_url ?? ""} onFocus={(e) => e.target.select()} className={WIDE} />
                <Button variant="secondary" onClick={copy} className="h-10">
                  {copied ? <CheckIcon weight="bold" /> : <CopyIcon weight="bold" />}
                  {copied ? t.settings.connectorCopied : t.settings.connectorCopy}
                </Button>
              </span>
            )}
          </Row>
          <Row label={t.settings.connectorSessions(st?.sessions ?? 0)}>
            <Button variant="secondary" size="sm" disabled={!st?.clients || revoke.isPending} onClick={() => setAsking(true)}>
              {revoke.isPending ? <CircleNotchIcon className="animate-spin" /> : <SignOutIcon weight="bold" />}
              {t.settings.connectorRevoke}
            </Button>
          </Row>
          {revoke.error && <Problem>{revoke.error.message}</Problem>}
        </Section>
      )}
      <ConfirmDialog
        open={asking}
        onOpenChange={setAsking}
        title={t.settings.connectorRevokeTitle}
        description={t.settings.connectorRevokeBody}
        confirmLabel={t.settings.connectorRevoke}
        onConfirm={() => revoke.mutate()}
      />
    </>
  );
}

/** The French dub's services: Claude translates, ElevenLabs reads, tinyasr (or Whisper) listens (motio/dub.py). */
function Dubbing({ api, kit }: { api: Api; kit: Kit }) {
  const { secret, hint, keyState, text, val, set } = kit;
  const listener = val("ASR_ENGINE").trim().toLowerCase() === "whisper" ? "whisper" : "tinyasr";
  const { data: h } = useQuery({ queryKey: ["health"], queryFn: () => api.health(), refetchInterval: 30_000 });
  return (
    <>
      <Section id="dub-claude" title={t.settings.dubClaude} aside={keyState("ANTHROPIC_API_KEY")}>
        <Row label={t.settings.dubClaudeKey} hint={hint("ANTHROPIC_API_KEY", t.settings.dubClaudeKeyHint)}>
          {secret("ANTHROPIC_API_KEY")}
        </Row>
        <Row label={t.settings.dubModel} hint={hint("LLM_MODEL")}>
          {text("LLM_MODEL", "claude-opus-5-6")}
        </Row>
      </Section>
      <Section id="dub-voice" title={t.settings.dubVoice} aside={keyState("ELEVENLABS_API_KEY")}>
        <Row label={t.settings.dubVoiceKey} hint={hint("ELEVENLABS_API_KEY", t.settings.dubVoiceKeyHint)}>
          {secret("ELEVENLABS_API_KEY")}
        </Row>
        <Row label={t.settings.dubVoiceId} hint={hint("ELEVENLABS_VOICE_ID", t.settings.dubVoiceIdHint)}>
          {text("ELEVENLABS_VOICE_ID")}
        </Row>
        <Row label={t.settings.dubVoiceModel} hint={hint("ELEVENLABS_MODEL", t.settings.dubVoiceModelHint)}>
          {text("ELEVENLABS_MODEL", "eleven_multilingual_v2")}
        </Row>
      </Section>
      <Section id="dub-whisper" title={t.settings.dubWhisper} aside={h?.dub?.listening}>
        <Row label={t.settings.dubListenEngine} hint={hint("ASR_ENGINE", t.settings.dubListenEngineHint)}>
          <Pills value={listener} onChange={(v) => set("ASR_ENGINE", v)} options={[["tinyasr", "tinyasr"], ["whisper", "Whisper"]] as [string, string][]} label={t.settings.dubListenEngine} />
        </Row>
        {listener === "tinyasr" ? (
          <Row label={t.settings.dubListenLanguage} hint={hint("ASR_LANGUAGE", t.settings.dubListenLanguageHint)}>
            {text("ASR_LANGUAGE", t.settings.dubListenAuto)}
          </Row>
        ) : (
          <Row label={t.settings.dubWhisperModel} hint={hint("WHISPER_MODEL", t.settings.dubWhisperHint)}>
            {text("WHISPER_MODEL", h?.dub?.whisper)}
          </Row>
        )}
      </Section>
    </>
  );
}

/** Which engine the app talks to. It must work while the engine does not. */
function EngineSection() {
  const { info, getConfig, setConfig, restart } = useEngine();
  const [now, setNow] = useState<EngineConfig | null>(null);
  const [cfg, setCfg] = useState<EngineConfig | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    getConfig().then((c) => {
      setNow(c);
      setCfg(c);
    });
  }, [getConfig]);
  if (!cfg || !now) return null;
  const changed = cfg.mode !== now.mode || (cfg.mode === "remote" && (cfg.url !== now.url || cfg.token !== now.token));
  const run = async (f: () => Promise<void>) => {
    setBusy(true);
    try {
      await f();
    } finally {
      setBusy(false);
    }
  };
  const starting = info.status === "starting" || busy;
  return (
    <Section id="engine" title={t.settings.engine}>
      <Row label={t.settings.engineMode} hint={cfg.mode === "remote" ? t.settings.engineRemoteHint : undefined}>
        <Pills
          value={cfg.mode}
          onChange={(mode) => setCfg({ ...cfg, mode })}
          options={[
            ["local", t.settings.engineLocal],
            ["remote", t.settings.engineRemote],
          ]}
          label={t.settings.engineMode}
          disabled={!inTauri}
        />
      </Row>
      {cfg.mode === "remote" && (
        <>
          <Row label={t.settings.engineUrl}>
            <Input value={cfg.url} placeholder="http://100.x.y.z:8765" spellCheck={false} disabled={!inTauri} onChange={(e) => setCfg({ ...cfg, url: e.target.value })} className={WIDE} />
          </Row>
          <Row label={t.settings.engineToken}>
            <Input type="password" autoComplete="new-password" value={cfg.token} disabled={!inTauri} onChange={(e) => setCfg({ ...cfg, token: e.target.value })} className={WIDE} />
          </Row>
        </>
      )}
      <Row
        label={info.status === "ready" ? t.engine.ready : info.status === "starting" ? t.engine.starting : t.engine.error}
        hint={info.status === "ready" ? info.url : info.error && <span className="text-danger">{t.native(info.error)}</span>}
      >
        {changed ? (
          <Button onClick={() => run(async () => (await setConfig(cfg), setNow(cfg)))} disabled={busy}>
            {busy && <CircleNotchIcon className="animate-spin" />}
            {t.settings.applyEngine}
          </Button>
        ) : (
          info.mode === "local" &&
          inTauri && (
            <Button variant="secondary" size="sm" onClick={() => run(restart)} disabled={busy}>
              {starting ? <CircleNotchIcon className="animate-spin" /> : <ArrowCounterClockwiseIcon weight="bold" />}
              {t.settings.restartEngine}
            </Button>
          )
        )}
      </Row>
    </Section>
  );
}

function UpdateSection() {
  const u = useUpdater();
  if (!inTauri) return null;
  const busy = u.checking || u.progress != null;
  const r = u.result;
  return (
    <Section id="update" title={t.update.title}>
      <Row label={`${t.appName} ${u.current}`} hint={r && !r.version && !u.checking ? t.update.upToDate : undefined}>
        <Button variant="secondary" size="sm" onClick={u.check} disabled={busy}>
          {u.checking ? <CircleNotchIcon className="animate-spin" /> : <ArrowsClockwiseIcon weight="bold" />}
          {t.update.check}
        </Button>
      </Row>
      {r?.version && (
        <>
          <Row label={t.update.available(r.version)} hint={t.update.restartHint}>
            <Button onClick={u.install} disabled={busy}>
              {u.progress != null ? <CircleNotchIcon className="animate-spin" /> : <DownloadSimpleIcon weight="bold" />}
              {u.progress != null ? `${t.update.downloading} ${u.progress > 0 ? `${u.progress}%` : ""}` : t.update.install}
            </Button>
          </Row>
          {u.progress != null && <Progress value={u.progress} className="mb-4" />}
          {(r.notes || r.url) && (
            <div className="border-t border-line py-3">
              {r.notes && <pre className="max-h-48 overflow-y-auto font-sans text-[13px] leading-5 whitespace-pre-wrap text-ink-2">{r.notes}</pre>}
              {r.url && (
                <Button variant="link" size="text" className="mt-2 text-[13px] font-medium" onClick={() => openExternal(r.url!)}>
                  {t.update.releasePage}
                </Button>
              )}
            </div>
          )}
        </>
      )}
      {u.error && <Problem>{t.native(u.error)}</Problem>}
    </Section>
  );
}

function bytes(n: number) {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (n >= 1000 && i < units.length - 1) {
    n /= 1000;
    i++;
  }
  return `${n >= 100 || i === 0 ? Math.round(n) : n.toFixed(1)} ${units[i]}`;
}

/** What the engine found on its computer. What is missing shows without opening it. */
function HealthSection({ api }: { api: Api }) {
  const { data: h, error } = useQuery({ queryKey: ["health"], queryFn: () => api.health(), refetchInterval: 30_000 });
  if (error) return <Notice tone="danger">{error.message}</Notice>;
  if (!h) return null;
  const rows: [string, ReactNode][] = [
    [t.settings.version, h.version],
    [t.settings.platform, `${h.platform.system} ${h.platform.machine} · Python ${h.platform.python}`],
    ["FFmpeg", h.ffmpeg ?? <span className="text-danger">{t.settings.notFound}</span>],
    [t.settings.jsRuntime, h.js_runtime ?? <span className="text-danger">{t.settings.jsRuntimeMissing}</span>],
    [t.settings.dataDir, h.data_dir],
    [t.settings.disk, h.disk ? t.settings.diskFree(bytes(h.disk.free), bytes(h.disk.total)) : "—"],
  ];
  const missing = [!h.ffmpeg && "FFmpeg", !h.js_runtime && "JavaScript"].filter(Boolean).join(", ");
  return (
    <Section
      id="health"
      title={t.settings.health}
      collapsible
      defaultOpen={false}
      aside={missing ? <span className="text-danger">{t.settings.missing(missing)}</span> : `${t.settings.version} ${h.version}`}
      bodyClassName="py-3.5"
    >
      <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-6 gap-y-2 text-[13.5px]">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-ink-3">{k}</dt>
            <dd className="break-all select-text">{v}</dd>
          </div>
        ))}
      </dl>
    </Section>
  );
}

const TOOLS = ["ffmpeg", "ffprobe", "js_runtime", "chrome", "whisper", "separation", "gpu"] as const;

/**
 * Tools: is everything a dub and a download need on the engine's machine, and the models on disk (owner, 2026-12-29,
 * from Poiiky). Check again reads it afresh; Download models now fetches Whisper and the separation model ahead of time.
 */
function ToolsSection({ api }: { api: Api }) {
  const qc = useQueryClient();
  const tools = useQuery({
    queryKey: ["tools"],
    queryFn: () => api.tools(),
    refetchInterval: (q) => (q.state.data?.download.status === "running" ? 3_000 : false),
  });
  const models = useMutation({ mutationFn: () => api.downloadModels(), onSettled: () => qc.invalidateQueries({ queryKey: ["tools"] }) });
  const d = tools.data;
  const said = (name: (typeof TOOLS)[number]) => {
    const x = d![name];
    if (name === "gpu") return x.ok ? x.name || x.kind : x.kind ? t.tools.gpuUnused(x.name || x.kind, x.problem ?? "") : t.tools.noGpu;
    const on = name === "whisper" && x.device ? t.tools.runsOn(x.device, x.compute_type ?? null) : null;
    if (!x.ok) return [name === "whisper" || name === "separation" ? t.tools.notDownloaded : t.tools.missing, on].filter(Boolean).join(" · ");
    const model = name === "whisper" && x.engine ? `${x.engine}: ${x.model}` : x.model;
    return [x.version?.split(" Copyright")[0] || model || x.name || t.tools.ok, on, x.size_mb ? `${x.size_mb} MB` : null, x.path].filter(Boolean).join(" · ");
  };
  const missing = d ? TOOLS.filter((n) => n !== "gpu" && !d[n].ok).map((n) => t.tools.names[n]).join(", ") : "";
  const busy = d?.download.status === "running" || models.isPending;
  return (
    <Section id="tools" title={t.tools.title} aside={d && (missing ? <span className="text-danger">{t.settings.missing(missing)}</span> : t.tools.ok)} bodyClassName="py-3.5">
      <p className="pb-3 text-[13px] text-ink-3">{t.tools.hint}</p>
      {tools.error && <Notice tone="danger">{tools.error.message}</Notice>}
      {d && (
        <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-6 gap-y-2 text-[13.5px]">
          {TOOLS.map((n) => (
            <div key={n} className="contents">
              <dt className="flex items-center gap-2 text-ink-3">
                {n === "gpu" && d.gpu.kind && !d.gpu.ok ? <WarningIcon weight="bold" className="size-3.5 text-ink-3" /> : n === "gpu" || d[n].ok ? <CheckIcon weight="bold" className={cn("size-3.5", d[n].ok ? "text-rise" : "text-ink-3")} /> : <WarningIcon weight="bold" className="size-3.5 text-danger" />}
                {t.tools.names[n]}
              </dt>
              <dd className={cn("break-all select-text", !d[n].ok && n !== "gpu" && "text-danger")}>{said(n)}</dd>
            </div>
          ))}
        </dl>
      )}
      <div className="flex flex-wrap items-center gap-2 pt-4">
        <Button size="sm" variant="secondary" onClick={() => tools.refetch()} disabled={tools.isFetching}>
          {tools.isFetching ? <CircleNotchIcon className="animate-spin" /> : <ArrowsClockwiseIcon />}
          {t.tools.check}
        </Button>
        {d && (!d.whisper.ok || !d.separation.ok) && (
          <Button size="sm" variant="secondary" onClick={() => models.mutate()} disabled={busy}>
            {busy ? <CircleNotchIcon className="animate-spin" /> : <DownloadSimpleIcon />}
            {t.tools.models}
          </Button>
        )}
        <span className="text-[12.5px] text-ink-3">
          {d?.download.status === "running" ? d.download.message ?? t.tools.downloading("") : d?.download.status === "done" ? t.tools.downloaded : d && (!d.whisper.ok || !d.separation.ok) ? t.tools.modelsHint : null}
        </span>
      </div>
      {(models.error || d?.download.error) && (
        <div className="pt-3">
          <Notice tone="danger">{models.error?.message ?? d?.download.error}</Notice>
        </div>
      )}
    </Section>
  );
}

/** A path in the style of the engine's computer (the app's own OS is the best guess for a local engine). */
const cookieExample = () => (navigator.userAgent.includes("Windows") ? "C:\\Motio\\cookies.txt" : "/Users/me/cookies.txt");

function Advanced({ kit }: { kit: Kit }) {
  const { val, set, text, hint } = kit;
  return (
    <Section id="sources">
      <Row label={t.settings.cookies} hint={hint("YTDLP_COOKIES_FROM_BROWSER", t.settings.cookiesHint)}>
        <Choice
          value={val("YTDLP_COOKIES_FROM_BROWSER") || "none"}
          onChange={(v) => set("YTDLP_COOKIES_FROM_BROWSER", v === "none" ? "" : v)}
          options={[
            ["none", t.settings.cookiesNone],
            ["chrome", "Chrome"],
            ["safari", "Safari"],
            ["firefox", "Firefox"],
            ["edge", "Edge"],
            ["brave", "Brave"],
          ]}
          className={WIDE}
        />
      </Row>
      <Row label={t.settings.cookiesFile} hint={hint("YTDLP_COOKIES_FILE", t.settings.cookiesFileHint)}>
        {text("YTDLP_COOKIES_FILE", cookieExample())}
      </Row>
    </Section>
  );
}

/** Most settings live in the engine: while it does not answer, say so, with the way to its own settings. */
function EngineOff({ onOpen }: { onOpen: () => void }) {
  const { info } = useEngine();
  if (info.status === "starting")
    return (
      <Notice icon={<CircleNotchIcon className="size-[18px] animate-spin" />}>
        <span role="status">{t.engine.starting}</span>
      </Notice>
    );
  return (
    <Notice
      icon={<PlugsIcon className="size-5" />}
      action={
        <Button variant="secondary" size="sm" onClick={onOpen}>
          {t.settings.engineOpen}
        </Button>
      }
    >
      {t.settings.engineOff}
    </Notice>
  );
}

export default function SettingsPage() {
  const api = useApi();
  const qc = useQueryClient();
  const { data: s, error } = useQuery({ queryKey: ["settings"], queryFn: () => api!.settings(), enabled: !!api });
  const [draft, setDraft] = useState<Draft>({});
  const [saved, setSaved] = useState(false);
  // The tab lives in state, not in the address: the unsaved-changes guard blocks any address change. `?tab=` only opens one.
  const [params] = useSearchParams();
  const { hash, key } = useLocation();
  const asked = TABS.find((x) => x === params.get("tab"));
  const [tab, setTab] = useState<TabId>(asked ?? "general");
  useEffect(() => {
    if (asked) setTab(asked); // a link to another tab while the page is open
  }, [asked, key]);
  const pick = (id: TabId) => {
    setTab(id);
    toTop();
  };
  // A link to one block (#youtube-api): go to it once it is there, ready to be filled in.
  const went = useRef("");
  useEffect(() => {
    const box = hash && went.current !== key ? document.getElementById(hash.slice(1)) : null;
    if (!box) return;
    went.current = key;
    box.scrollIntoView();
    box.querySelector<HTMLElement>("input")?.focus({ preventScroll: true });
  });

  // What really differs from the saved value: typing a value and typing it back is not a change.
  const original = (k: string): string | boolean => (typeof draft[k] === "boolean" ? isOn(s?.[k]?.value) : (s?.[k]?.value ?? ""));
  const changed = Object.keys(draft).filter((k) => (s?.[k]?.secret ? draft[k] !== "" || !!s[k].value : draft[k] !== original(k)));
  const dirty = changed.length > 0;
  const guard = useUnsavedGuard(dirty);
  const kit = useKit(s ?? {}, draft, setDraft);

  const save = useMutation({
    mutationFn: () => api!.saveSettings(Object.fromEntries(changed.map((k) => [k, draft[k]]))),
    onSuccess: (next: Settings) => {
      qc.setQueryData(["settings"], next);
      for (const k of ["health", "drive", "connector"]) qc.invalidateQueries({ queryKey: [k] });
      setDraft({});
      setSaved(true);
      setTimeout(() => setSaved(false), 2500);
    },
  });
  const discard = () => {
    save.reset();
    setDraft({});
  };

  const withChanges = new Set(changed.map(tabOf));
  const ready = !!api && !!s;
  return (
    <>
      <PageHead>
        <HeadRow>
          <HeadTabs
            tabs={TABS.map((id) => ({ id, label: t.settings.tabs[id], dot: withChanges.has(id) ? t.settings.tabUnsaved : undefined }))}
            value={tab}
            onChange={pick}
            label={t.settings.sections}
          />
        </HeadRow>
        <HeadRow>
          <p className="min-w-0 truncate text-[13.5px] leading-[34px] text-[#B4B7C2]">{t.settings.tabHints[tab]}</p>
        </HeadRow>
      </PageHead>
      <div className="max-w-[900px] px-4 pb-16 min-[1140px]:pl-5">
        <div role="tabpanel" aria-label={t.settings.tabs[tab]} className="grid gap-6">
          {tab === "general" && <General api={api} kit={ready ? kit : null} unsaved={changed.length} />}
          {tab === "connector" && ready && <Connector api={api} kit={kit} dirty={dirty} />}
          {tab === "dub" && ready && <Dubbing api={api} kit={kit} />}
          {tab === "app" && (
            <>
              <EngineSection />
              <UpdateSection />
              {api && <ToolsSection api={api} />}
              {api && <HealthSection api={api} />}
            </>
          )}
          {tab === "advanced" && ready && <Advanced kit={kit} />}
          {tab !== "app" && !api && <EngineOff onOpen={() => pick("app")} />}
          {error && (
            <Notice tone="danger" icon={<WarningIcon weight="bold" className="size-[18px]" />}>
              {error.message}
            </Notice>
          )}
        </div>
        <SaveBar n={changed.length} pending={save.isPending} error={save.error?.message} saved={saved} onSave={() => save.mutate()} onDiscard={discard} />
      </div>
      {guard}
    </>
  );
}
