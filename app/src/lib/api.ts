import { useMemo } from "react";
import { useEngine } from "./engine";
import { t } from "@/i18n";

export type Trend = {
  id: string;
  source: string;
  source_name: string;
  url: string | null;
  title_zh: string;
  title_fr: string;
  angle: string | null;
  reason: string | null;
  score: number;
  status: string;
  last_seen: number;
  project_id?: number | null; // dự án mới nhất đã làm từ tin này (status = "used")
};

export type SourceInfo = {
  url: string;
  platform: string;
  uploader: string;
  title: string;
  duration: number;
  // bản sạch thay nguồn này; ranges: các đoạn (giây) đã xoá logo, null = cả video
  delogo?: { boxes: DelogoBox[]; rights: DelogoRights | null; method?: "lama"; at: number; ranges?: Span[] | null };
};

/** Khung quanh logo, theo pixel của khung hình video. */
export type DelogoBox = { x: number; y: number; w: number; h: number };
export type DelogoRights = "owned" | "licensed";
export type DelogoStatus = "idle" | "queued" | "running" | "done" | "failed";
/** Phạm vi xoá logo: đoạn video thành phẩm đang dùng (nguồn dự án), cả video, hoặc một đoạn tự chọn. */
export type DelogoScope = "used" | "all" | "range";
export type Span = [number, number]; // [đầu, cuối] tính bằng giây
/** Một video để xoá logo: nguồn dự án ("p<id>-<i>") hoặc file tải lên ("u<hex>"). */
export type DelogoTarget = {
  target: string;
  kind: "source" | "upload";
  name: string;
  project_id: number | null;
  index: number | null;
  url: string | null;
  width: number;
  height: number;
  duration: number;
  frame: string | null;
  frame_at: number | null;
  boxes: DelogoBox[];
  rights: DelogoRights | null; // xác nhận đã lưu của người dùng
  status: DelogoStatus;
  pct: number;
  error: string | null;
  phase: "model" | "fill" | null; // model = đang tải mô hình AI (lần đầu), fill = đang vẽ lại vùng logo
  eta: number | null; // giây còn lại, ước tính
  stopping: boolean;
  model_ready: boolean; // mô hình AI đã tải về máy chạy engine
  output: string | null;
  done_at: number | null;
  folder: string;
  scope: DelogoScope | null; // lựa chọn lần trước
  span: Span | null;
  used: Span[] | null; // đoạn video thành phẩm đang dùng (đã nới thêm vài giây), null = chưa dựng / file tải lên
  ranges: Span[] | null; // đoạn đã xoá logo của kết quả, null = cả video
  uncovered: Span[]; // đoạn video thành phẩm đang dùng mà kết quả chưa xoá logo
};
export type DelogoUpload = { target: string; name: string; created_at: number | null; status: DelogoStatus };

/** Trang Stats: chi phí ElevenLabs ước lượng (USD) và số video. Claude chạy trên gói Claude nên không tính. */
export type StatsChannel = {
  channel: number | null; // null = không kênh (và các công cụ lẻ)
  name: string;
  videos: number;
  failed: number;
  sent: number; // video đã gửi Postiz
  chars: number;
  usd: number;
  usd_per_video: number | null;
};
export type StatsDay = { date: string; videos: number; chars: number; usd: number };
export type Stats = {
  price_per_1k: number;
  month: { since: string; chars: number; usd: number; videos: number };
  budget: { usd: number; ratio: number; state: "none" | "ok" | "warn" | "over"; auto_paused: boolean };
  total: { chars: number; usd: number };
  days: StatsDay[];
  channels: StatsChannel[];
};

/** Công cụ lẻ: mỗi lần chạy là một job; kết quả của job này dùng làm đầu vào của job khác. */
export type ToolKind = "download" | "transcribe" | "translate" | "speak" | "burn";
export type ToolJobStatus = "queued" | "running" | "done" | "failed" | "cancelled";
export type ToolOutput = { name: string; path: string; kind: "video" | "audio" | "subtitles" | "text" };
export type ToolJob = {
  id: string;
  kind: ToolKind;
  title: string;
  status: ToolJobStatus;
  pct: number;
  message: string | null;
  error: string | null;
  outputs: ToolOutput[];
  created_at: number;
  finished_at: number | null;
  folder: string; // thư mục kết quả trên máy chạy engine
};

export type QaLevel = "ok" | "warn" | "fail";
/** Kiểm tra chất lượng sau mỗi lần dựng: từng mục (đã dịch sang ngôn ngữ giao diện) và mức chung. */
export type QaResult = {
  level: QaLevel; // fail = video chưa đủ tốt để tự gửi Postiz
  checks: { id: string; level: QaLevel; msg: string }[];
  at: number;
};

export type ProjectMeta = {
  topic?: string; // dự án chủ đề: chủ đề tự do ("" = chỉ link)
  subject?: { title_fr: string; angle: string };
  duration?: number;
  links?: string[];
  sources?: SourceInfo[];
  video?: string;
  wide?: string | null; // bản 16:9 (khi kênh gửi sang kênh Postiz 16:9)
  thumb?: string;
  title?: string;
  description?: string;
  hashtags?: string[];
  tts?: string;
  voice?: string;
  elapsed?: number;
  postiz?: PublishRecord[];
  channel?: number; // hồ sơ kênh (Kênh), không có = chạy như trước
  template?: { key: string; name: string } | null; // video template put on this video
  look?: Look | null; // the look the video is rendered with
  qa?: QaResult; // kiểm tra chất lượng lần dựng gần nhất
  review?: Review | null; // đang chờ duyệt gì (status = "review")
  send_error?: string | null; // lần tự gửi Postiz gần nhất bị lỗi
  approved_at?: number;
  auto?: boolean; // tự làm vì tin đạt điểm của kênh
};

