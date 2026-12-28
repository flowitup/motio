import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Download, Loader2, LogOut, RefreshCw, RotateCcw } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useSearchParams } from "react-router";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Choice, Field } from "@/components/form";
import { Section } from "@/components/section";
import { PageTitle, Segmented, TopBar } from "@/components/studio";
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
import { setTheme, THEMES, useTheme, type Theme, FONTS, setFont, useFont, type Font } from "@/lib/theme";

type Draft = Record<string, string | boolean>;

/** The language also rebuilds every screen, so unsaved settings would be lost: ask first. */
function LanguageField({ unsaved }: { unsaved: number }) {
  const lang = useLang();
  const [next, setNext] = useState<Lang | null>(null);
  return (
    <>
      <Field label={t.settings.language} hint={t.settings.languageHint}>
        <Choice value={lang} onChange={(v) => (unsaved ? setNext(v as Lang) : setLang(v as Lang))} options={LANGS} className="w-48" />
      </Field>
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

/** The look of the app: switches at once, nothing is reloaded. */
function ThemeField() {
  const theme = useTheme();
  return (
    <Field label={t.settings.themeLabel} hint={t.settings.themeHints[theme]}>
      <Choice value={theme} onChange={(v) => setTheme(v as Theme)} options={THEMES.map((k) => [k, t.settings.themes[k]] as [string, string])} className="w-56" />
    </Field>
  );
}

function FontField() {
  const font = useFont();
  return (
    <Field label={t.settings.font} hint={t.settings.fontHints[font]}>
      <Choice value={font} onChange={(v) => setFont(v as Font)} options={FONTS.map((k) => [k, t.settings.fonts[k]] as [string, string])} className="w-56" />
    </Field>
  );
}

function EngineCard() {
  const { info, getConfig, setConfig, restart } = useEngine();
  const [cfg, setCfg] = useState<EngineConfig | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    getConfig().then(setCfg);
  }, [getConfig]);
  if (!cfg) return null;

  const apply = async () => {
    setBusy(true);
    try {
      await setConfig(cfg);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Section id="engine" title={t.settings.engine} bodyClassName="grid gap-4">
        <Field label={t.settings.engineMode}>
          <Choice
            value={cfg.mode}
            onChange={(mode) => setCfg({ ...cfg, mode: mode as EngineConfig["mode"] })}
            options={[
              ["local", t.engine.local],
              ["remote", t.engine.remote],
            ]}
          />
        </Field>
        {cfg.mode === "remote" && (
          <>
            <Field label={t.settings.engineUrl}>
              <Input
                value={cfg.url}
                placeholder="http://100.x.y.z:8765"
                onChange={(e) => setCfg({ ...cfg, url: e.target.value })}
              />
            </Field>
            <Field label={t.settings.engineToken}>
              <Input type="password" value={cfg.token} onChange={(e) => setCfg({ ...cfg, token: e.target.value })} />
            </Field>
            <p className="text-xs text-muted-foreground">{t.settings.engineRemoteHint}</p>
          </>
        )}
        <div className="flex items-center gap-2">
          <Button onClick={apply} disabled={busy || !inTauri}>
            {busy && <Loader2 className="animate-spin" />}
            {t.settings.applyEngine}
          </Button>
          {info.mode === "local" && inTauri && (
            <Button variant="outline" onClick={restart}>
              <RotateCcw />
              {t.engine.retry}
            </Button>
          )}
          <span role="status" className="text-sm text-muted-foreground">
            {info.status === "ready"
              ? `${t.engine.ready} · ${info.url}`
              : info.error
                ? t.native(info.error)
                : t.engine.starting}
          </span>
        </div>
    </Section>
  );
}

function UpdateCard() {
  const u = useUpdater();
  if (!inTauri) return null;

  const busy = u.checking || u.progress != null;
  const r = u.result;

  return (
    <Section id="update" title={t.update.title} bodyClassName="grid gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-sm">
            {t.update.current} <span className="font-medium">{u.current}</span>
          </span>
          <Button variant="outline" onClick={u.check} disabled={busy}>
            {u.checking ? <Loader2 className="animate-spin" /> : <RefreshCw />}
            {t.update.check}
          </Button>
          {r && !r.version && !u.checking && <span className="text-sm text-muted-foreground">{t.update.upToDate}</span>}
        </div>

        {r?.version && (
          <div className="grid gap-3 rounded-lg border p-3">
            <div className="flex items-center justify-between gap-3">
              <span className="font-medium">{t.update.available(r.version)}</span>
              {r.url && (
                <Button variant="link" size="sm" onClick={() => openExternal(r.url!)}>
                  {t.update.releasePage}
                </Button>
              )}
            </div>
            {r.notes && (
              <pre className="max-h-48 overflow-y-auto font-sans text-xs whitespace-pre-wrap text-muted-foreground">
                {r.notes}
              </pre>
            )}
            {u.progress != null ? (
              <div className="grid gap-1.5">
                <span className="text-sm text-muted-foreground">
                  {t.update.downloading} {u.progress > 0 && `${u.progress}%`}
                </span>
                <Progress value={u.progress} />
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-3">
                <Button onClick={u.install} disabled={busy}>
                  <Download />
                  {t.update.install}
                </Button>
                <span className="text-xs text-muted-foreground">{t.update.restartHint}</span>
              </div>
            )}
          </div>
        )}

        {u.error && <p role="alert" className="text-sm text-destructive">{t.native(u.error)}</p>}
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

function HealthCard({ api }: { api: Api }) {
  const { data: h, error } = useQuery({ queryKey: ["health"], queryFn: () => api.health(), refetchInterval: 30_000 });
  if (error) return <p role="alert" className="text-sm text-destructive">{error.message}</p>;
  if (!h) return null;
  const rows: [string, ReactNode][] = [
    [t.settings.version, h.version],
    [t.settings.platform, `${h.platform.system} ${h.platform.machine} · Python ${h.platform.python}`],
    ["ffmpeg", h.ffmpeg ?? <span className="text-destructive">{t.settings.notFound}</span>],
    [t.settings.jsRuntime, h.js_runtime ?? <span className="text-destructive">{t.settings.jsRuntimeMissing}</span>],
    ["data", h.data_dir],
    [t.settings.disk, h.disk ? t.settings.diskFree(bytes(h.disk.free), bytes(h.disk.total)) : "—"],
  ];
  const missing = [!h.ffmpeg && "ffmpeg", !h.js_runtime && "JS"].filter(Boolean).join(", ");
  return (
    <Section id="health" title={t.settings.health} collapsible defaultOpen={false} aside={missing ? <span className="text-coral">{missing}</span> : `${t.settings.version} ${h.version}`}>
      <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-1.5 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted-foreground">{k}</dt>
            <dd className="break-all">{v}</dd>
          </div>
        ))}
      </dl>
    </Section>
  );
}

