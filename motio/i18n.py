"""Engine messages the app shows (errors, scan progress, the connector's sign-in page) in the UI language.

English is the default. The app saves its language as `UI_LANG` (en | vi) in the engine settings.
Write every message in English with `{named}` fields, wrap it in `tr()`, and add its Vietnamese to `VI`:
`tests/test_i18n.py` fails when one is missing.
"""
from . import settings

LANGS = ("en", "vi")


def lang() -> str:
    """UI_LANG from the settings / env, read at call time. Anything else means English."""
    value = (settings.get("UI_LANG") or "").strip().lower()
    return value if value in LANGS else "en"


def tr(msg: str, **fields) -> str:
    """The message in the UI language, with its {fields} filled in."""
    if lang() == "vi":
        msg = VI.get(msg, msg)
    return msg.format(**fields) if fields else msg


VI = {
    # the engine (__main__.py)
    "Another Motio engine is already using {folder}. Close the other one first, or point this app at it in "
    "Settings → App & engine.":
        "Một engine Motio khác đang dùng {folder}. Hãy đóng engine kia trước, hoặc trỏ app này vào nó ở "
        "Cài đặt → App & engine.",
    # dubbing a film (dub.py, asr.py, separate.py, tts.py, llm.py)
    "Dub not found": "Không thấy bản lồng tiếng",
    "Each part lasts 10 s to {n} min": "Mỗi đoạn dài từ 10 giây đến {n} phút",
    "File not found": "Không có file",
    "Could not reach ElevenLabs: {error}": "Không kết nối được ElevenLabs: {error}",
    "Transcription did not finish after {minutes} min: restart Motio, then continue the dub":
        "Bóc lời chưa xong sau {minutes} phút: hãy khởi động lại Motio rồi chạy tiếp bản lồng tiếng",
    "Listening to the film ({engine}): a long film takes a while":
        "Đang nghe lời thoại của phim ({engine}): phim dài thì mất một lúc",
    "The listening model {name} did not download correctly (checksum): try again":
        "Model nghe {name} tải về bị lỗi (sai mã kiểm tra): hãy thử lại",
    "Could not download the listening model {name}: {error}": "Không tải được model nghe {name}: {error}",
    "The listening program tinyasr is missing from this engine: update Motio, or build it with tools/build_asr.py":
        "Engine này thiếu chương trình nghe tinyasr: hãy cập nhật Motio, hoặc dựng nó bằng tools/build_asr.py",
    "tinyasr failed: {error}": "tinyasr bị lỗi: {error}",
    "tinyasr cannot listen to {lang} yet: set the dub's listening engine to Whisper":
        "tinyasr chưa nghe được tiếng {lang}: hãy chọn Whisper làm bộ nghe trong phần lồng tiếng của Cài đặt",
    "ElevenLabs is reading {n} French lines": "ElevenLabs đang đọc {n} câu tiếng Pháp",
    "Placing the French lines": "Đặt các câu tiếng Pháp vào đúng chỗ",
    "Making the dubbed film: {length}": "Đang dựng phim đã lồng tiếng: {length}",
    "Paste one link to the film (https://…)": "Dán một link tới bộ phim (https://…)",
    "Unknown step: {step}": "Không có bước này: {step}",
    "Waiting for its turn": "Đang chờ tới lượt",
    "Stop the dub before deleting it": "Dừng bản lồng tiếng trước khi xoá",
    "Stopped": "Đã dừng",
    "The film's file is missing: run the dub again from Download": "Không còn file phim: chạy lại từ bước Tải",
    "Downloading the film": "Đang tải phim",
    "The downloaded file has no picture": "File tải về không có hình",
    "Downloaded: {w}×{h}, {length}": "Đã tải: {w}×{h}, {length}",
    "Google Drive is not signed in: the original film stays only on this computer":
        "Chưa đăng nhập Google Drive: bản gốc chỉ nằm trên máy này",
    "The original is already in Google Drive: {folder}": "Bản gốc đã có trên Google Drive: {folder}",
    "Sending the original film to Google Drive": "Đang đưa bản gốc lên Google Drive",
    "Original film in Google Drive: {folder}": "Bản gốc đã lên Google Drive: {folder}",
    "The film has no sound: there is nothing to dub": "Phim không có tiếng: không có gì để lồng",
    "No speech found in this film: there is nothing to dub":
        "Không nghe thấy lời thoại nào trong phim: không có gì để lồng",
    "Transcribed: {n} lines in {lang}": "Đã bóc lời: {n} câu tiếng {lang}",
    "Claude is translating lines {a}–{b} of {n}": "Claude đang dịch câu {a}–{b} trên {n} câu",
    "Claude returned no French lines": "Claude không trả dòng tiếng Pháp nào",
    "The dub has no French line to read": "Bản lồng tiếng không có dòng tiếng Pháp nào để đọc",
    "Voice read: {n} lines, {voices} voices": "Đã đọc giọng: {n} câu, {voices} giọng",
    "Separating the original voices from the music and sound effects": "Tách giọng gốc khỏi nhạc nền và tiếng động",
    "ffmpeg could not read the audio: {error}": "ffmpeg không đọc được âm thanh: {error}",
    "{n} French lines have no voice yet: run the dub again from Voice":
        "{n} câu tiếng Pháp chưa có giọng: chạy lại từ bước Giọng",
    "Mixed: {n} lines placed, {fast} read faster, {late} start late":
        "Đã ghép: {n} câu đặt vào chỗ, {fast} câu đọc nhanh hơn, {late} câu vào trễ",
    "The subtitle box must be inside the picture, 2 to 50 % of its height":
        "Khung che phụ đề phải nằm trong hình, cao 2 đến 50 % chiều cao",
    "ffmpeg failed: {error}": "ffmpeg lỗi: {error}",
    "Drawing {n} French captions": "Đang vẽ {n} phụ đề tiếng Pháp",
    "Wait for the dub to stop before changing it": "Chờ bản lồng tiếng dừng rồi mới sửa",
    "A part lasts {lo} s to {hi} min": "Một đoạn dài từ {lo} giây đến {hi} phút",
    "Part format must be one of {choices}": "Khổ của đoạn phải là một trong {choices}",
    "At most {n} parts": "Tối đa {n} đoạn",
    "The dub has no French line yet": "Bản lồng tiếng chưa có câu tiếng Pháp nào",
    "Make the dubbed film first, then cut it": "Dựng xong phim lồng tiếng trước, rồi mới cắt",
    "Add a part first": "Thêm một đoạn trước đã",
    "This dub is already running": "Bản lồng tiếng này đang chạy",
    "Motio stopped while this dub was running: continue it": "Motio đã tắt khi bản lồng tiếng đang chạy: hãy chạy tiếp",
    "Dubbed": "Đã lồng tiếng",
    "Film dubbed": "Đã lồng tiếng xong cả phim",
    "The French lines are missing: run the dub again from Translate":
        "Không còn các câu tiếng Pháp: chạy lại từ bước Dịch",
    "Downloading the voice separation AI model (67 MB, first dub only)":
        "Tải mô hình AI tách giọng (67 MB, chỉ lần lồng tiếng đầu tiên)",
    "The voice is not mixed yet: run the dub again from Mix": "Giọng chưa được ghép: chạy lại từ bước Ghép",
    "The subtitle box needs a top and a height": "Khung che phụ đề cần vị trí trên và chiều cao",
    "{n} lines changed": "Đã sửa {n} câu",
    "Voices must map each speaker to a voice": "Giọng phải gán cho từng người nói",
    "Voices changed": "Đã đổi giọng",
    "Caption size must be one of {choices}": "Cỡ phụ đề phải là một trong {choices}",
    "A part needs a start and an end": "Một đoạn cần điểm đầu và điểm cuối",
    "Stopped at {step}": "Dừng ở bước {step}",
    "Failed": "Lỗi",
    "{step} failed: {error}": "Bước {step} lỗi: {error}",
    "Could not separate the original voices ({error}): keeping the original sound quietly under the French voice":
        "Không tách được giọng gốc ({error}): giữ tiếng gốc nhỏ dưới giọng Pháp",
    "Mixing the voice and the background: {done} of {total}": "Đang ghép giọng với nền: {done} trên {total}",
    "Unknown line: {i}": "Không có câu này: {i}",
    "Box over the old subtitles: {where}": "Khung che phụ đề gốc: {where}",
    "Box over the old subtitles turned off": "Đã tắt khung che phụ đề gốc",
    "A caption colour is written #RRGGBB, not {value}": "Màu phụ đề viết dạng #RRGGBB, không phải {value}",
    "Outline must be one of {choices}": "Viền chữ phải là một trong: {choices}",
    "Translation style must be among {choices}": "Văn phong lời dịch phải nằm trong: {choices}",
    "Translation style changed: translate again to use it": "Đã đổi văn phong: dịch lại để dùng văn phong mới",
    "The sound settings are a list of values": "Phần âm thanh phải là một danh sách giá trị",
    "{name} must be a number": "{name} phải là một số",
    "{name} goes from {lo} to {hi}": "{name} đi từ {lo} đến {hi}",
    "Sound changed": "Đã đổi âm thanh",
    "The logo must be a picture under 20 MB": "Logo phải là một ảnh dưới 20 MB",
    "The logo must be a picture (PNG, JPG, WebP)": "Logo phải là một ảnh (PNG, JPG, WebP)",
    "The logo settings are a list of values": "Phần logo phải là một danh sách giá trị",
    "The logo goes in one corner: {choices}": "Logo đặt ở một góc: {choices}",
    "Add your logo picture first": "Hãy thêm ảnh logo của anh trước",
    "Logo turned on": "Đã bật logo",
    "Logo turned off": "Đã tắt logo",
    "The subtitle box is one of {choices}": "Khung che là một trong: {choices}",
    "A logo box must be inside the picture and smaller than 60 % of it":
        "Khung logo phải nằm trong hình và nhỏ hơn 60 % hình",
    "At most {n} boxes": "Tối đa {n} khung",
    "FFmpeg could not read the video: {error}": "FFmpeg không đọc được video: {error}",
    "Invalid box": "Khung không hợp lệ",
    "Logo of the source covered: {n} boxes": "Xoá logo của phim gốc: {n} khung",
    "Logo of the source no longer covered": "Đã thôi xoá logo của phim gốc",
    "Look for subtitles or logos": "Chỉ tìm được phụ đề hoặc logo",
    "No burned-in subtitles found: draw the box yourself": "Không thấy phụ đề in sẵn: anh tự đặt khung nhé",
    "No static logo found: draw a box by hand": "Không thấy logo đứng yên: anh tự vẽ khung nhé",
    "The logo boxes are a list": "Các khung logo phải là một danh sách",
    "The picture barely moves, so the logo can't be told apart from it: draw a box by hand":
        "Hình gần như đứng yên nên không tách được logo: anh tự vẽ khung nhé",
    "Too few spoken lines to find the old subtitles: draw the box yourself":
        "Quá ít câu thoại để tìm phụ đề gốc: anh tự đặt khung nhé",
    "Too many static details (fixed frame, black bars…): draw a box by hand":
        "Quá nhiều chi tiết đứng yên (khung cố định, viền đen…): anh tự vẽ khung nhé",
    "Video is too short to detect the logo: draw a box by hand": "Video quá ngắn để tìm logo: anh tự vẽ khung nhé",
    "Check the French lines, then read the voice ({credits} ElevenLabs credits)":
        "Xem lại các câu tiếng Pháp, rồi bấm đọc giọng ({credits} credit ElevenLabs)",
    "Translated: {n} French lines, {chars} characters": "Đã dịch: {n} câu tiếng Pháp, {chars} ký tự",
    "Read {done} of {n} French lines": "Đã đọc {done} trên {n} câu tiếng Pháp",
    "Invalid JSON after {n} attempts: {error}": "JSON không hợp lệ sau {n} lần: {error}",
    "No Anthropic API key: add one in Settings → Dubbing":
        "Chưa có khoá Anthropic API: thêm trong Cài đặt → Lồng tiếng",
    "Claude declined this request: change the topic or the source and try again":
        "Claude từ chối yêu cầu này: đổi chủ đề hoặc nguồn rồi thử lại",
    "Claude ran out of tokens before answering": "Claude hết token trước khi trả lời",
    "No JSON found in the reply: {text}": "Không thấy JSON trong câu trả lời: {text}",
    "The Anthropic API key was refused: check it in Settings → Dubbing":
        "Anthropic từ chối khoá API: kiểm tra lại trong Cài đặt → Lồng tiếng",
    "The Anthropic API key cannot use {model}": "Khoá Anthropic API không dùng được model {model}",
    "Unknown Claude model: {model}": "Không có model Claude này: {model}",
    "Anthropic API rate limit reached: try again in a minute":
        "Anthropic API đang giới hạn tốc độ: thử lại sau một phút",
    "Could not reach the Anthropic API: check the internet connection":
        "Không kết nối được Anthropic API: kiểm tra mạng",
    "Anthropic API error {code}: {error}": "Anthropic API lỗi {code}: {error}",
    "The downloaded voice separation model is not the version Motio needs (sha256 mismatch)":
        "Mô hình tách giọng tải về không đúng phiên bản Motio cần (sha256 không khớp)",
    "The source has no audio in this part": "Đoạn nguồn này không có âm thanh",
    "Could not download the voice separation AI model ({error})": "Không tải được mô hình AI tách giọng ({error})",
    "The voice separation model was corrupt and has been deleted: {error}":
        "Mô hình tách giọng bị hỏng và đã bị xoá: {error}",
    "The ElevenLabs account has no voices": "Tài khoản ElevenLabs không có giọng nào",
    "No ElevenLabs API key: add one in Settings → Dubbing":
        "Chưa có khoá ElevenLabs: thêm trong Cài đặt → Lồng tiếng",
    "ElevenLabs refused the API key: check it in Settings → Dubbing":
        "ElevenLabs từ chối khoá API: kiểm tra lại trong Cài đặt → Lồng tiếng",
    "ElevenLabs could not read the line “{text}”: {error}": "ElevenLabs không đọc được câu “{text}”: {error}",
    # market (trending by country) and the YouTube API
    "Facebook showed no Reel (your cookies may have expired)":
        "Facebook không hiện Reel nào (cookie của bạn có thể đã hết hạn)",
    "Facebook Reels need a Facebook login: set a cookies.txt (a second account is safer) in Settings → Advanced":
        "Reels Facebook cần đăng nhập Facebook: đặt cookies.txt (nên dùng tài khoản phụ) trong "
        "Cài đặt → Nâng cao",
    "Unknown country: {country}": "Không có quốc gia này: {country}",
    "Google Trends sent something unreadable: {error}": "Google Trends gửi về dữ liệu không đọc được: {error}",
    "Google Trends has no list for {country}": "Google Trends không có danh sách cho {country}",
    "Could not reach Google Trends: {error}": "Không kết nối được Google Trends: {error}",
    "Google Trends answered {status}": "Google Trends trả lời {status}",
    "Unknown YouTube category: {category}": "Không có chuyên mục YouTube này: {category}",
    "TikTok Creative Center showed no hashtag for {country} (it may block this connection or have changed its page)":
        "TikTok Creative Center không hiện hashtag nào cho {country} (có thể nó chặn mạng này hoặc đã đổi trang)",
    "TikTok trending needs Google Chrome, Chromium or Edge installed":
        "Trending TikTok cần cài Google Chrome, Chromium hoặc Edge",
    "TikTok Creative Center failed: {error}": "Đọc TikTok Creative Center lỗi: {error}",
    "The YouTube API said: {reason}": "YouTube API báo: {reason}",
    "Could not reach the YouTube API: {error}": "Không kết nối được YouTube API: {error}",
    "YouTube trending needs a YouTube API key: add one in Settings → General":
        "Trending YouTube cần khoá YouTube API: thêm trong Cài đặt → Chung",
    # API errors
    "Missing or invalid token": "Sai hoặc thiếu token",
    "Source not found": "Không có nguồn này",
    "Video not found": "Không có video này",
    # Google Drive (motio/drive.py)
    "Google Drive is not signed in: add the client ID and secret, then sign in in Settings":
        "Chưa đăng nhập Google Drive: nhập client ID và secret rồi đăng nhập trong Cài đặt",
    "Could not connect to Google: {error}": "Không kết nối được tới Google: {error}",
    "Google refused the saved sign-in ({error}): sign in again in Settings":
        "Google từ chối lần đăng nhập đã lưu ({error}): hãy đăng nhập lại trong Cài đặt",
    "Google Drive error {status}: {error}": "Google Drive báo lỗi {status}: {error}",
    "Fill in the Google client ID and secret first": "Hãy nhập client ID và secret của Google trước",
    "Google refused the sign-in ({error})": "Google từ chối đăng nhập ({error})",
    "Google gave no refresh token: remove Motio at myaccount.google.com/permissions and sign in again":
        "Google không trả refresh token: hãy gỡ Motio ở myaccount.google.com/permissions rồi đăng nhập lại",
    "Drive's copy of {name} does not match the file; kept it here":
        "Bản của {name} trên Drive không khớp với file; đã giữ lại bản trên máy",
    "Only videos not made yet can be hidden or shown again": "Chỉ ẩn hoặc hiện lại được video chưa làm",
    # config
    "{name} not found": "Không tìm thấy {name}",
    # search, settings, watch
    "Invalid link: {url}": "Link không hợp lệ: {url}",
    "At most {n} links": "Tối đa {n} link",
    "yt-dlp did not create a file for {url}": "yt-dlp không tạo file cho {url}",
    "Unknown settings: {keys}": "Khoá không hợp lệ: {keys}",
    "{key} must be an integer ≥ 0": "{key} phải là số nguyên ≥ 0",
    "UI_LANG must be one of {choices}": "UI_LANG phải là một trong {choices}",
    "Language must be one of {choices}": "Ngôn ngữ phải là một trong {choices}",
    "Posted within must be one of {choices} days": "Khoảng ngày đăng phải là một trong {choices} ngày",
    "Search within must be one of {choices} days": "Khoảng tìm phải là một trong {choices} ngày",
    "A scan reads at most {n} videos per line": "Mỗi dòng quét tối đa {n} video",
    "Wait for this scan to finish": "Đợi lượt quét này xong đã",
    "These lines have no more videos to read": "Các dòng này không còn video nào để đọc",
    # followed sources (watch.py)
    "lang must be fr or de": "Ngôn ngữ phải là fr hoặc de",
    "This is a link to a single video: paste a channel or playlist link":
        "Đây là link một video: dán link kênh hoặc playlist",
    "Only YouTube channels and playlists, Bilibili spaces, Facebook Pages, TikTok / Douyin accounts, TikTok hashtags "
    "or search keywords can be followed":
        "Chỉ theo dõi được kênh, playlist YouTube, không gian Bilibili, Page Facebook, tài khoản TikTok / Douyin, "
        "hashtag TikTok hoặc từ khoá tìm",
    "Motio no longer reads {site}: remove this source": "Motio không đọc {site} nữa: hãy xoá nguồn này",
    "A Facebook Page needs your own Facebook login: set a cookies.txt (or a browser) in Settings → Advanced":
        "Page Facebook cần chính tài khoản Facebook của bạn: đặt file cookies.txt (hoặc trình duyệt) ở Cài đặt → "
        "Nâng cao",
    "Facebook showed no video on this Page (your cookies may have expired)":
        "Facebook không trả video nào trên Page này (có thể cookie của bạn đã hết hạn)",
    "A TikTok hashtag is one word, like #nauan": "Hashtag TikTok là một từ, ví dụ #nauan",
    "TikTok needs Google Chrome, Chromium or Edge installed": "Đọc TikTok cần cài Google Chrome, Chromium hoặc Edge",
    "TikTok page failed: {error}": "Đọc trang TikTok lỗi: {error}",
    "Not a TikTok account: {text}": "Không phải tài khoản TikTok: {text}",
    "TikTok showed no video for this account (private, empty, or it changed its page)":
        "TikTok không trả video nào cho tài khoản này (riêng tư, chưa có video, hoặc TikTok đã đổi trang)",
    "TikTok showed no video for this hashtag (it may have changed its page)":
        "TikTok không trả video nào cho hashtag này (có thể TikTok đã đổi trang)",
    "TikTok's trending hashtags for {country} ({tags}) had no recent video in its language":
        "Các hashtag TikTok đang hot ở {country} ({tags}) không có video mới nào bằng tiếng của nước đó",
    "Facebook search needs Google Chrome, Chromium or Edge installed":
        "Tìm trên Facebook cần cài Google Chrome, Chromium hoặc Edge",
    "Facebook search failed: {error}": "Tìm trên Facebook lỗi: {error}",
    "Facebook showed no video for this search (it may have changed its page)":
        "Facebook không trả video nào cho từ khoá này (có thể Facebook đã đổi trang)",
    "Bilibili blocks requests without a login: pick a browser or set a cookie file in Settings → Advanced":
        "Bilibili chặn khi chưa đăng nhập: chọn trình duyệt hoặc đặt file cookie ở Cài đặt → Nâng cao",
    "Cookie file not found: {path}": "Không thấy file cookie: {path}",
    "Not a cookies.txt file (Netscape format): {path}": "Không phải file cookies.txt (định dạng Netscape): {path}",
    "Paste a channel / playlist link or enter search keywords": "Dán link kênh / playlist hoặc nhập từ khoá tìm",
    "Search works only on YouTube, Bilibili or Facebook, not {site}":
        "Chỉ tìm được trên YouTube, Bilibili hoặc Facebook, không phải {site}",
    "This source is already in the list": "Nguồn này đã có trong danh sách",
    "Following is for accounts: paste an account, channel or playlist link. Search keywords in Scan.":
        "Đang theo dõi chỉ dành cho tài khoản: dán link tài khoản, kênh hoặc playlist. Từ khoá thì tìm ở Quét.",
    "At most {n} sources": "Tối đa {n} nguồn",
    "Unknown Bilibili trending list: {target}": "Không có bảng xếp hạng Bilibili này: {target}",
    "Could not reach Bilibili: {error}": "Không kết nối được Bilibili: {error}",
    "Bilibili no longer updates this ranking: follow a tag or the popular list instead":
        "Bilibili không còn cập nhật bảng xếp hạng này: hãy theo dõi một tag hoặc danh sách phổ biến",
    "Bilibili blocked the request ({code}): try again later": "Bilibili chặn yêu cầu ({code}): thử lại sau",
    "Bilibili returned an error: {error}": "Bilibili báo lỗi: {error}",
    "Unknown Douyin list: {target}": "Không có danh sách Douyin này: {target}",
    "Douyin returned an error: {error}": "Douyin báo lỗi: {error}",
    "Douyin gave no videos (its feed may want a login from this network)":
        "Douyin không trả video nào (có thể trang chủ của họ đòi đăng nhập từ mạng này)",
    "Starting…": "Đang bắt đầu…",
    "SOURCE_QUALITY must be one of {choices}": "SOURCE_QUALITY phải là một trong: {choices}",
    # downloads (search.py)
    "Douyin asks for fresh browser cookies to download this. Download the video yourself and add the file, or set a "
    "cookies file in Settings":
        "Douyin yêu cầu cookie trình duyệt còn mới để tải video này. Hãy tự tải video rồi thêm file vào, hoặc đặt "
        "file cookie trong Cài đặt",
    "Could not connect to Douyin. Check your internet connection (or VPN, proxy, DNS filter), then try again":
        "Không kết nối được tới Douyin. Hãy kiểm tra mạng (hoặc VPN, proxy, bộ lọc DNS) rồi thử lại",
    # Douyin through f2 (douyin.py), Scan (scan.py)
    "This Douyin video was removed": "Video Douyin này đã bị xoá",
    "This Douyin video is private or restricted": "Video Douyin này ở chế độ riêng tư hoặc bị hạn chế",
    "Douyin did not give a video for this link ({reason})": "Douyin không trả video cho link này ({reason})",
    "This Douyin post is photos, not a video": "Bài Douyin này là ảnh, không phải video",
    "This video is larger than {mb} MB": "Video này lớn hơn {mb} MB",
    # Chinese sites besides Bilibili and Douyin (platforms.py, haokan.py, feeds.py)
    "{site} cannot be downloaded by Motio (it blocks scripts and yt-dlp has no support). Download the video yourself "
    "and add the file":
        "Motio không tải được video từ {site} (trang chặn công cụ tự động, yt-dlp không hỗ trợ). Hãy tự tải video "
        "rồi thêm file vào",
    "Xiaohongshu did not give a video for this link. Paste the full link with its xsec_token (copy it from the "
    "address bar), or the share link (xhslink.com)":
        "Xiaohongshu không trả video cho link này. Hãy dán link đầy đủ có xsec_token (copy từ thanh địa chỉ), hoặc "
        "link chia sẻ (xhslink.com)",
    "{site} gave no video for this link. The post may have only pictures, or the site wants a browser session "
    "(a cookies file or a browser in Settings)":
        "{site} không trả video cho link này. Bài có thể chỉ có ảnh, hoặc trang cần phiên trình duyệt (file cookie "
        "hoặc trình duyệt trong Cài đặt)",
    "This post has no video, only pictures: {url}": "Bài này không có video, chỉ có ảnh: {url}",
    "Xigua asks for a browser session to download this, and the video is not on Douyin either. Set a cookies file "
    "or a browser in Settings, or download the video yourself and add the file":
        "Xigua yêu cầu phiên trình duyệt để tải video này, và video cũng không có trên Douyin. Hãy đặt file cookie "
        "hoặc trình duyệt trong Cài đặt, hoặc tự tải video rồi thêm file vào",
    "{site} asks for a browser session to download this. Set a cookies file or a browser in Settings, or download "
    "the video yourself and add the file":
        "{site} yêu cầu phiên trình duyệt để tải video này. Hãy đặt file cookie hoặc trình duyệt trong Cài đặt, hoặc "
        "tự tải video rồi thêm file vào",
    "Haokan did not give an address for this video": "Haokan không trả địa chỉ cho video này",
    "Could not connect to Haokan. Check your internet connection (or VPN, proxy, DNS filter), then try again":
        "Không kết nối được tới Haokan. Hãy kiểm tra mạng (hoặc VPN, proxy, bộ lọc DNS) rồi thử lại",
    "Haokan has no such video (removed, private or the link is wrong)":
        "Haokan không có video này (đã xoá, riêng tư hoặc link sai)",
    "Haokan sent a page, not a video": "Haokan trả về một trang web chứ không phải video",
    "Haokan sent an empty file": "Haokan trả về file rỗng",
    "Unknown trending list: {target}": "Không có bảng xếp hạng này: {target}",
    "Could not reach {site}: {error}": "Không kết nối được {site}: {error}",
    "{site} returned an error: {error}": "{site} trả về lỗi: {error}",
    "AcFun returned an error: {error}": "AcFun trả về lỗi: {error}",
    "Pear Video returned an error: {error}": "Pear Video trả về lỗi: {error}",
    "Could not download from Haokan: {error}": "Không tải được từ Haokan: {error}",
    "Haokan link without a video id: use the https://haokan.baidu.com/v?vid=… link":
        "Link Haokan không có mã video: hãy dùng link dạng https://haokan.baidu.com/v?vid=…",
    "Could not connect to Bilibili. Check your internet connection (or VPN, proxy, DNS filter), then try again":
        "Không kết nối được tới Bilibili. Hãy kiểm tra mạng (hoặc VPN, proxy, bộ lọc DNS) rồi thử lại",
    "Bilibili sent a page, not a video": "Bilibili trả về một trang web chứ không phải video",
    "Bilibili sent an empty file": "Bilibili trả về file rỗng",
    "Bilibili does not give this video to a guest (paid, a film or a series)":
        "Bilibili không cho khách tải video này (trả phí, phim hoặc series)",
    "Bilibili did not give an address for this video": "Bilibili không trả địa chỉ cho video này",
    "Bilibili has no part {n} in this video": "Video Bilibili này không có phần {n}",
    "Could not download from Bilibili: {error}": "Không tải được từ Bilibili: {error}",
"Not a {site} account link or id: {text}": "Không phải link hay mã tài khoản {site}: {text}",
    "Reading an account works on Douyin only (and on YouTube, Bilibili, TikTok, Facebook as followed sources)":
        "Đọc tài khoản chỉ dùng được cho Douyin (YouTube, Bilibili, TikTok, Facebook thì theo dõi như nguồn)",
    "This link is not a {site} account": "Link này không phải tài khoản {site}",
    "Douyin gave no videos for this account (private, empty, or it wants a login)":
        "Douyin không trả video nào cho tài khoản này (riêng tư, trống, hoặc cần đăng nhập)",
    "Douyin gave no videos": "Douyin không trả video nào",
    "Douyin asks for a login before it shows search results. Sign in to douyin.com in your browser, then set the "
    "browser or the exported cookie file in Settings → Advanced":
        "Douyin đòi đăng nhập trước khi hiện kết quả tìm kiếm. Đăng nhập douyin.com trên trình duyệt, rồi chọn trình "
        "duyệt hoặc file cookie đã xuất trong Cài đặt → Nâng cao",
    "Douyin refused the search (the request looked like a bot). Open douyin.com in your browser while signed in, then "
    "try again":
        "Douyin từ chối tìm kiếm (request trông giống bot). Mở douyin.com trên trình duyệt đã đăng nhập rồi thử lại",
    "Type a keyword to search Douyin": "Nhập từ khoá để tìm trên Douyin",
    "Douyin gave no videos for this keyword": "Douyin không trả video nào cho từ khoá này",
    "Douyin no longer shows search results to a visitor without an account. Set your own douyin.com cookies in "
    "Settings → Advanced to search Douyin":
        "Douyin không còn cho khách chưa đăng nhập xem kết quả tìm kiếm. Đặt cookie douyin.com của bạn ở Cài đặt → "
        "Nâng cao để tìm trên Douyin",
    "Douyin's hot board gave no topics": "Bảng nóng Douyin không trả chủ đề nào",
    "Douyin's hot board needs Google Chrome (or Chromium / Edge) installed to read its videos. Install it, then try "
    "again":
        "Bảng nóng Douyin cần cài Google Chrome (hoặc Chromium / Edge) để đọc video. Hãy cài rồi thử lại",
    "Could not run Google Chrome for the Douyin hot board: {error}":
        "Không chạy được Google Chrome cho bảng nóng Douyin: {error}",
    "Douyin gave no recent videos for its hot topics": "Douyin không trả video mới nào cho các chủ đề nóng",
    "Douyin keyword search needs Google Chrome (or Chromium / Edge) installed. Install it, or set your own douyin.com "
    "cookies in Settings → Advanced":
        "Tìm kiếm Douyin cần cài Google Chrome (hoặc Chromium / Edge). Hãy cài, hoặc đặt cookie douyin.com của chính "
        "bạn trong Cài đặt → Nâng cao",
    "Could not run Google Chrome for the Douyin search: {error}":
        "Không chạy được Google Chrome cho lần tìm kiếm Douyin: {error}",
    "Douyin asked for a browser verification for this search (it looked like a bot). Try again in a minute":
        "Douyin đòi xác minh trình duyệt cho lần tìm kiếm này (request trông giống bot). Hãy thử lại sau một phút",
    "Scan not found": "Không có lần quét này",
    "Unknown platform: {site}": "Không có nền tảng này: {site}",
    "{site} cannot be scanned by {mode}": "{site} không quét được theo kiểu {mode}",
    "Enter at least one link, id, hashtag or keyword": "Nhập ít nhất một link, mã, hashtag hoặc từ khoá",
    "At most {n} lines per scan": "Mỗi lần quét tối đa {n} dòng",
    "This link is not a {site} channel, playlist or account": "Link này không phải kênh, playlist hay tài khoản {site}",
    "Enter a hashtag or keyword": "Nhập hashtag hoặc từ khoá",
    "Reading {n} of {total}: {line}": "Đang đọc {n}/{total}: {line}",
    # connector for Claude (connector.py, connector_auth.py)
    "The connector password needs at least 12 characters": "Mật khẩu connector cần ít nhất 12 ký tự",
    "CONNECTOR_URL must be the server's https address, like https://motio.example.com":
        "CONNECTOR_URL phải là địa chỉ https của server, ví dụ https://motio.example.com",
    "This download link is wrong or has expired: ask for a new one": "Link tải sai hoặc đã hết hạn: xin link mới",
    "Too many wrong passwords: try again in 15 minutes": "Sai mật khẩu quá nhiều lần: 15 phút nữa thử lại",
    "This sign-in page has expired: start again from Claude": "Trang đăng nhập đã hết hạn: bắt đầu lại từ Claude",
    "Set a connector password in Motio's Settings first": "Đặt mật khẩu connector trong Settings của Motio trước",
    "Wrong password": "Sai mật khẩu",
    "Sign in to Motio": "Đăng nhập Motio",
    "{app} asks to see your new videos and download the ones you pick.":
        "{app} xin xem video mới của bạn và tải những video bạn chọn.",
    "Connector password": "Mật khẩu connector",
    "Allow": "Cho phép",
    "Deny": "Từ chối",
    # algorithm optimizer (optimize.py, api.py)
    "Optimizer job not found": "Không có job tối ưu này",
    "Choose a video or paste a link": "Hãy chọn một video hoặc dán link",
    "The video is already being optimized": "Video này đang được tối ưu",
    "No font found for the text overlay": "Không tìm thấy font cho chữ overlay",
    "Reading the source video": "Đang đọc video nguồn",
    "Logo not found": "Không tìm thấy logo",
    "The logo is too large (8 MB maximum)": "Logo quá lớn (tối đa 8 MB)",
    "The source file is missing: run the job again from Source": "Thiếu file nguồn: hãy chạy lại job từ Nguồn",
    "Paste one link to the video (https://…)": "Dán một link video (https://…)",
    "The uploaded file is not a video": "File tải lên không phải video",
    "Stop the job before deleting it": "Hãy dừng job trước khi xoá",
    "Downloading the source video": "Đang tải video nguồn",
    "The source video has no picture": "Video nguồn không có hình",
    "Preparing the source video": "Đang chuẩn bị video nguồn",
    "Motio stopped while this job was running: continue it": "Motio đã dừng khi job này đang chạy: hãy tiếp tục nó",
    "Shuffling the timeline": "Đang trộn thời gian video",
    "Done": "Xong",
    "Optimization failed: {error}": "Tối ưu lỗi: {error}",
    "Audio filter failed, retrying without sound": "Chuỗi lọc âm thanh lỗi, thử lại không có tiếng",
    # Scan, Trending, bulk download (Poiiky features, 2026-12-29)
    "Not a link: {text}": "Không phải link: {text}",
    "Paste at least one video link": "Dán ít nhất một link video",
    "At most {n} videos per batch": "Tối đa {n} video mỗi đợt",
    "Not translated: {error}": "Chưa dịch: {error}",
    "Translating into Chinese…": "Đang dịch sang tiếng Trung…",
    "Reading {n} of {total}: {line} ({count} videos)": "Đang đọc {n}/{total}: {line} ({count} video)",
    "Waiting for the other Bilibili scan to finish…": "Đang chờ lượt quét Bilibili kia xong…",
    "Bilibili refused {n} videos for too many requests: scan again in a few minutes":
        "Bilibili từ chối {n} video vì gửi quá nhiều yêu cầu: vài phút nữa quét lại",
    "{name} answered {status}": "{name} trả lời {status}",
    "{board} showed no keyword": "{board} không có từ khoá nào",
    "Unknown list: {name}": "Không có danh sách: {name}",
    "Could not reach {name}: {error}": "Không kết nối được {name}: {error}",
    "{name} sent something unreadable": "{name} gửi về dữ liệu không đọc được",
    "Claude gave {n} translations for {total} keywords": "Claude trả {n} bản dịch cho {total} từ khoá",
    "Translating keywords needs an Anthropic API key: add one in Settings → Dubbing":
        "Dịch từ khoá cần khoá Anthropic API: thêm trong Cài đặt → Lồng tiếng",
    "Douyin shows a visitor without an account about 25 picks, the same on every read. Set your own douyin.com "
    "cookies in Settings → Advanced to read more":
        "Douyin chỉ cho khách chưa đăng nhập xem khoảng 25 video 精选, lần nào cũng như nhau. Đặt cookie "
        "douyin.com của bạn ở Cài đặt → Nâng cao để xem thêm",
}