/** How a video is dressed (engine: motio/looks.py): caption style, title band, the frame behind the source, camera moves. */
export type Look = {
  caption: {
    font: string; size: number; color: string; spoken: string; active: string; stroke: string; stroke_w: number;
    box: "none" | "line" | "word"; box_color: string; box_alpha: number; active_box: string; upper: boolean; pop: number;
    glow: string; pos: "below" | "lower" | "middle" | "upper";
  };
  title: {
    show: boolean; font: string; color: string; bar: string; bar_alpha: number; badge: string; pos: "top" | "lower";
    align: "left" | "center"; upper: boolean; accent: string;
  };
  frame: { blur: number; dim: number; color: string };
  motion: { mode: "auto" | "zoom_in" | "zoom_out" | "alternate" | "pan" | "still"; zoom: number };
};
/** A video template: a named look plus optional voice / length / source-sound defaults. key = "b:<slug>" (built in) or "u:<id>". */
export type VideoTemplate = {
  key: string;
  name: string;
  note: string;
  credit: string;
  builtin: boolean;
  look: Look;
  voice_id: string;
  duration: number | null;
  src_volume: number | null;
  preview: string; // /media path of a picture of the look
};
export type TemplateInput = Pick<VideoTemplate, "name" | "note" | "look" | "voice_id" | "duration" | "src_volume">;

export type Review = "script" | "shots" | "video";
export type SendMode = PublishMode;

/** Hồ sơ một kênh đăng: nhãn, giọng văn, giọng đọc, cổng duyệt, kênh Postiz để tự gửi. */
export type ChannelInput = {
  name: string;
  badge: string; // nhãn đỏ trên tiêu đề video, rỗng = không nhãn
  style: string; // ghi chú giọng văn thêm vào prompt kịch bản
  glossary: string; // bảng thuật ngữ (mỗi dòng một mục) cho kịch bản và bản dịch lồng tiếng
  voice_id: string; // rỗng = giọng trong Cài đặt
  dub_voices: string[]; // giọng thêm cho các người nói khác trong bản lồng tiếng (tối đa 3)
  duration: number; // 70 | 80 | 90, cho video tin nóng
  hashtags: string[];
  gate_script: boolean;
  gate_video: boolean;
  postiz: string[]; // id kênh Postiz
  send_mode: SendMode;
  send_times: string[]; // "HH:MM", giờ máy chạy engine
  wide_postiz: string[]; // trong `postiz`: kênh nhận bản 16:9
  auto_score: number; // tự làm video khi tin hot đạt điểm này; 0 = tắt
  auto_daily: number; // tối đa số video tự làm mỗi ngày
  auto_clips?: "" | "explainer" | "dub"; // tự làm từ video mới của Trending / Followed (engine cũ không có)
  ai_clips: number; // video AI: số cảnh thành clip AI mỗi video (0–10); 0 = chỉ ảnh chuyển động
  series: string; // video AI: tiền đề + luật của loạt phim; mỗi tập mới viết tiếp các tập trước của kênh
  cast: string; // video AI: nhân vật cố định, mỗi dòng "Tên: ngoại hình" (tiếng Anh, hư cấu)
  ai_note?: boolean; // bài đăng có dòng "Voix off générée par IA." (engine cũ không có = bật); cờ AI của nền tảng luôn bật
  template?: string; // default video template of the channel (key); empty = the classic look
  default: boolean;
};
export type Channel = ChannelInput & { id: number; created_at: number; updated_at: number };

export type PublishMode = "draft" | "schedule" | "now";
export type PostizChannel = {
  id: string;
  name: string;
  provider: string;
  picture: string | null;
  profile: string | null;
  disabled: boolean;
};
export type PublishRecord = {
  at: number;
  mode: PublishMode;
  date: string;
  channels: { id: string; name: string; provider: string }[];
  posts: { postId: string; integration: string }[];
  profile?: number; // gửi tự động theo hồ sơ kênh này
  version?: VideoVersion; // "wide" = đã gửi bản 16:9
};
export type VideoVersion = "vertical" | "wide";

/** Video có sẵn đã gửi lên engine: `link` dán vào chỗ nào nhận link (dạng `file:…`). */
export type UploadedVideo = { link: string; name: string; duration: number; width: number | null; height: number | null; size: number };

export type ProjectStatus = "queued" | "running" | "review" | "done" | "failed";
/** Số dự án theo trạng thái; `failed_recent`: số dự án lỗi trong 7 ngày qua (huy hiệu trên thanh bên). */
export type ProjectCounts = Record<ProjectStatus, number> & { failed_recent: number };
/** Bộ lọc danh sách dự án; before = id dự án cuối của trang trước. */
export type ProjectQuery = { limit?: number; before?: number; channel?: number; mode?: string; status?: string; q?: string };

export type Project = {
  id: number;
  trend_id: string | null;
  mode: "news" | "topic" | "dub" | "ai" | "clip" | "studio";
  title: string;
  status: ProjectStatus;
  step: string | null;
  pct: number;
  meta: ProjectMeta;
  created_at: number;
  updated_at: number;
  error?: string | null; // dự án lỗi: dòng ERROR cuối của nhật ký
};

export type RetryStep = "search" | "download" | "transcribe" | "script" | "voice" | "render";

/** Khung theo tỉ lệ khung hình (0..1): [x, y, rộng, cao]. */
export type BlurBox = [number, number, number, number];
/** Một khung trên video nguồn: làm mờ, và phủ logo của người dùng lên nếu có logo (id trong thư viện Logo). */
export type MaskBox = { box: BlurBox; logo: string | null };
/** Những gì người dùng vẽ trên một video nguồn để giấu chữ in sẵn / watermark đứng yên: các khung và vùng giữ lại
 * (phóng to, null = cả khung). */