/** The tabs of the page, in order. Each one holds what a person looks for together; the technical options sit last. */
const TABS = ["general", "connector", "dub", "app", "advanced"] as const;
type TabId = (typeof TABS)[number];

/** Which tab a setting lives on (to mark a tab that holds unsaved changes). */
function tabOf(key: string): TabId {
  if (/^(REFRESH_EVERY_MIN|SOURCE_QUALITY|YOUTUBE_API_KEY|DRIVE_CLIENT_ID|DRIVE_CLIENT_SECRET)$/.test(key)) return "general";
  if (/^(SLACK_|CONNECTOR_)/.test(key)) return "connector";
  if (/^(ANTHROPIC_|LLM_MODEL|ELEVENLABS_|WHISPER_)/.test(key)) return "dub";
  return "advanced";
}

/** A small "set up / not set up" readout for the header of a service card. */
function KeyStatus({ on }: { on: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span aria-hidden className={on ? "size-2 rounded-full bg-mint" : "size-2 rounded-full border border-muted-foreground"} />
      {on ? t.settings.keyOn : t.settings.keyOff}
    </span>
  );
}

/** The controls every tab shares: they read and write the one draft of the page. */
function useKit(s: Settings, draft: Draft, setDraft: (f: (d: Draft) => Draft) => void) {
  const val = (k: string) => (k in draft ? String(draft[k]) : (s[k]?.value ?? ""));
  const bool = (k: string, dflt = false) =>
    k in draft ? draft[k] === true : val(k) === "" ? dflt : ["1", "true", "yes", "on"].includes(val(k).toLowerCase());
  const set = (k: string, v: string | boolean) => setDraft((d) => ({ ...d, [k]: v }));
  const text = (k: string, placeholder?: string) => (
    <Input value={val(k)} placeholder={placeholder} onChange={(e) => set(k, e.target.value)} />
  );
  // A number stays what the person types (even empty); empty means "the default", which the placeholder shows.
  const num = (k: string, placeholder: string, step?: string) => (
    <Input
      type="number"
      min={0}
      step={step}
      inputMode="decimal"
      className="w-32"
      value={val(k)}
      placeholder={placeholder}
      onChange={(e) => set(k, e.target.value)}
    />
  );
  const secret = (k: string) => (
    <Input
      type="password"
      value={k in draft ? String(draft[k]) : ""}
      placeholder={s[k]?.value || t.settings.keyEmpty}
      onChange={(e) => set(k, e.target.value)}
    />
  );
  const src = (k: string) =>
    s[k]?.source === "settings" ? t.settings.fromSettings : s[k]?.source === "env" ? t.settings.fromEnv : undefined;
  const saved = (k: string) => !!s[k]?.value;
  const switchRow = (k: string, label: string, hint?: string, dflt = false) => (
    <div className="grid content-start gap-1">
      <label className="flex items-center justify-between gap-4">
        <span className="text-[13px]">{label}</span>
        <Switch checked={bool(k, dflt)} onCheckedChange={(v) => set(k, v)} />
      </label>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
  return { val, bool, set, text, num, secret, src, saved, switchRow };
}
type Kit = ReturnType<typeof useKit>;

/** Two fields per row once the card itself is wide enough (the card is a container: half-width cards on a wide window stay readable). */
const GRID = "grid items-start gap-4 @md:grid-cols-2";

function gigabytes(n?: string) {
  const v = Number(n);
  return Number.isFinite(v) ? `${(v / 1e9).toLocaleString(undefined, { maximumFractionDigits: v > 1e12 ? 0 : 1 })} GB` : "";
}

/** Google Drive: the owner's own OAuth client, then Google's device sign-in (a code typed at google.com/device). */
function DriveCard({ api, kit, dirty }: { api: Api; kit: Kit; dirty: boolean }) {
  const { text, secret, src } = kit;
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
  return (
    <Section id="drive" title={t.settings.drive} aside={<KeyStatus on={!!d?.signed_in && !d.error} />} bodyClassName={GRID}>
      <p className="text-xs text-muted-foreground @md:col-span-2">{t.settings.driveHint}</p>
      <Field label={t.settings.driveClientId} hint={src("DRIVE_CLIENT_ID") ?? t.settings.driveClientHint}>
        {text("DRIVE_CLIENT_ID", "….apps.googleusercontent.com")}
      </Field>
      <Field label={t.settings.driveClientSecret} hint={src("DRIVE_CLIENT_SECRET")}>
        {secret("DRIVE_CLIENT_SECRET")}
      </Field>
      <div className="grid gap-3 @md:col-span-2">
        {d?.signed_in ? (
          <div className="flex flex-wrap items-center gap-3">
            <span role="status" className="flex items-center gap-1 text-sm">
              <Check className="size-4 text-mint" />
              {d.email ? t.settings.driveAccount(d.email) : t.settings.driveSignedIn}
              {free && <span className="text-muted-foreground"> · {t.settings.driveSpace(free)}</span>}
            </span>
            <Button variant="outline" size="sm" onClick={() => signOut.mutate()} disabled={signOut.isPending}>
              {signOut.isPending ? <Loader2 className="animate-spin" /> : <LogOut />}
              {t.settings.driveSignOut}
            </Button>
          </div>
        ) : dirty || !d?.client ? (
          <p className="text-xs text-muted-foreground">{t.settings.driveSaveFirst}</p>
        ) : code ? (
          <div className="grid gap-2 text-sm">
            <span>{t.settings.driveCode(code.url)}</span>
            <div className="flex flex-wrap items-center gap-3">
              <code className="rounded-md border px-3 py-1.5 font-mono text-lg tracking-widest">{code.code}</code>
              <Button variant="outline" size="sm" onClick={() => openExternal(code.url)}>
                {code.url.replace(/^https:\/\//, "")}
              </Button>
              <span className="flex items-center gap-1 text-muted-foreground">
                <Loader2 className="size-4 animate-spin" />
                {t.settings.driveWaiting}
              </span>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-3">
            <Button size="sm" onClick={() => start.mutate()} disabled={start.isPending}>
              {start.isPending && <Loader2 className="animate-spin" />}
              {t.settings.driveSignIn}
            </Button>
            {outcome && <span className="text-sm text-muted-foreground">{outcome === "denied" ? t.settings.driveDenied : t.settings.driveExpired}</span>}
          </div>
        )}
        {(start.error || signOut.error) && (
          <span role="alert" className="text-sm text-destructive">{(start.error ?? signOut.error)!.message}</span>
        )}
        {d?.error && <span role="alert" className="text-sm text-destructive">{d.error}</span>}
      </div>
    </Section>
  );
}

function GeneralTab({ api, kit, unsaved, dirty }: { api: Api; kit: Kit; unsaved: number; dirty: boolean }) {
  const { val, set, src, num, secret, saved } = kit;
  return (
    <>
      <Section id="general" title={t.settings.general} bodyClassName={GRID}>
        <LanguageField unsaved={unsaved} />
        <Field label={t.settings.sourceQuality} hint={src("SOURCE_QUALITY") ?? t.settings.sourceQualityHint}>
          <Choice
            value={val("SOURCE_QUALITY") || "1080"}
            onChange={(v) => set("SOURCE_QUALITY", v)}
            options={(["720", "1080", "1440"] as const).map((q): [string, string] => [q, `${q}p`])}
            className="w-40"
          />
        </Field>
        <Field label={t.settings.refreshEvery} hint={src("REFRESH_EVERY_MIN") ?? t.settings.refreshHint}>
          {num("REFRESH_EVERY_MIN", "0", "1")}
        </Field>
      </Section>
      <DriveCard api={api} kit={kit} dirty={dirty} />
      <Section id="youtube-api" title={t.settings.youtubeKey} aside={<KeyStatus on={saved("YOUTUBE_API_KEY")} />} bodyClassName="grid gap-4">
        <Field label={t.settings.youtubeKeyLabel} hint={src("YOUTUBE_API_KEY") ?? t.settings.youtubeKeyHint}>
          {secret("YOUTUBE_API_KEY")}
        </Field>
      </Section>
      <Section id="appearance" title={t.settings.theme} bodyClassName={GRID}>
        <ThemeField />
        <FontField />
      </Section>
    </>
  );
}

function ConnectorTab({ api, s, kit, dirty }: { api: Api; s: Settings; kit: Kit; dirty: boolean }) {
  const { secret, src, saved } = kit;
  const testSlack = useMutation({ mutationFn: () => api.testSlack() });
  return (
    <>
      <ConnectorCard api={api} kit={kit} dirty={dirty} />
      <Section id="slack" title={t.settings.slack} aside={<KeyStatus on={saved("SLACK_WEBHOOK_URL")} />} bodyClassName="grid gap-4">
        <Field label={t.settings.slackLink} hint={src("SLACK_WEBHOOK_URL") ?? t.settings.slackHint}>
          {secret("SLACK_WEBHOOK_URL")}
        </Field>
        <div className="flex flex-wrap items-center gap-3">
          <Button
            variant="outline"
            size="sm"
            onClick={() => testSlack.mutate()}
            disabled={dirty || !s.SLACK_WEBHOOK_URL?.value || testSlack.isPending}
          >
            {testSlack.isPending && <Loader2 className="animate-spin" />}
            {t.settings.slackTest}
          </Button>
          {dirty && <span className="text-xs text-muted-foreground">{t.settings.slackSaveFirst}</span>}
          <span role="status" className="contents">
            {testSlack.isSuccess && !dirty && (
              <span className="flex items-center gap-1 text-sm text-muted-foreground">
                <Check className="size-4" />
                {t.settings.slackSent}
              </span>
            )}
          </span>
          {testSlack.error && <span role="alert" className="text-sm text-destructive">{testSlack.error.message}</span>}
        </div>
      </Section>
    </>
  );
}

/** Connector for Claude: switch, server address, password, then the MCP address to paste in claude.ai and who is signed in. */
function ConnectorCard({ api, kit, dirty }: { api: Api; kit: Kit; dirty: boolean }) {
  const { text, secret, src, switchRow, bool } = kit;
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
    <Section id="connector" title={t.settings.connector} aside={<KeyStatus on={ready} />} bodyClassName={GRID}>
      <div className="@md:col-span-2">{switchRow("CONNECTOR_ENABLED", t.settings.connectorOn, t.settings.connectorOnHint)}</div>
      <Field label={t.settings.connectorUrl} hint={src("CONNECTOR_URL") ?? t.settings.connectorUrlHint}>
        {text("CONNECTOR_URL", "https://motio.example.com")}
      </Field>
      <Field label={t.settings.connectorPassword} hint={src("CONNECTOR_PASSWORD") ?? t.settings.connectorPasswordHint}>
        {secret("CONNECTOR_PASSWORD")}
      </Field>
      {bool("CONNECTOR_ENABLED") && (
        <div className="grid gap-3 @md:col-span-2">
          {dirty || !ready ? (
            <p className="text-xs text-muted-foreground">{t.settings.connectorSaveFirst}</p>
          ) : (
            <Field label={t.settings.connectorAddress} hint={t.settings.connectorAddressHint}>
              <div className="flex gap-2">
                <Input readOnly value={st?.mcp_url ?? ""} className="font-mono" onFocus={(e) => e.target.select()} />
                <Button variant="outline" onClick={copy}>
                  {copied ? <Check /> : <Copy />}
                  {copied ? t.settings.connectorCopied : t.settings.connectorCopy}
                </Button>
              </div>
            </Field>
          )}
          <div className="flex flex-wrap items-center gap-3">
            <span role="status" className="text-sm text-muted-foreground">{t.settings.connectorSessions(st?.sessions ?? 0)}</span>
            <Button variant="outline" size="sm" disabled={!st?.clients || revoke.isPending} onClick={() => setAsking(true)}>
              {revoke.isPending ? <Loader2 className="animate-spin" /> : <LogOut />}
              {t.settings.connectorRevoke}
            </Button>
            {revoke.error && <span role="alert" className="text-sm text-destructive">{revoke.error.message}</span>}
          </div>
        </div>
      )}
      <ConfirmDialog
        open={asking}
        onOpenChange={setAsking}
        title={t.settings.connectorRevokeTitle}
        description={t.settings.connectorRevokeBody}
        confirmLabel={t.settings.connectorRevoke}
        destructive
        onConfirm={() => revoke.mutate()}
      />
    </Section>
  );
}

function AppTab({ api }: { api: Api }) {
  return (
    <>
      <EngineCard />
      <UpdateCard />
      <HealthCard api={api} />
    </>
  );
}

/** Technical options: the defaults work for most setups, so they have a tab of their own, last. */
/** The French dub's services: Claude translates, ElevenLabs reads, Whisper listens (motio/dub.py). */
function DubTab({ api, kit }: { api: Api; kit: Kit }) {
  const { secret, src, saved, text } = kit;
  const { data: h } = useQuery({ queryKey: ["health"], queryFn: () => api.health(), refetchInterval: 30_000 });
  return (
    <>
      <Section id="dub-claude" title={t.settings.dubClaude} aside={<KeyStatus on={saved("ANTHROPIC_API_KEY")} />} bodyClassName={GRID}>
        <Field label={t.settings.dubClaudeKey} hint={src("ANTHROPIC_API_KEY") ?? t.settings.dubClaudeKeyHint}>
          {secret("ANTHROPIC_API_KEY")}
        </Field>
        <Field label={t.settings.dubModel} hint={src("LLM_MODEL") ?? t.settings.dubModelHint}>
          {text("LLM_MODEL", "claude-opus-5-6")}
        </Field>
      </Section>
      <Section id="dub-voice" title={t.settings.dubVoice} aside={<KeyStatus on={saved("ELEVENLABS_API_KEY")} />} bodyClassName={GRID}>
        <Field label={t.settings.dubVoiceKey} hint={src("ELEVENLABS_API_KEY") ?? t.settings.dubVoiceKeyHint}>
          {secret("ELEVENLABS_API_KEY")}
        </Field>
        <Field label={t.settings.dubVoiceId} hint={src("ELEVENLABS_VOICE_ID") ?? t.settings.dubVoiceIdHint}>
          {text("ELEVENLABS_VOICE_ID")}
        </Field>
        <Field label={t.settings.dubVoiceModel} hint={src("ELEVENLABS_MODEL") ?? t.settings.dubVoiceModelHint}>
          {text("ELEVENLABS_MODEL", "eleven_multilingual_v2")}
        </Field>
      </Section>
      <Section id="dub-whisper" title={t.settings.dubWhisper} bodyClassName={GRID}>
        <Field label={t.settings.dubWhisperModel} hint={src("WHISPER_MODEL") ?? t.settings.dubWhisperHint(h?.dub?.whisper ?? "")}>
          {text("WHISPER_MODEL")}
        </Field>
      </Section>
    </>
  );
}

function AdvancedTab({ kit }: { kit: Kit }) {
  const { val, set, text } = kit;
  return (
    <>
      <Section id="sources" title={t.settings.sourcesAdv} bodyClassName={GRID}>
        <Field label={t.settings.cookies} hint={t.settings.cookiesHint}>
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
            className="w-48"
          />
        </Field>
        <Field label={t.settings.cookiesFile} hint={t.settings.cookiesFileHint}>
          {text("YTDLP_COOKIES_FILE", cookieExample())}
        </Field>
      </Section>
    </>
  );
}

/** The tabs as a vertical rail (wide windows): same tablist, arrow keys move the choice. */
function SideTabs<T extends string>({ value, onChange, options, label, className }: { value: T; onChange: (v: T) => void; options: { value: T; label: ReactNode }[]; label: string; className?: string }) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKey = (e: KeyboardEvent, i: number) => {
    const n = options.length;
    const j = { ArrowDown: (i + 1) % n, ArrowUp: (i - 1 + n) % n, Home: 0, End: n - 1 }[e.key];
    if (j === undefined) return;
    e.preventDefault();
    onChange(options[j].value);
    refs.current[j]?.focus();
  };
  return (
    <div role="tablist" aria-orientation="vertical" aria-label={label} className={cn("flex-col gap-1", className)}>
      {options.map((o, i) => {
        const on = o.value === value;
        return (
          <button
            key={o.value}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="tab"
            aria-selected={on}
            tabIndex={on ? 0 : -1}
            onClick={() => onChange(o.value)}
            onKeyDown={(e) => onKey(e, i)}
            className={cn(
              "flex h-10 items-center justify-between gap-2 rounded-md px-3 text-left text-[13px] font-semibold transition-colors",
              on ? "bg-cyan font-bold text-on-hue" : "text-muted-foreground hover:bg-raised hover:text-foreground",
            )}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

/** A path in the style of the engine's computer (the app's own OS is the best guess for a local engine). */
const cookieExample = () => (navigator.userAgent.includes("Windows") ? "C:\\Motio\\cookies.txt" : "/Users/me/cookies.txt");

export default function SettingsPage() {
  const api = useApi();
  const qc = useQueryClient();
  const { data: s, error } = useQuery({ queryKey: ["settings"], queryFn: () => api!.settings(), enabled: !!api });
  const [draft, setDraft] = useState<Draft>({});
  const [saved, setSaved] = useState(false);
  // The tab lives in state, not in the address: the unsaved-changes guard blocks any address change. `?tab=` only opens one.
  const [params] = useSearchParams();
  const asked = (TABS as readonly string[]).includes(params.get("tab") ?? "") ? (params.get("tab") as TabId) : null;
  const [tab, setTab] = useState<TabId>(asked ?? "general");
  // A link to another tab while the page is open.
  useEffect(() => {
    if (asked) setTab(asked);
  }, [asked]);

  // What really differs from the saved value: typing a value and typing it back is not a change.
  const original = (k: string): string | boolean => (typeof draft[k] === "boolean" ? ["1", "true", "yes", "on"].includes((s?.[k]?.value ?? "").toLowerCase()) : (s?.[k]?.value ?? ""));
  const secrets = new Set(Object.keys(s ?? {}).filter((k) => /KEY|WEBHOOK|SECRET|TOKEN/.test(k)));
  const changed = Object.keys(draft).filter((k) => (secrets.has(k) ? draft[k] !== "" || !!s?.[k]?.value : draft[k] !== original(k)));
  const dirty = changed.length > 0;
  const guard = useUnsavedGuard(dirty);
  const kit = useKit(s ?? {}, draft, setDraft);

  const save = useMutation({
    mutationFn: () => api!.saveSettings(Object.fromEntries(changed.map((k) => [k, draft[k]]))),
    onSuccess: (next: Settings) => {
      qc.setQueryData(["settings"], next);
      qc.invalidateQueries({ queryKey: ["health"] });
      qc.invalidateQueries({ queryKey: ["drive"] });
      setDraft({});
      setSaved(true);
      setTimeout(() => setSaved(false), 2500);
    },
  });

  const dirtyTabs = new Set(changed.map(tabOf));
  const tabOptions = TABS.map((id) => ({
    value: id,
    label: (
      <>
        {t.settings.tabs[id]}
        {dirtyTabs.has(id) && <span role="img" aria-label={t.settings.tabUnsaved} className="size-2 shrink-0 rounded-full bg-amber" />}
      </>
    ),
  }));

  return (
    <>
      <TopBar>
        <PageTitle>{t.settings.title}</PageTitle>
      </TopBar>
      {/* Narrow window: tabs on top, one column. Wide window: the tabs become a rail on the left and the cards fill the width in two columns. */}
      <div className="mx-auto w-full max-w-[88rem] px-6 pt-6 lg:grid lg:grid-cols-[12rem_minmax(0,1fr)] lg:items-start lg:gap-8">
        <div className="lg:sticky lg:top-6">
          <Segmented tabs className="w-full lg:hidden" label={t.settings.sections} value={tab} onChange={setTab} options={tabOptions} />
          <SideTabs className="hidden lg:flex" label={t.settings.sections} value={tab} onChange={setTab} options={tabOptions} />
        </div>
        <div className="min-w-0">
          <p className="text-sm text-muted-foreground max-lg:mt-3">{t.settings.tabHints[tab]}</p>
          <div className="space-y-5 pt-5 pb-6 lg:pt-4">
            {error && <p role="alert" className="text-sm text-destructive">{error.message}</p>}
            {api && s && (
              <div role="tabpanel" className={cn("space-y-5", "xl:block xl:columns-2 xl:gap-5 xl:space-y-0 xl:*:mb-5 xl:*:break-inside-avoid")}>
                {tab === "general" && <GeneralTab api={api} kit={kit} unsaved={changed.length} dirty={dirty} />}
                {tab === "connector" && <ConnectorTab api={api} s={s} kit={kit} dirty={dirty} />}
                {tab === "dub" && <DubTab api={api} kit={kit} />}
                {tab === "app" && <AppTab api={api} />}
                {tab === "advanced" && <AdvancedTab kit={kit} />}
              </div>
            )}
          </div>
          {/* Inside the content column, so Save sits under the cards and not at the window's left edge; only there while there is something to save */}
          <div className={cn("sticky bottom-24 z-10 my-3 flex w-fit max-w-full flex-wrap items-center gap-3 rounded-xl border bg-monitor/95 px-3 py-2 shadow-lg backdrop-blur", !dirty && !saved && !save.isPending && !save.error && "hidden")}>
            <Button onClick={() => save.mutate()} disabled={!dirty || save.isPending || !api}>
              {save.isPending && <Loader2 className="animate-spin" />}
              {t.settings.save}
            </Button>
            {dirty && (
              <Button variant="ghost" onClick={() => setDraft({})} disabled={save.isPending}>
                {t.settings.discard}
              </Button>
            )}
            <span role="status" className="flex items-center gap-1 text-[13px] text-muted-foreground">
              {saved ? (
                <>
                  <Check className="size-4 text-mint" />
                  {t.settings.saved}
                </>
              ) : dirty ? (
                t.settings.changes(changed.length)
              ) : (
                ""
              )}
            </span>
            {save.error && <span role="alert" className="text-sm text-destructive">{save.error.message}</span>}
          </div>
        </div>
      </div>
      {guard}
    </>
  );
}
