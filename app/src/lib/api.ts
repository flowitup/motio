import { useMemo } from "react";
import { useEngine } from "./engine";

export type Health = {
  version: string;
  platform: { system: string; machine: string; python: string };
  headless: boolean;
  ffmpeg: string | null;
  ffprobe: string | null;
  js_runtime: string | null;
  data_dir: string;
  disk: { free: number; total: number } | null; // ổ chứa thư mục dữ liệu của engine (byte)
  dub?: { anthropic: boolean; elevenlabs: boolean; whisper: string; listening?: string }; // the French dub's keys, Whisper's model, what listens
};

export type RefreshState = {
  refresh_every_min: number; // 0 = chỉ cập nhật bằng tay
  watching: boolean;
  last_watch: number | null;
  last_watch_result: {
    checked?: number;
    new?: number;
    errors?: Record<string, string>; // id nguồn → lỗi
    error?: string;
  } | null;
  next_watch: number | null;
};

export type WatchKind = "channel" | "playlist" | "space" | "search" | "trending" | "account";
export type Site = "youtube" | "bilibili" | "tiktok" | "facebook" | "douyin" | "acfun" | "pearvideo";

/** Nguồn theo dõi: kênh / playlist YouTube, không gian Bilibili, tìm kiếm đã lưu, bảng xếp hạng Bilibili. */
export type Watch = {
  id: number;
  kind: WatchKind;
  site: Site;
  target: string; // URL, từ khoá khi kind = search, hoặc "bilibili:ranking:181" / "bilibili:popular" / "bilibili:weekly" khi kind = trending
  name: string | null;
  enabled: boolean;
  created_at: number;
  last_checked: number | null;
  last_error: string | null;
  new_count: number;
};

export type ScanMode = "account" | "keyword" | "hashtag";
export type ScanOptions = {
  platforms: { site: Site; modes: ScanMode[]; translate: boolean; windows?: number[] }[]; // translate: a keyword goes into Chinese first; windows: how many days back a keyword search can look (Bilibili)
  limits: number[];
  default_limit: number;
  max_lines: number;
  languages: string[]; // title languages a scan can keep (motio/language.py)
  days: number[]; // "posted within" choices, 0 = any time
  translate_ready: boolean; // an Anthropic key is set (keywords can be put into Chinese)
};
/** One video of a scan: the table's columns. views / likes are null when the site does not say. */
export type ScanRow = {
  id: string;
  video_id: string;
  site: Site;
  url: string;
  title: string;
  uploader: string;
  duration: number | null;
  views: number | null;
  likes: number | null;
  pubdate: number | null; // Unix seconds
  thumbnail: string | null;
  source: string; // the input line it came from
  language: string; // the title's language (motio/language.py): vi, fr, de, en, zh, or "" when unsure
  hot: number | null; // 0-100 from views per hour, likes and comments (motio/hot.py)
  comments?: number | null;
  gain?: number | null; // views gained since the same scan last time (null: unknown or new)
  gain_h?: number | null; // the same, per hour
  fresh?: boolean; // not in the same scan last time
};
export type ScanJob = {
  id: string;
  site: Site;
  mode: ScanMode;
  lines: string[];
  limit: number;
  keyword: string; // optional filter: only titles holding every word are kept
  lang?: string; // optional filter: only titles in this language
  days?: number; // optional filter: only videos posted in the last so many days
  country?: string; // FR, DE…: a YouTube keyword went through the YouTube API in that country
  offset?: number; // this batch starts after so many videos of each line (0 = the first batch)
  more?: boolean; // the lines gave videos in this batch: "Scan next" can read the following ones
  read: number; // videos read before the filters dropped some
  status: "running" | "done" | "failed" | "stopped";
  message: string | null;
  rows: ScanRow[];
  errors: string[]; // one per input line that could not be read
  created_at: number;
  finished_at: number | null;
  translate?: boolean; // Douyin, Bilibili: keywords searched in Chinese
  window?: number; // Bilibili keyword: days searched back (0 = the default week)
  translated?: Record<string, string>; // line → the Chinese words searched
  run_id?: string; // the history run it is kept as
  versus?: { run_id: string; at: number } | null; // the run before, that gain / gain_h compare with
  saved?: boolean; // kept in the history
};
export type ScanRun = {
  id: string;
  site: Site;
  mode: ScanMode;
  lines: string[];
  status: ScanJob["status"];
  total: number;
  read: number;
  created_at: number;
  finished_at: number | null;
  translated: Record<string, string>;
  keyword: string;
};