export type SourceMasks = { boxes: MaskBox[]; keep: BlurBox | null };
/** Như trên, kèm video (/media, null = file không còn) và độ dài để vẽ. */
export type SourceMask = SourceMasks & { media: string | null; duration: number | null };
// lật gương / bộ lọc màu bật tay (motio/effects.py); color = tên trong ProjectEffects.colors
export type SourceEffects = { mirror: boolean; color: string | null };
export type ProjectEffects = {
  whole_video: boolean; // video AI: một thiết lập cho mọi cảnh
  colors: string[];
  sources: (SourceEffects & { media: string | null })[];
};
/** Logo của người dùng (Settings → Logo): ảnh PNG phục vụ qua /media. */
export type Logo = { id: string; name: string; media: string; width: number; height: number };
/** Một người nói trong bản lồng tiếng: nhãn Claude gán, giới tính, giọng người dùng chọn và giọng đã dùng. */
export type DubSpeaker = {
  label: string;
  who: string;
  gender: "f" | "m" | "";
  voice_id: string; // giọng người dùng chọn, rỗng = Motio tự chọn
  voice_name: string; // giọng đã đọc lần dựng trước
};
/** Bản lồng tiếng: đoạn video gốc đã chọn, phần mở / kết (giây), khung làm mờ phụ đề cũ. */
export type DubView = {
  start: number | null; // đoạn do người dùng đặt, null = tự chọn
  end: number | null;
  whole: boolean; // lồng cả video: không cắt đoạn, không giới hạn 62–90 giây
  excerpt: [number, number] | null; // đoạn đã chọn (sau bước kịch bản)
  pad: [number, number] | null; // giây mở / kết bằng khung hình đứng yên
  blur: BlurBox | null;
  blur_auto: boolean; // khung do Motio tự tìm
  source: string | null; // đường dẫn /media của video gốc đã tải
  speakers: DubSpeaker[]; // người nói có lời, theo thứ tự xuất hiện
};

/** Khung 9:16 của một clip: fit = cả khung hình trên nền mờ; x = tâm khung crop (0..1) theo giây trong clip. */
export type ClipCrop = { fit: boolean; x: [number, number][] };
export type ClipCaptions = "off" | "fr" | "source";
/** Clip (mode clip): một đoạn của video nguồn, giữ tiếng gốc. hook null / hook_auto: Claude viết chữ hook. */
export type ClipView = {
  start: number;
  end: number;
  hook: string | null;
  hook_auto: boolean;
  crop: ClipCrop;
  captions: ClipCaptions;
  source: string | null; // đường dẫn /media của video gốc đã tải
  duration: number | null;
};
/** Một khoảnh khắc Claude đề xuất / người dùng đặt trong Clip Studio. */
export type ClipMoment = { start: number; end: number; score?: number; hook: string; why?: string; crop: ClipCrop; captions?: ClipCaptions };
export type ClipperJob = {
  id: string;
  link: string;
  count: number;
  auto: boolean;
  status: "running" | "done" | "failed";
  message: string | null;
  pct: number;
  error: string | null;
  source: { path: string | null; title: string; duration: number | null; platform: string; uploader: string; width?: number; height?: number } | null;
  language: string | null;
  speech: boolean | null;
  cuts: number[]; // cú cắt cảnh (giây), để mốc bám vào
  clips: ClipMoment[];
  projects: number[]; // tự chọn: các dự án đã tạo
};

export type ImageProvider = "fal" | "modal" | "placeholder";
/** Video AI: nhà cung cấp ảnh đã dùng, cổng duyệt video bắt buộc, tiền ảnh đã tốn (USD, ước tính). */
/** Một kiểu của Studio (132 kiểu, 8 bộ sưu tập): trang Canvas / WebGL chạy trong Chrome không đầu. */
export type StudioStyle = {
  id: string;
  collection: string;
  collection_title: string;
  title: string;
  tagline: string;
  palette: string[];
  bgm: string;
  best_for: string[];
  heavy: boolean; // trang quá lớn để Claude viết lại: chưa chọn được
  preview: boolean; // có ảnh xem trước
  source: "explainer-video" | "lumreels" | "lemo" | "stickman"; // nguồn của kiểu
  guided: boolean; // không có trang mẫu: Claude vẽ từ mô tả bằng chữ
};
export type StudioStyles = { collections: { id: string; title: string; count: number }[]; styles: StudioStyle[]; ready: boolean; why: string };
export type StudioView = {
  topic: string | null;
  style: string | null;
  style_title: string | null;
  collection: string | null;
  bgm: string | null;
  issues: string[]; // lỗi bố cục còn lại sau các lượt sửa
  events: number | null; // số hiệu ứng âm thanh
};

export type AiView = {
  topic: string | null;
  provider: ImageProvider;
  needs_review: boolean; // ảnh của nhà cung cấp chưa được phép cho kênh kiếm tiền: không tự gửi Postiz
  cost: number | null; // ảnh + clip AI, ước lượng
  scenes: number | null;
  clips: number | null; // số cảnh đang dùng clip AI ở lần dựng gần nhất
  clip_limit: number | null; // số clip riêng của video này; null = theo kênh
  clip_provider: string | null; // nhà cung cấp của các clip ở lần dựng gần nhất (fal | heygen)
  episode: number | null; // số tập trong loạt phim của kênh (kênh có "series"); null = video riêng lẻ
  recap: string | null; // tóm tắt tập này do Claude viết, để tập sau viết tiếp
  review_shots: boolean; // dừng sau khi làm ảnh để duyệt / làm lại từng ảnh trước khi đọc giọng và dựng
  same_face: boolean; // ảnh cảnh làm từ ảnh chân dung tham chiếu của nhân vật
  cast: string; // nhân vật riêng của video, mỗi dòng "Tên: ngoại hình"
};
/** Một cảnh trong màn duyệt ảnh: approved = đúng ảnh này đã duyệt, ready = đã làm, chưa duyệt, failed = nhà cung cấp không làm được. */
export type ShotState = "approved" | "ready" | "failed" | "missing";
export type Shot = {
  index: number;
  text: string; // lời bình của cảnh
  image: string; // prompt ảnh (tiếng Anh)
  seed: number;
  picture: string | null; // đường dẫn /media
  state: ShotState;
  error: string | null;
  cast: string[]; // nhân vật có ảnh chân dung được dùng cho cảnh này (cùng mặt)
};
/** Ảnh chân dung tham chiếu của một nhân vật (cùng mặt). */
export type Face = {
  index: number;
  name: string;
  look: string;
  seed: number;
  picture: string | null;
  shots: number; // số cảnh có nhân vật này
};
export type ShotsView = {
  shots: Shot[];
  total: number;
  approved: number;
  failed: number;
  missing: number;
  ready: boolean; // mọi ảnh đã duyệt: được làm tiếp
  waiting: boolean; // dự án đang chờ duyệt ảnh (chỉ khi đó mới duyệt / làm lại được)
  provider: string;
  price: number; // USD ước tính cho một ảnh
  ref_price: number; // USD ước tính cho một ảnh làm từ ảnh chân dung tham chiếu
  faces: Face[]; // trống khi video không dùng cùng mặt
  cost: number; // ảnh đã tốn tới giờ
  version: number;
};
export type Motion = "zoom_in" | "zoom_out" | "pan_left" | "pan_right";