/** Trending keywords of one board (motio/trends.py). */
export type TrendBoard = "douyin" | "bilibili" | "baidu" | "toutiao" | "google" | "tiktok";
export type TrendItem = {
  word: string;
  heat: number | null;
  rank: number;
  prev_rank?: number | null;
  note?: string | null;
  vi: string | null;
  first_at?: number; // a window: when Motio first and last saw the word on the board
  last_at?: number;
  reads?: number;
};
/** A Market or Trending window: the videos posted, or the words seen, in that time. */
export type TimeWindow = "24h" | "72h" | "7d" | "30d";
export const TIME_WINDOWS: TimeWindow[] = ["24h", "72h", "7d", "30d"];
export type TrendWindow = "now" | TimeWindow;
export type Trends = {
  board: TrendBoard;
  country: string;
  window: TrendWindow;
  since: number | null; // the oldest word Motio remembers on this board: how far back a window can go
  checked_at: number | null;
  error: string | null;
  items: TrendItem[];
  scan_site: Site;
  scan_mode: ScanMode;
  logged_in: boolean | null; // TikTok: the owner's own TikTok For Business cookies are set
};

/** The Jobs screen (motio/jobs.py). */
export type JobStatus = "waiting" | "running" | "done" | "failed" | "stopped";
export type JobKind = "download" | "drive" | "dub" | "parts" | "optimize" | "scan";
export type Job = {
  kind: JobKind;
  id: string;
  title: string;
  status: JobStatus;
  step: string | null;
  pct: number | null;
  message: string | null;
  error: string | null;
  at: number | null;
  link: string | null;
  batch: string | null;
  retry: boolean;
  count?: number;
  size_mb?: number;
  dub?: number;
};
export type Jobs = { jobs: Job[]; counts: Record<JobStatus | "total", number>; kinds: Record<JobKind, number>; at: number };

/** Settings → Tools (motio/tools.py). */
export type ToolState = {
  ok: boolean; path?: string | null; version?: string | null; name?: string | null; engine?: string; model?: string; kind?: string | null; size_mb?: number;
  device?: "cpu" | "cuda" | "metal"; compute_type?: string | null; // whisper: where it really runs
  usable?: boolean; problem?: string | null; // gpu: a card Whisper cannot use, and why
};
export type Tools = {
  ffmpeg: ToolState;
  ffprobe: ToolState;
  js_runtime: ToolState;
  chrome: ToolState;
  whisper: ToolState;
  separation: ToolState;
  gpu: ToolState;
  download: { status: "idle" | "running" | "done" | "failed"; message: string | null; error: string | null; at: number | null };
  checked_at: number;
};
export type BatchResult = { batch: string; count: number; states: Record<string, string>; bad: string[]; drive: boolean };