export type ProjectDetail = Project & {
  log: string;
  folder: string;
  trend: Trend | null;
  retry: { auto: RetryStep; steps: RetryStep[] };
  has_script: boolean;
  dub: DubView | null;
  clip: ClipView | null; // clip cắt từ video dài (mode clip), null = dự án khác
  ai: AiView | null;
  studio: StudioView | null; // video vẽ bằng code (mode studio), null = dự án khác
  masks: SourceMask[] | null; // khung làm mờ theo từng nguồn (thứ tự meta.sources); null = video không có nguồn (video AI)
  effects: ProjectEffects | null; // hiệu ứng theo từng nguồn; null = chưa có nguồn
  source_sound: SourceSound | null; // tiếng gốc của video nguồn dưới giọng đọc; null = video này không có (lồng tiếng, video AI)
  template?: { template: { key: string; name: string } | null; classic: boolean }; // the video's template (old engines: none)
  usage: { tts_chars: number; usd: number; clip_usd: number; llm_usd?: number; picture_usd?: number }; // ElevenLabs: ký tự đã đọc cho dự án này (cộng dồn mọi lần đọc) và tiền ước lượng
};

/** Âm lượng tiếng gốc dưới giọng Pháp: 0 = im, 1 = như đã thu; mặc định của Motio; chosen = người dùng đã tự chọn. */
export type SourceSound = { volume: number; default: number; chosen: boolean };

export type ScriptClip = { src: number; start: number; end: number };
/** Bản lồng tiếng thêm: loại (intro | dub | outro), ai nói, câu gốc (zh), lúc vào / hạn (giây), số ký tự vừa chỗ. */
export type ScriptLine = {
  text: string;
  clips: ScriptClip[];
  kind?: "intro" | "dub" | "outro";
  speaker?: string;
  zh?: string;
  at?: number;
  until?: number;
  max_chars?: number;
  // Video AI: mỗi dòng là một cảnh
  image?: string; // prompt ảnh (tiếng Anh)
  motion?: Motion; // chuyển động máy quay chậm
  seed?: number; // đổi hạt giống = ảnh mới
  picture?: string | null; // đường dẫn /media của ảnh đã làm (chỉ đọc)
};
export type Script = { title_fr: string; lines: ScriptLine[]; description: string; hashtags: string[]; style?: string };
/** Kịch bản cho trình sửa, kèm số liệu để ước lượng độ dài video. */
export type ScriptView = {
  script: Script;
  edited_at: number | null;
  stale: boolean; // video dựng trước lần sửa lời bình / tiêu đề gần nhất
  words_per_sec: number;
  min_seconds: number;
  max_seconds: number;
  tail: number;
  version: number;
  dub: { register: string; speakers: Record<string, string>; language: string | null } | null;
  ai: AiView | null;
};

export type ProgressEvent = { status: ProjectStatus; step: string | null; pct: number; log_tail: string[] };

export type Health = {
  version: string;
  platform: { system: string; machine: string; python: string };
  headless: boolean;
  providers: {
    llm: { provider: string; model: string; fast_model: string; key: boolean };
    tts: string | null;
    asr: { engine: string; model: string };
  };
  ffmpeg: string | null;
  ffprobe: string | null;
  js_runtime: string | null;
  postiz: boolean;
  data_dir: string;
  disk: { free: number; total: number } | null; // ổ chứa thư mục dữ liệu của engine (byte)
};

export type RefreshState = {
  refreshing: boolean;
  last_refresh: number | null;
  last_result: { new?: number; scored?: number; errors?: Record<string, string>; error?: string } | null;
  busy: boolean;
  refresh_every_min: number; // 0 = chỉ cập nhật bằng tay
  next_refresh: number | null;
  news_topics?: boolean; // NEWS_TOPICS: tin hot NewsNow bật (mặc định tắt); engine cũ không có trường này
  watching: boolean;
  last_watch: number | null;
  last_watch_result: {
    checked?: number;
    new?: number;
    scored?: number;
    errors?: Record<string, string>; // id nguồn → lỗi
    score_error?: string;
    error?: string;
  } | null;
  next_watch: number | null;
  last_auto: { at: number; projects: number[] } | null; // lượt tự làm gần nhất (sau lượt tự cập nhật)
};

export type WatchKind = "channel" | "playlist" | "space" | "search" | "trending" | "account";
export type Site = "youtube" | "bilibili" | "kuaishou" | "douyin" | "weibo" | "acfun" | "pearvideo";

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
export type ScanOptions = { platforms: { site: Site; modes: ScanMode[] }[]; limits: number[]; default_limit: number; max_lines: number };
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
};
export type ScanJob = {
  id: string;
  site: Site;
  mode: ScanMode;
  lines: string[];
  limit: number;
  keyword: string; // optional filter: only titles holding every word are kept
  read: number; // videos read before the keyword dropped some
  status: "running" | "done" | "failed" | "stopped";
  message: string | null;
  rows: ScanRow[];
  errors: string[]; // one per input line that could not be read
  created_at: number;
  finished_at: number | null;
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
  title_fr: string | null;
  reason: string | null;
  uploader: string | null;
  duration: number | null;
  views: number | null;
  likes: number | null; // chỉ có ở video từ bảng xếp hạng
  pubdate: number | null; // giờ đăng gốc (giây Unix): bảng xếp hạng, kênh YouTube (RSS), Bilibili (trang video); có thể trống
  category: string | null; // chuyên mục Bilibili
  rank: number | null; // thứ hạng trong bảng
  thumbnail: string | null;
  score: number | null;
  first_seen: number;
  status: ClipStatus | "old"; // old = có sẵn lúc thêm nguồn (chỉ hiện trong trang tài khoản)
  project_id: number | null;
};