/** Market: a country's trending lists (motio/market.py). */
export type MarketClip = Clip & { prev_rank?: number | null }; // prev_rank null: new on the list since the read before
export type MarketList = {
  key: string; // youtube:FR:0, tiktok:FR, facebook:reels, bilibili:popular
  site: Site;
  checked_at: number | null;
  error: string | null;
  reading: boolean;
  windowed: boolean; // Bilibili, TikTok: the videos posted in the Market's window, most viewed first
  videos: MarketClip[];
};
export type Market = { country: string; category: string; window: TimeWindow; lists: MarketList[]; reading: boolean };
/** A rising topic of a country's Market (motio/topics.py). */
export type RisingTopic = {
  tag: string;
  videos: number;
  channels: number;
  vph_now: number; // views per hour its videos gain now, together
  vph: number;
  speedup: number | null; // now ÷ their lifetime rate
  beats: number; // videos that beat their channel (or their followers)
  sites: Site[];
  niche: boolean;
  ids: string[]; // its fastest videos
  clip_ids: string[];
  thumbnails: string[];
};
export type GoogleSearch = {
  term: string;
  traffic: number | null;
  traffic_text: string;
  started: number | null;
  picture: string | null;
  news: { title: string; url: string; source: string }[];
};
export type MarketRising = {
  country: string;
  topics: RisingTopic[];
  google: { items: GoogleSearch[]; checked_at: number | null; error: string | null };
};
export type MarketOptions = {
  countries: string[];
  languages: Record<string, string>; // country → the title language a scan there keeps
  youtube_categories: Record<string, string>; // YouTube's category id → English name
  youtube_key: boolean;
  facebook_cookies: boolean;
  tiktok_login: boolean;
};

/** A video category the engine can follow (Trending): `target` is the watch's target, `name` its English name. */
export type Category = { key: string; target: string; name: string; site: Site };

export type ClipStatus = "new" | "used" | "hidden";

/** Video mới tìm thấy ở một nguồn theo dõi. */
export type Clip = {
  id: string;
  watch_id: number | null;
  watch_name: string | null;
  watch_kind?: string | null; // "trending" = a Bilibili list: the app translates its name from watch_target
  watch_target?: string | null;
  site: Site;
  url: string;
  title: string;
  /** A Douyin / Bilibili title in Vietnamese (motio/translate.py), shown small under the title; null until translated. */
  title_vi?: string | null;
  uploader: string | null;
  duration: number | null;
  views: number | null;
  likes: number | null; // chỉ có ở video từ bảng xếp hạng
  pubdate: number | null; // giờ đăng gốc (giây Unix): bảng xếp hạng, kênh YouTube (RSS), Bilibili (trang video); có thể trống
  category: string | null; // chuyên mục Bilibili
  rank: number | null; // thứ hạng trong bảng
  thumbnail: string | null;
  comments?: number | null;
  /** How hot the video is, 0-100, from its views per hour, likes and comments (motio/hot.py); null without numbers. */
  hot: number | null;
  /** The title's language (motio/language.py): vi, fr, de, en, zh, or "" when unsure. */
  language?: string;
  first_seen: number;
  status: ClipStatus | "old"; // old = có sẵn lúc thêm nguồn (chỉ hiện trong trang tài khoản)
  picked_at?: number | null; // picked for Content: the connector lists it (list_picked)
  pick_note?: string | null; // the owner's note for Content
  target_lang?: Lang | null;
  taken_at?: number | null; // Content read its idea card
  done_at?: number | null; // Content made the video
  done_url?: string | null;
  pick_state?: PickState | null;
  download?: DownloadState; // only in the Picked list
  /** Only in the Picked list: the upload to the owner's Google Drive (folder = its name under Motio/, link = the folder). */
  drive?: { status: "copied" | "failed"; folder?: string; link?: string; error?: string } | null;
  seen_at?: number | null; // the owner opened its preview in the app
  saved_at?: number | null; // saved for later (the Saved tab), not handed to Content
  /** Growth (motio/growth.py), on Market videos: views per hour over its life and now (between the last reads), now ÷
   * life, views ÷ its channel's median (outlier_n: the videos that median came from), views ÷ followers. */
  vph?: number | null;
  vph_now?: number | null;
  speedup?: number | null;
  outlier?: number | null;
  outlier_n?: number | null;
  reach?: number | null;
  /** App only: a Scan row the engine has not saved; picking it sends the row along. */
  scan_row?: boolean;
};

export type DownloadState = "not_downloaded" | "downloading" | "ready" | "failed";