/** Skills (SKILL.md guides) on the machine that runs the engine: Claude opens the ones that fit what it writes. */
export type SkillRow = {
  id: string;
  name: string;
  description: string;
  manual: boolean; // its author wants it called by hand only, so it starts switched off
  on: boolean; // counts only while its group is on
  used: { n: number; at: number; project: number | null } | null;
};
export type SkillGroup = {
  id: string;
  kind: "set" | "folder" | "personal" | "account" | "plugin" | "builtin";
  title: string;
  path: string;
  on: boolean;
  skills: SkillRow[];
  // an installed set only
  repo?: string; // none: it came from a file
  licence?: string;
  restricted?: boolean; // its licence forbids commercial use
  at?: number;
};
/** A reference set the engine can download from its author's GitHub. */
export type SkillSet = { slug: string; repo: string; title: string; what: string; licence: string; restricted: boolean; installed: boolean };
export type SkillJob = { slug: string; title: string; status: "running" | "done" | "failed"; message: string; error: string | null };
export type SkillsView = { on: boolean; machine: string; active: number; groups: SkillGroup[]; catalogue: SkillSet[]; jobs: SkillJob[] };
export type SkillText = { id: string; name: string; path: string; text: string; files: string[] };

export type DriveStatus = {
  enabled: boolean;
  signed_in: boolean;
  client: boolean;
  folder: string;
  keep_local: boolean;
  files: number;
  bytes: number;
  account: { email?: string; used?: number | null; limit?: number | null };
  pending: boolean;
  sync: { running: boolean; freed: number; error: string; finished: number };
};

export type SettingValue = { value: string; secret: boolean; source: "settings" | "env" | "default" };
export type Settings = Record<string, SettingValue>;
/** A voice provider with a key (ElevenLabs or Gemini): voices can be listed and picked. */
export const hasVoiceProvider = (h?: { providers: { tts: string | null } }) =>
  h?.providers.tts === "elevenlabs" || h?.providers.tts === "gemini";