/** Settings → Google Drive: client filled in, signed in, a sign-in waiting, and the account once known. */
export type DriveStatus = {
  client: boolean;
  signed_in: boolean;
  pending: boolean;
  folder: string;
  email?: string;
  quota?: { usage?: string; limit?: string };
  error?: string;
};
export type DriveSignIn = { code: string; url: string; interval: number; expires_in: number };

/** The languages Content makes videos in: French first. */
export type Lang = "fr" | "de";
export const LANGS: Lang[] = ["fr", "de"];
export type PickState = "waiting" | "taken" | "done";
export type PickBody = { row?: Partial<Clip>; note?: string; lang?: Lang };

/** Settings → Connector for Claude: the MCP address and who is signed in. */
export type ConnectorStatus = {
  enabled: boolean;
  url: string | null;
  mcp_url: string | null;
  password_set: boolean;
  clients: number;
  sessions: number;
};

/** The French dub of a whole film (motio/dub.py): download → Whisper → Claude translates → review → ElevenLabs reads
 * → background → mix → the dubbed film; then parts cut from it. */
export type DubStatus = "queued" | "running" | "review" | "done" | "failed" | "stopped";
export type DubStep = "download" | "drive" | "transcribe" | "translate" | "voice" | "background" | "mix" | "render";
export const DUB_STEPS: DubStep[] = ["download", "drive", "transcribe", "translate", "voice", "background", "mix", "render"];
export type DubSpeaker = { label: string; who: string; gender: string; lines: number };
export type DubLine = {
  i: number;
  at: number; // the original line's start (s)
  end: number;
  src: string; // the original words
  text: string; // the French line ("" = not spoken)
  speaker: string;
  max?: number; // characters that fit its time
  placed?: { at: number; end: number; rate: number } | null; // where the French voice sits in the film
};
export type PartFormat = "wide" | "tall";
export type DubPart = {
  id: string;
  start: number;
  end: number;
  format: PartFormat;
  title: string;
  status?: "queued" | "running" | "done" | "failed" | "stopped";
  pct?: number;
  error?: string;
  file?: string;
  mb?: number;
  url?: string | null; // signed /media link
  srt_url?: string | null;
};
export const DUB_STYLES = ["funny", "viral", "dramatic", "emotional", "casual", "literary", "short"] as const;
export type DubStyle = (typeof DUB_STYLES)[number];
export type DubSound = { voice: number; background: number; speed: number; pitch: number; enhance: boolean };
export type DubCaptionLook = { color: string; outline: string; width: "none" | "thin" | "normal" | "thick" };
export type DubLogo = { corner: "tl" | "tr" | "bl" | "br"; size: number; opacity: number };
/** A box as parts of the frame (0-1). */
export type DubBox = { x: number; y: number; w: number; h: number };
export type DubBand = { top: number; height: number; mode?: "blur" | "solid"; color?: string };
export type Dub = {
  id: number;
  link: string;
  clip_id: string | null;
  title: string;
  status: DubStatus;
  step: DubStep;
  pct: number;
  message: string | null;
  error: string | null;
  created_at: number;
  updated_at: number;
  source: { title?: string; uploader?: string; platform?: string; url?: string; width?: number; height?: number; duration?: number };
  language: string | null;
  lines: number | null;
  chars: number | null;
  credits: number | null;
  speakers: DubSpeaker[];
  voices: Record<string, string>; // the owner's pick per speaker
  assigned: Record<string, string>; // what the last voice step used
  main_voice: string | null;
  voice_names: Record<string, string>;
  band: DubBand | null;
  caption_size: "small" | "medium" | "large";
  burn: boolean;
  review: boolean;
  style: DubStyle[];
  sound: DubSound;
  caption_look: DubCaptionLook;
  bilingual: boolean;
  logo: DubLogo | null; // the owner's own logo on this film
  delogo: DubBox[] | null; // boxes over the source's logo, filled when the film is drawn
  stale: DubStep | null; // a change since the last render: the film must be made again from this step
  length: number | null;
  film_mb: number | null;
  rendered_at: number | null;
  background: string | null;
  parts: DubPart[];
  log: { at: number; text: string }[];
  /** Signed links; `cover` is a still of the film. */
  urls: { film: string | null; srt: string | null; source_file: string | null; cover: string | null; logo: string | null };
  /** The original film's copy in the owner's Google Drive ("off": Drive not signed in when the dub ran). */
  drive: { status: "copied" | "failed" | "off"; folder?: string; link?: string; error?: string } | null;
  script?: DubLine[];
  register?: string;
};
export type Voice = { voice_id: string; name: string; labels: Record<string, string>; preview_url: string | null };
export type DubEdit = Partial<{
  lines: Record<string, string>;
  speakers_of: Record<string, string>;
  voices: Record<string, string>;
  main_voice: string;
  band: DubBand | null;
  caption_size: Dub["caption_size"];
  burn: boolean;
  review: boolean;
  style: DubStyle[];
  sound: Partial<DubSound>;
  caption_look: Partial<DubCaptionLook>;
  bilingual: boolean;
  logo: DubLogo | null;
  delogo: DubBox[] | null;
}>;
export type PartDraft = Pick<DubPart, "start" | "end" | "format" | "title"> & { id?: string };