export type Voice = { id: string; name: string; labels: Record<string, string>; preview_url: string | null };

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
  const q = `token=${encodeURIComponent(token)}`;
  const dl = (key: string) => `/api/delogo/targets/${encodeURIComponent(key)}`;
  /** Tải file lên (multipart) bằng XHR để có tiến trình. */
  function upload(file: File, onProgress?: (pct: number) => void): Promise<DelogoTarget> {
    return new Promise((resolve, reject) => {
      const x = new XMLHttpRequest();
      x.open("POST", `${url}/api/delogo/uploads`);
      x.setRequestHeader("Authorization", `Bearer ${token}`);
      x.upload.onprogress = (e) => e.lengthComputable && onProgress?.(Math.round((100 * e.loaded) / e.total));
      x.onload = () => {
        let body: { detail?: string } & Partial<DelogoTarget> = {};
        try {
          body = JSON.parse(x.responseText);
        } catch {
          /* không phải JSON */
        }
        if (x.status >= 200 && x.status < 300) resolve(body as DelogoTarget);
        else reject(new ApiError(x.status, body.detail ?? x.statusText));
      };
      x.onerror = () => reject(new ApiError(0, t.common.noEngine));
      const form = new FormData();
      form.append("file", file);
      x.send(form);
    });
  }
  /** Gửi form multipart (công cụ lẻ) bằng XHR để có tiến trình tải file lên. */
  function postForm<T>(path: string, form: FormData, onProgress?: (pct: number) => void, signal?: AbortSignal): Promise<T> {
    return new Promise((resolve, reject) => {
      const x = new XMLHttpRequest();
      x.open("POST", url + path);
      signal?.addEventListener("abort", () => x.abort());
      x.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
      x.setRequestHeader("Authorization", `Bearer ${token}`);
      x.upload.onprogress = (e) => e.lengthComputable && onProgress?.(Math.round((100 * e.loaded) / e.total));
      x.onload = () => {
        let body: { detail?: string } = {};
        try {
          body = JSON.parse(x.responseText);
        } catch {
          /* không phải JSON */
        }
        if (x.status >= 200 && x.status < 300) resolve(body as T);
        else reject(new ApiError(x.status, body.detail ?? x.statusText));
      };
      x.onerror = () => reject(new ApiError(0, t.common.noEngine));
      x.send(form);
    });
  }
  return {
    /** Thêm file video có sẵn (tự tải từ Douyin hay nơi khác) làm nguồn. */
    uploadVideo: (file: File, onProgress?: (pct: number) => void, signal?: AbortSignal) => {
      const form = new FormData();
      form.append("file", file);
      return postForm<UploadedVideo>("/api/uploads", form, onProgress, signal);
    },
    logos: () => call<Logo[]>("GET", "/api/logos"),
    addLogo: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return postForm<Logo>("/api/logos", form);
    },
    deleteLogo: (id: string) => call<{ deleted: string }>("DELETE", `/api/logos/${encodeURIComponent(id)}`),
    /** Every call but skillText answers with the whole Skills page. */
    skills: () => call<SkillsView>("GET", "/api/skills"),
    skillText: (id: string) => call<SkillText>("GET", `/api/skills/read?id=${encodeURIComponent(id)}`),
    /** id: one skill or a whole group. */
    switchSkill: (id: string, on: boolean) => call<SkillsView>("PUT", "/api/skills", { id, on }),
    /** A GitHub repository is downloaded in the background (see `jobs`); a folder of the engine's machine is used where it is. */
    addSkills: (source: string) => call<SkillsView>("POST", "/api/skills", { source }),
    addAllSkills: () => call<SkillsView>("POST", "/api/skills", { all: true }),
    uploadSkills: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return postForm<SkillsView>("/api/skills/upload", form);
    },
    /** No slug: every installed set. */
    updateSkills: (slug?: string) => call<SkillsView>("POST", "/api/skills/update", { slug }),
    removeSkills: (group: string) => call<SkillsView>("DELETE", `/api/skills/${encodeURIComponent(group)}`),
    health: () => call<Health>("GET", "/api/health"),
    state: () => call<RefreshState>("GET", "/api/state"),
    trends: (source?: string) =>
      call<Trend[]>("GET", `/api/trends?hours=24${source ? `&source=${encodeURIComponent(source)}` : ""}`),
    refresh: () => call<{ started: boolean }>("POST", "/api/trends/refresh"),
    /** channel: id hồ sơ kênh, 0 = không dùng kênh, bỏ trống = kênh mặc định. */
    produce: (id: string, opts?: { links?: string[]; links_only?: boolean; channel?: number; template?: string }) =>
      call<{ project_id: number }>("POST", `/api/trends/${encodeURIComponent(id)}/produce`, opts),
    /** Video giải thích từ chủ đề tự do và / hoặc link video (Douyin, Bilibili, Facebook, YouTube…). */
    createTopic: (body: {
      topic: string;
      links: string[];
      links_only: boolean;
      duration: number;
      channel?: number;
      template?: string; // video template key; none = no template; empty = the channel's default
    }) =>
      call<{ project_id: number }>("POST", "/api/projects", body),
    /** Lồng tiếng Pháp một video; start / end (giây) bỏ trống = Motio tự chọn đoạn; whole = cả video, mọi độ dài. */
    createDub: (body: { link: string; start?: number; end?: number; whole?: boolean; channel?: number; template?: string }) =>
      call<{ project_id: number }>("POST", "/api/dubs", body),
    /** Clip: phân tích video dài ở nền (auto: Claude tự tạo luôn dự án cho từng khoảnh khắc). Đọc kết quả bằng clipperJob(). */
    clipperAnalyze: (body: { link: string; count?: number; auto?: boolean; channel?: number; template?: string }) =>
      call<ClipperJob>("POST", "/api/clipper/analyze", body),
    clipperJob: (id: string) => call<ClipperJob>("GET", `/api/clipper/${encodeURIComponent(id)}`),
    /** Mỗi clip đã chọn thành một dự án (xếp hàng làm lần lượt). */
    clipperExport: (body: { link: string; clips: Partial<ClipMoment>[]; duration?: number | null; channel?: number; template?: string }) =>
      call<{ project_ids: number[] }>("POST", "/api/clipper/export", body),
    /** Khung crop bám mặt cho một đoạn của video đã phân tích (Clip Studio); found = false: không thấy mặt, khung giữa hình. */
    clipperTrack: (jobId: string, body: { start: number; end: number }) =>
      call<{ crop: ClipCrop; found: boolean }>("POST", `/api/clipper/${encodeURIComponent(jobId)}/track`, body),
    /** Như trên cho dự án clip (đoạn đã lưu, hoặc start / end chưa lưu). Không lưu gì. */
    clipTrack: (id: number, body?: { start?: number; end?: number }) =>
      call<{ crop: ClipCrop; found: boolean }>("POST", `/api/projects/${id}/clip/track`, body ?? {}),
    /** Đổi đoạn / hook / khung crop / phụ đề của dự án clip. rerun: bước nên chạy lại bằng retry(). */
    setClip: (id: number, body: { start?: number; end?: number; hook?: string; crop?: ClipCrop; captions?: ClipCaptions }) =>
      call<{ project: ProjectDetail; rerun: RetryStep | null }>("PUT", `/api/projects/${id}/clip`, body),
    /** Video làm hoàn toàn bằng ảnh AI từ một chủ đề. */
    createAi: (body: {
      topic: string;
      duration: number;
      channel?: number;
      template?: string; // video template key; none = no template; empty = the channel's default
      clips?: number;
      review_shots?: boolean;
      cast?: string;
      same_face?: boolean;
    }) =>
      call<{ project_id: number }>("POST", "/api/ai", body),
    studioStyles: () => call<StudioStyles>("GET", "/api/studio/styles"),
    studioPreviewUrl: (id: string) => `${url}/api/studio/styles/${id}/preview?${q}`,
    /** Video Studio: vẽ bằng code theo một kiểu (hoặc để Claude chọn khi `style` trống). */
    createStudio: (body: { topic: string; duration: number; style?: string; channel?: number; template?: string }) =>
      call<{ project_id: number }>("POST", "/api/studio", body),
    /** Video AI: xin ảnh mới cho cảnh `index`; dựng lại bằng retry(id, "render") để làm ảnh đó. */
    redoScene: (id: number, index: number) => call<ScriptView>("POST", `/api/projects/${id}/scenes/${index}/redo`),
    shots: (id: number) => call<ShotsView>("GET", `/api/projects/${id}/shots`),
    redoShot: (id: number, index: number, prompt?: string) =>
      call<ShotsView>("POST", `/api/projects/${id}/shots/${index}/redo`, prompt === undefined ? undefined : { prompt }),
    redoFace: (id: number, index: number, look?: string) =>
      call<ShotsView>("POST", `/api/projects/${id}/shots/faces/${index}/redo`, look === undefined ? undefined : { look }),
    approveShot: (id: number, index: number, approved: boolean) =>
      call<ShotsView>("POST", `/api/projects/${id}/shots/${index}/approve`, { approved }),
    approveAllShots: (id: number, approved: boolean) =>
      call<ShotsView>("POST", `/api/projects/${id}/shots/approve-all`, { approved }),
    redoFailedShots: (id: number) => call<{ project_id: number }>("POST", `/api/projects/${id}/shots/redo-failed`),
    continueShots: (id: number) => call<{ project_id: number }>("POST", `/api/projects/${id}/shots/continue`),
    /** Lồng tiếng một video mới. */
    dubClip: (id: string, body: { channel?: number; template?: string; whole?: boolean; start?: number; end?: number }) =>
      call<{ project_id: number }>("POST", `/api/clips/${encodeURIComponent(id)}/dub`, body),
    /** Đổi đoạn lồng tiếng / khung làm mờ (blur: null = tắt). rerun: bước nên chạy lại bằng retry(). */
    /** Đặt âm lượng tiếng gốc (0..1); nếu đã có giọng đọc thì dựng lại video ngay, không đọc lại. */
    setSourceVolume: (id: number, volume: number) =>
      call<{ project: ProjectDetail; queued: boolean }>("PUT", `/api/projects/${id}/source-volume`, { volume }),
    /** Đặt khung / vùng giữ lại cho mọi nguồn (một mục mỗi nguồn); nếu đã có giọng đọc thì dựng lại video ngay. */
    setMasks: (id: number, sources: SourceMasks[]) =>
      call<{ project: ProjectDetail; queued: boolean }>("PUT", `/api/projects/${id}/masks`, { sources }),
    setEffects: (id: number, sources: SourceEffects[]) =>
      call<{ project: ProjectDetail; queued: boolean }>("PUT", `/api/projects/${id}/effects`, { sources }),
    updateDub: (
      id: number,
      body: {
        start?: number | null;
        end?: number | null;
        whole?: boolean;
        blur?: BlurBox | null;
        voices?: Record<string, string>;
      },
    ) =>
      call<{ project: ProjectDetail; rerun: RetryStep | null }>("PUT", `/api/projects/${id}/dub`, body),
    /** Thêm link nguồn (Douyin, X, …) rồi chạy lại từ bước tải video. */
    addLinks: (id: number, links: string[]) =>
      call<{ project_id: number; start: RetryStep }>("POST", `/api/projects/${id}/links`, { links }),
    categories: () => call<Category[]>("GET", "/api/categories"),
    watches: () => call<Watch[]>("GET", "/api/watches"),
    addWatch: (body: { target: string; site: Site }) => call<Watch>("POST", "/api/watches", body),
    patchWatch: (id: number, body: { name?: string; enabled?: boolean }) =>
      call<Watch>("PATCH", `/api/watches/${id}`, body),
    deleteWatch: (id: number) => call<{ deleted: number }>("DELETE", `/api/watches/${id}`),
    checkWatches: () => call<{ started: boolean }>("POST", "/api/watches/check"),
    scanOptions: () => call<ScanOptions>("GET", "/api/scan/options"),
    startScan: (body: { site: Site; mode: ScanMode; text: string; limit: number; keyword: string }) => call<ScanJob>("POST", "/api/scan", body),
    scan: (id: string) => call<ScanJob>("GET", `/api/scan/${id}`),
    /** The scan started last (null after an engine restart): the Scan screen shows it again when you come back. */
    latestScan: () => call<ScanJob | null>("GET", "/api/scan/latest"),
    stopScan: (id: string) => call<ScanJob>("POST", `/api/scan/${id}/stop`),
    /** Mọi video đã thấy của một tài khoản, mới đăng trước (không rõ ngày: cuối). */
    watchVideos: (id: number) => call<Clip[]>("GET", `/api/watches/${id}/videos`),
    checkWatch: (id: number) => call<{ started: boolean }>("POST", `/api/watches/${id}/check`),
    clips: (status: ClipStatus, watchId?: number) =>
      call<Clip[]>("GET", `/api/clips?status=${status}${watchId ? `&watch_id=${watchId}` : ""}`),
    clip: (id: string) => call<Clip>("GET", `/api/clips/${encodeURIComponent(id)}`),
    setClipStatus: (id: string, status: "new" | "hidden") =>
      call<Clip>("PATCH", `/api/clips/${encodeURIComponent(id)}`, { status }),
    /** Video giải thích từ một video mới; links_only = chỉ dùng video này, không tìm thêm YouTube / Bilibili. */
    produceClip: (
      id: string,
      body: { duration: number; links_only: boolean; channel?: number; template?: string; mute_voice?: boolean; topic?: string },
    ) =>
      call<{ project_id: number }>("POST", `/api/clips/${encodeURIComponent(id)}/produce`, body),
    projects: () => call<Project[]>("GET", "/api/projects"),
    /** Trang dự án có lọc (kênh, kiểu, trạng thái, tìm chữ) và "tải thêm" bằng `before`. */
    projectPage: (query: ProjectQuery) => {
      const qs = new URLSearchParams();
      for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== "") qs.set(k, String(v));
      return call<Project[]>("GET", `/api/projects?${qs}`);
    },
    projectCounts: () => call<ProjectCounts>("GET", "/api/projects/counts"),
    /** Ẩn / hiện lại một tin hot chưa làm. */
    hideTrend: (id: string, hidden: boolean) =>
      call<{ id: string; hidden: boolean }>("PATCH", `/api/trends/${encodeURIComponent(id)}`, { hidden }),
    project: (id: number) => call<ProjectDetail>("GET", `/api/projects/${id}`),
    rerender: (id: number) => call<{ project_id: number }>("POST", `/api/projects/${id}/rerender`),
    /** Xoá dự án và thư mục của nó; bài đã gửi Postiz vẫn ở Postiz. */
    deleteProject: (id: number) => call<{ deleted: number }>("DELETE", `/api/projects/${id}`),
    script: (id: number) => call<ScriptView>("GET", `/api/projects/${id}/script`),
    /** Lưu kịch bản; dựng lại bằng retry(id, "voice"). */
    saveScript: (id: number, script: Script) => call<ScriptView>("PUT", `/api/projects/${id}/script`, script),
    /** Chạy lại từ `start`; bỏ trống = chạy tiếp từ bước bị lỗi, giữ kết quả đã có. */
    retry: (id: number, start?: RetryStep) =>
      call<{ project_id: number; start: RetryStep }>("POST", `/api/projects/${id}/retry`, start ? { start } : {}),
    /** Duyệt dự án đang chờ: kịch bản → đọc giọng và dựng; video → gửi Postiz theo kênh (send=false: không gửi). */
    approve: (id: number, send = true) =>
      call<{ project_id: number; review: Review }>("POST", `/api/projects/${id}/approve`, { send }),
    templates: () => call<VideoTemplate[]>("GET", "/api/templates"),
    createTemplate: (body: TemplateInput) => call<VideoTemplate>("POST", "/api/templates", body),
    updateTemplate: (key: string, body: TemplateInput) => call<VideoTemplate>("PUT", `/api/templates/${key}`, body),
    deleteTemplate: (key: string) => call<{ deleted: string }>("DELETE", `/api/templates/${key}`),
    /** The template as a plain object to share (importTemplate takes it back as text). */
    exportTemplate: (key: string) => call<Record<string, unknown>>("GET", `/api/templates/${key}/export`),
    importTemplate: (json_text: string) => call<VideoTemplate>("POST", "/api/templates/import", { json_text }),
    /** A look drawn on the sample frame, without saving anything: the /media path of the picture. */
    previewLook: (look: Look) => call<{ preview: string }>("POST", "/api/templates/preview", { look }),
    /** Put a template (key null = the classic look) on a video; if its voice is made the video is rendered again. */
    setProjectTemplate: (id: number, key: string | null) =>
      call<{ project: ProjectDetail; queued: boolean }>("PUT", `/api/projects/${id}/template`, { key }),
    saveProjectTemplate: (id: number, name: string) => call<VideoTemplate>("POST", `/api/projects/${id}/template/save`, { name }),
    channels: () => call<Channel[]>("GET", "/api/channels"),
    createChannel: (body: ChannelInput) => call<Channel>("POST", "/api/channels", body),
    updateChannel: (id: number, body: ChannelInput) => call<Channel>("PUT", `/api/channels/${id}`, body),
    deleteChannel: (id: number) => call<{ deleted: number }>("DELETE", `/api/channels/${id}`),
    voices: (provider = "") => call<Voice[]>("GET", `/api/voices${provider ? `?provider=${provider}` : ""}`),
    postizChannels: () => call<PostizChannel[]>("GET", "/api/postiz/channels"),
    /** Gửi lại video đã xong sang Postiz đúng như kênh của dự án cài đặt (chế độ, giờ đăng, bản 16:9). */
    resend: (id: number) => call<{ sent: boolean; error: string | null }>("POST", `/api/projects/${id}/resend`),
    publish: (id: number, body: { channels: string[]; mode: PublishMode; date?: string; version?: VideoVersion }) =>
      call<Omit<PublishRecord, "at">>("POST", `/api/projects/${id}/publish`, body),
    delogoUploads: () => call<DelogoUpload[]>("GET", "/api/delogo/uploads"),
    delogoUpload: upload,
    delogoTarget: (key: string) => call<DelogoTarget>("GET", dl(key)),
    /** Lấy khung hình ở giây `at` (bỏ trống = 10 % độ dài) để vẽ khung. */
    delogoFrame: (key: string, at?: number) => call<DelogoTarget>("POST", `${dl(key)}/frame`, { at: at ?? null }),
    delogoDetect: (key: string) => call<{ boxes: DelogoBox[]; note: string | null }>("POST", `${dl(key)}/detect`),
    /** scope bỏ trống: nguồn dự án = đoạn video final dùng, file tải lên = cả video. */
    delogoRun: (key: string, boxes: DelogoBox[], scope?: DelogoScope, span?: Span) =>
      call<DelogoTarget>("POST", `${dl(key)}/run`, { boxes, scope, start: span?.[0], end: span?.[1] }),
    /** Bỏ bản đã xoá logo: nguồn dự án quay về video gốc. */
    delogoCancel: (key: string) => call<DelogoTarget>("POST", `${dl(key)}/cancel`),
    delogoRestore: (key: string) => call<DelogoTarget>("DELETE", `${dl(key)}/result`),
    delogoDelete: (key: string) => call<{ deleted: string }>("DELETE", dl(key)),
    stats: () => call<Stats>("GET", "/api/stats"),
    toolJobs: () => call<ToolJob[]>("GET", "/api/tools/jobs"),
    /** fields: ô chữ của công cụ; files: file tải lên (`file` video / âm thanh, `subs` .srt / .vtt). */
    startTool: (
      kind: ToolKind,
      fields: Record<string, string>,
      files: { file?: File; subs?: File } = {},
      onProgress?: (pct: number) => void,
    ) => {
      const form = new FormData();
      for (const [k, v] of Object.entries(fields)) if (v !== "") form.append(k, v);
      if (files.file) form.append("file", files.file);
      if (files.subs) form.append("subs", files.subs);
      return postForm<ToolJob>(`/api/tools/${kind}`, form, onProgress);
    },
    cancelTool: (id: string) => call<ToolJob>("POST", `/api/tools/jobs/${id}/cancel`),
    deleteToolJob: (id: string) => call<{ deleted: string }>("DELETE", `/api/tools/jobs/${id}`),
    settings: () => call<Settings>("GET", "/api/settings"),
    saveSettings: (changes: Record<string, string | boolean | null>) => call<Settings>("PUT", "/api/settings", changes),
    testSlack: () => call<{ sent: boolean }>("POST", "/api/notify/test"),
    drive: () => call<DriveStatus>("GET", "/api/drive"),
    driveSignIn: () => call<{ code: string; url: string; interval: number; expires_in: number }>("POST", "/api/drive/sign-in"),
    driveSignInCheck: () => call<{ state: "pending" | "ok" | "denied" | "expired" }>("POST", "/api/drive/sign-in/check"),
    driveSignOut: () => call<DriveStatus>("POST", "/api/drive/sign-out"),
    driveSync: () => call<{ started: boolean }>("POST", "/api/drive/sync"),
    mediaUrl: (rel: string, bust?: number) => `${url}/media/${rel}?${q}${bust ? `&v=${bust}` : ""}`,
    /** A still of a project's finished video at `sec` (the timeline's pictures); `bust` = the project's updated_at. */
    frameUrl: (id: number, sec: number, bust?: number, width = 160) =>
      `${url}/api/projects/${id}/frame?${q}&t=${sec.toFixed(1)}&w=${width}${bust ? `&v=${bust}` : ""}`,
    eventsUrl: (id: number) => `${url}/api/projects/${id}/events?${q}`,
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