/** Algorithm optimizer (motio/optimize.py): POIIKY's multi-layer re-encode job. */
export type OptimizeStatus = "draft" | "queued" | "running" | "done" | "failed" | "stopped";
export type OptimizeStep = "source" | "render";
export type OptimizeOptions = Record<string, any>;
export type OptimizeLogo = { logo_id: string; x_frac: number; y_frac: number; w_frac: number; opacity: number };
export type OptimizeText = {
  text: string;
  x_frac: number;
  y_frac: number;
  size: number;
  color: string;
  opacity: number;
  outline: boolean;
  outline_color: string;
  shadow: boolean;
  bg_color: string;
};
export type OptimizeSource = {
  title?: string;
  uploader?: string;
  platform?: string;
  url?: string;
  path?: string;
  width?: number;
  height?: number;
  duration?: number;
  fps?: number;
  has_audio?: boolean;
  size?: number;
};
export type OptimizeOutput = {
  path?: string;
  width?: number;
  height?: number;
  duration?: number;
  fps?: number;
  has_audio?: boolean;
  size?: number;
  encoder?: string;
};
export type OptimizePreview = { path?: string; at?: number; duration?: number };
export type OptimizeJob = {
  id: number;
  link: string | null;
  clip_id: string | null;
  title: string;
  status: OptimizeStatus;
  step: OptimizeStep;
  pct: number;
  message: string | null;
  error: string | null;
  created_at: number;
  updated_at: number;
  source: OptimizeSource | null;
  output: OptimizeOutput | null;
  preview: OptimizePreview | null;
  options: OptimizeOptions;
  preset: string;
  platform: string;
  seed: number | null;
  filters: string[];
  log: { at: number; text: string }[];
  download_name: string;
  logo_url: string | null;
  audio_dropped: boolean;
  warnings: string[];
  urls: { source: string | null; output: string | null; preview: string | null };
};
export type OptimizePlatform = {
  id: string;
  name: string;
  engine: string;
  badge: string;
  levels: { id: string; preset: string }[];
  default: string;
  platform: string;
};
export type OptimizePresets = {
  platforms: OptimizePlatform[];
  quick: { id: string; preset: string }[];
  presets: Record<string, OptimizeOptions>;
  default_preset: string;
};

export type SettingValue = { value: string; secret: boolean; source: "settings" | "env" | "default" };
export type Settings = Record<string, SettingValue>;
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export function makeApi(url: string, token: string) {
  async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
    const r = await fetch(url + path, {
      method,
      headers: { Authorization: `Bearer ${token}`, ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (!r.ok) {
      let msg = r.statusText;
      try {
        msg = (await r.json()).detail ?? msg;
      } catch {
        /* không phải JSON */
      }
      throw new ApiError(r.status, msg);
    }
    return r.json();
  }
  async function upload<T>(path: string, form: FormData): Promise<T> {
    const r = await fetch(url + path, { method: "POST", headers: { Authorization: `Bearer ${token}` }, body: form });
    if (!r.ok) {
      let msg = r.statusText;
      try {
        msg = (await r.json()).detail ?? msg;
      } catch {
        /* not JSON */
      }
      throw new ApiError(r.status, msg);
    }
    return r.json();
  }
  return {
    health: () => call<Health>("GET", "/api/health"),
    state: () => call<RefreshState>("GET", "/api/state"),
    categories: () => call<Category[]>("GET", "/api/categories"),
    watches: () => call<Watch[]>("GET", "/api/watches"),
    addWatch: (body: { target: string; site: Site }) => call<Watch>("POST", "/api/watches", body),
    patchWatch: (id: number, body: { name?: string; enabled?: boolean }) =>
      call<Watch>("PATCH", `/api/watches/${id}`, body),
    deleteWatch: (id: number) => call<{ deleted: number }>("DELETE", `/api/watches/${id}`),
    checkWatches: () => call<{ started: boolean }>("POST", "/api/watches/check"),
    /** Following's endless scroll: older videos of one account, or of every enabled one. */
    moreWatchVideos: (watchId?: number) =>
      call<{ added: number; errors: Record<string, string> }>("POST", "/api/watches/more", watchId ? { watch_id: watchId } : {}),
    /** The Market's endless scroll: the next videos of one list. */
    marketMore: (key: string) => call<{ added: number; end: boolean; note?: string }>("POST", "/api/market/more", { key }),
    scanOptions: () => call<ScanOptions>("GET", "/api/scan/options"),
    marketOptions: () => call<MarketOptions>("GET", "/api/market/options"),
    marketRising: (country: string, category = "0", force = false) =>
      call<MarketRising>("GET", `/api/market/rising?country=${country}&category=${category}${force ? "&force=true" : ""}`),
    market: (country: string, category = "0", force = false, window: TimeWindow = "24h") =>
      call<Market>("GET", `/api/market?country=${country}&category=${category}&window=${window}${force ? "&force=true" : ""}`),
    seenClip: (id: string) => call<{ ok: boolean }>("POST", `/api/clips/${encodeURIComponent(id)}/seen`),
    startScan: (body: { site: Site; mode: ScanMode; text: string; limit: number; keyword: string; lang: string; days: number; country?: string; translate?: boolean; window?: number }) =>
      call<ScanJob>("POST", "/api/scan", body),
    scanRuns: (site?: Site) => call<{ runs: ScanRun[]; counts: Record<string, number> }>("GET", `/api/scan/history${site ? `?site=${site}` : ""}`),
    scanRun: (id: string) => call<ScanJob>("GET", `/api/scan/history/${id}`),
    scanAgain: (id: string) => call<ScanJob>("POST", `/api/scan/history/${id}/again`),
    toChinese: (words: string[]) => call<{ words: Record<string, string> }>("POST", "/api/translate/zh", { words }),
    trends: (board: TrendBoard, country: string, force = false, window: TrendWindow = "now") =>
      call<Trends>("GET", `/api/keywords?board=${board}&country=${country}&window=${window}${force ? "&force=true" : ""}`),
    trendsTranslate: (board: TrendBoard, country: string, window: TrendWindow = "now") =>
      call<Trends>("POST", `/api/keywords/translate?board=${board}&country=${country}&window=${window}`),
    saved: () => call<Clip[]>("GET", "/api/saved"),
    saveClip: (id: string, row?: object) => call<Clip>("POST", `/api/clips/${encodeURIComponent(id)}/save`, row ? { row } : undefined),
    unsaveClip: (id: string) => call<Clip>("DELETE", `/api/clips/${encodeURIComponent(id)}/save`),
    startBatch: (body: { links?: string; rows?: object[]; name?: string }) => call<BatchResult>("POST", "/api/batch", body),
    jobs: (kind?: JobKind, status?: JobStatus) =>
      call<Jobs>("GET", `/api/jobs?kind=${kind ?? ""}&status=${status ?? ""}`),
    retryDownload: (id: string) => call<{ download: string }>("POST", `/api/jobs/download/${encodeURIComponent(id)}/retry`),
    tools: () => call<Tools>("GET", "/api/tools"),
    downloadModels: () => call<Tools["download"]>("POST", "/api/tools/models"),
    scan: (id: string) => call<ScanJob>("GET", `/api/scan/${id}`),
    /** The last scan the engine still holds (the page shows it again after a restart of the app). */
    latestScan: () => call<ScanJob | null>("GET", "/api/scan/latest"),
    stopScan: (id: string) => call<ScanJob>("POST", `/api/scan/${id}/stop`),
    /** The next batch of a finished scan (same lines and filters, from the next video on); its rows are kept. */
    moreScan: (id: string) => call<ScanJob>("POST", `/api/scan/${id}/more`),
    watchVideos: (id: number) => call<Clip[]>("GET", `/api/watches/${id}/videos`),
    checkWatch: (id: number) => call<{ started: boolean }>("POST", `/api/watches/${id}/check`),
    clips: (status: ClipStatus, watchId?: number, sort: "hot" | "new" = "hot") =>
      call<Clip[]>("GET", `/api/clips?status=${status}&limit=500&sort=${sort}${watchId ? `&watch_id=${watchId}` : ""}`),
    picked: (state?: PickState) =>
      call<{ videos: Clip[]; counts: Record<PickState, number> }>("GET", `/api/picked${state ? `?state=${state}` : ""}`),
    clip: (id: string) => call<Clip>("GET", `/api/clips/${encodeURIComponent(id)}`),
    setClipStatus: (id: string, status: "new" | "hidden") =>
      call<Clip>("PATCH", `/api/clips/${encodeURIComponent(id)}`, { status }),
    pickClip: (id: string, body?: PickBody) => call<Clip>("POST", `/api/clips/${encodeURIComponent(id)}/pick`, body),
    unpickClip: (id: string) => call<Clip>("DELETE", `/api/clips/${encodeURIComponent(id)}/pick`),
    downloadClip: (id: string) =>
      call<{ download: DownloadState; drive: Clip["drive"] }>("POST", `/api/clips/${encodeURIComponent(id)}/download`),
    drive: () => call<DriveStatus>("GET", "/api/drive"),
    driveSignIn: () => call<DriveSignIn>("POST", "/api/drive/sign-in"),
    driveSignInCheck: () => call<{ state: "pending" | "ok" | "denied" | "expired" }>("POST", "/api/drive/sign-in/check"),
    driveSignOut: () => call<DriveStatus>("POST", "/api/drive/sign-out"),
    connector: () => call<ConnectorStatus>("GET", "/api/connector"),
    connectorRevoke: () => call<{ signed_out: number }>("POST", "/api/connector/revoke"),
    settings: () => call<Settings>("GET", "/api/settings"),
    saveSettings: (changes: Record<string, string | boolean | null>) => call<Settings>("PUT", "/api/settings", changes),
    dubs: () => call<Dub[]>("GET", "/api/dubs"),
    dub: (id: number) => call<Dub>("GET", `/api/dubs/${id}`),
    createDub: (body: { link?: string; clip_id?: string; review?: boolean; style?: DubStyle[] }) => call<Dub>("POST", "/api/dubs", body),
    /** Boxes proposed over the film's old subtitles or its still logo; nothing is saved. */
    findOnDub: (id: number, what: "subtitles" | "logos") =>
      call<{ band?: DubBand | null; boxes?: DubBox[]; note: string | null }>("POST", `/api/dubs/${id}/find`, { what }),
    uploadDubLogo: (file: File) => {
      const fd = new FormData();
      fd.append("logo", file);
      return upload<{ url: string | null }>("/api/dubs/logo", fd);
    },
    deleteDubLogo: () => call<{ url: null }>("DELETE", "/api/dubs/logo"),
    editDub: (id: number, body: DubEdit) => call<Dub>("PATCH", `/api/dubs/${id}`, body),
    /** Continues the dub (after the review: reads the voice), or makes it again from `step`. */
    runDub: (id: number, step?: DubStep) => call<Dub>("POST", `/api/dubs/${id}/run`, step ? { step } : undefined),
    stopDub: (id: number) => call<Dub>("POST", `/api/dubs/${id}/stop`),
    deleteDub: (id: number) => call<{ deleted: number }>("DELETE", `/api/dubs/${id}`),
    saveParts: (id: number, parts: PartDraft[]) => call<Dub>("PUT", `/api/dubs/${id}/parts`, { parts }),
    splitParts: (id: number, every: number, format: PartFormat) =>
      call<{ parts: PartDraft[] }>("POST", `/api/dubs/${id}/parts/split`, { every, format }),
    suggestParts: (id: number, body: { n: number; lo: number; hi: number; format: PartFormat }) =>
      call<{ parts: PartDraft[] }>("POST", `/api/dubs/${id}/parts/suggest`, body),
    renderParts: (id: number, ids?: string[]) => call<Dub>("POST", `/api/dubs/${id}/parts/render`, ids ? { ids } : undefined),
    optimizeJobs: () => call<OptimizeJob[]>("GET", "/api/optimize"),
    optimizePresets: () => call<OptimizePresets>("GET", "/api/optimize/presets"),
    optimize: (id: number) => call<OptimizeJob>("GET", `/api/optimize/${id}`),
    createOptimize: (body: {
      link?: string;
      links?: string[];
      clip_id?: string;
      clip_ids?: string[];
      source_job_id?: number;
      options?: OptimizeOptions;
      preset?: string;
      run?: boolean;
    }) => call<{ jobs: OptimizeJob[] }>("POST", "/api/optimize", body),
    uploadOptimize: (files: File[], options: OptimizeOptions, run = false) => {
      const fd = new FormData();
      files.forEach((f) => fd.append("files", f));
      fd.append("options", JSON.stringify(options));
      fd.append("run", run ? "true" : "false");
      return upload<{ jobs: OptimizeJob[] }>("/api/optimize/upload", fd);
    },
    uploadOptimizeLogo: (file: File) => {
      const fd = new FormData();
      fd.append("logo", file);
      return upload<{ id: string; name: string; url: string }>("/api/optimize/logo", fd);
    },
    patchOptimize: (id: number, body: { options?: OptimizeOptions; customName?: string }) =>
      call<OptimizeJob>("PATCH", `/api/optimize/${id}`, body),
    previewOptimize: (id: number, options?: OptimizeOptions) =>
      call<{ preview: { url: string; path: string; at: number; duration: number } }>(
        "POST",
        `/api/optimize/${id}/preview`,
        options ? { options } : undefined,
      ),
    runOptimize: (id: number, options?: OptimizeOptions) =>
      call<OptimizeJob>("POST", `/api/optimize/${id}/run`, options ? { options } : undefined),
    stopOptimize: (id: number) => call<OptimizeJob>("POST", `/api/optimize/${id}/stop`),
    deleteOptimize: (id: number) => call<{ deleted: number }>("DELETE", `/api/optimize/${id}`),
    bulkOptimize: (ids: number[], options?: OptimizeOptions) =>
      call<{ jobs: OptimizeJob[] }>("POST", "/api/optimize/bulk", { job_ids: ids, options: options ?? null }),
    voices: () => call<Voice[]>("GET", "/api/voices"),
    /** A signed /media link of the engine as a full address (for <video>, <a download>). */
    media: (path: string | null | undefined) => (path ? url + path : null),
  };
}

export type Api = ReturnType<typeof makeApi>;

/** API của engine hiện tại; null khi engine chưa sẵn sàng. */
export function useApi(): Api | null {
  const { info } = useEngine();
  return useMemo(
    () => (info.status === "ready" ? makeApi(info.url, info.token) : null),
    [info.status, info.url, info.token],
  );
}
