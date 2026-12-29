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
    # market (trending by country) and the YouTube API
    "Facebook showed no Reel (your cookies may have expired)":
        "Facebook không hiện Reel nào (cookie của anh có thể đã hết hạn)",
    "Facebook Reels need a Facebook login: set a cookies.txt (a second account is safer) in Settings → Browser cookies":
        "Reels Facebook cần đăng nhập Facebook: đặt cookies.txt (nên dùng tài khoản phụ) trong "
        "Cài đặt → Cookie trình duyệt",
    "Unknown country: {country}": "Không có quốc gia này: {country}",
    "Unknown YouTube category: {category}": "Không có chuyên mục YouTube này: {category}",
    "TikTok Creative Center showed no hashtag for {country} (it may block this connection or have changed its page)":
        "TikTok Creative Center không hiện hashtag nào cho {country} (có thể nó chặn mạng này hoặc đã đổi trang)",
    "TikTok trending needs Google Chrome, Chromium or Edge installed":
        "Trending TikTok cần cài Google Chrome, Chromium hoặc Edge",
    "TikTok Creative Center failed: {error}": "Đọc TikTok Creative Center lỗi: {error}",
    "The YouTube API said: {reason}": "YouTube API báo: {reason}",
    "Could not reach the YouTube API: {error}": "Không kết nối được YouTube API: {error}",
    "YouTube trending needs a YouTube API key: add one in Settings → YouTube API key":
        "Trending YouTube cần khoá YouTube API: thêm trong Cài đặt → Khoá YouTube API",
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
    "A scan reads at most {n} videos per line": "Mỗi dòng quét tối đa {n} video",
    "Wait for this scan to finish": "Đợi lượt quét này xong đã",
    "These lines have no more videos to read": "Các dòng này không còn video nào để đọc",
    "SLACK_WEBHOOK_URL must be a https://hooks.slack.com/… link":
        "SLACK_WEBHOOK_URL phải là link dạng https://hooks.slack.com/…",
    # Slack notifications (notify.py), followed sources (watch.py)
    "Slack webhook is not set, or is not a https://hooks.slack.com/… link":
        "Chưa đặt webhook Slack, hoặc không phải link https://hooks.slack.com/…",
    "Could not reach Slack: {error}": "Không kết nối được Slack: {error}",
    "Slack refused the message: {error}": "Slack từ chối tin nhắn: {error}",
    "Motio test message: Slack alerts are working.": "Tin thử của Motio: thông báo Slack đang hoạt động.",
    "Motio: {n} new videos on the sources you follow": "Motio: {n} video mới từ các nguồn anh theo dõi",
    "Content made a video from this idea:": "Content đã làm video từ ý tưởng này:",
    "Its video: {url}": "Video: {url}",
    "lang must be fr or de": "Ngôn ngữ phải là fr hoặc de",
    "This is a link to a single video: paste a channel or playlist link":
        "Đây là link một video: dán link kênh hoặc playlist",
    "Only YouTube channels and playlists, Bilibili spaces, Facebook Pages, TikTok / Douyin accounts, TikTok hashtags "
    "or search keywords can be followed":
        "Chỉ theo dõi được kênh, playlist YouTube, không gian Bilibili, Page Facebook, tài khoản TikTok / Douyin, "
        "hashtag TikTok hoặc từ khoá tìm",
    "Motio no longer reads {site}: remove this source": "Motio không đọc {site} nữa: hãy xoá nguồn này",
    "A Facebook Page needs your own Facebook login: set a cookies.txt (or a browser) in Settings → Browser cookies":
        "Page Facebook cần chính tài khoản Facebook của anh: đặt file cookies.txt (hoặc trình duyệt) ở Cài đặt → "
        "Cookie trình duyệt",
    "Facebook showed no video on this Page (your cookies may have expired)":
        "Facebook không trả video nào trên Page này (có thể cookie của anh đã hết hạn)",
    "A TikTok hashtag is one word, like #nauan": "Hashtag TikTok là một từ, ví dụ #nauan",
    "TikTok hashtags need Google Chrome, Chromium or Edge installed":
        "Hashtag TikTok cần cài Google Chrome, Chromium hoặc Edge",
    "TikTok hashtag failed: {error}": "Đọc hashtag TikTok lỗi: {error}",
    "TikTok showed no video for this hashtag (it may have changed its page)":
        "TikTok không trả video nào cho hashtag này (có thể TikTok đã đổi trang)",
    "TikTok's trending hashtags for {country} ({tags}) had no recent video in its language":
        "Các hashtag TikTok đang hot ở {country} ({tags}) không có video mới nào bằng tiếng của nước đó",
    "Facebook search needs Google Chrome, Chromium or Edge installed":
        "Tìm trên Facebook cần cài Google Chrome, Chromium hoặc Edge",
    "Facebook search failed: {error}": "Tìm trên Facebook lỗi: {error}",
    "Facebook showed no video for this search (it may have changed its page)":
        "Facebook không trả video nào cho từ khoá này (có thể Facebook đã đổi trang)",
    "Bilibili blocks requests without a login: pick a browser or set a cookie file in Settings → Browser cookies":
        "Bilibili chặn khi chưa đăng nhập: chọn trình duyệt hoặc đặt file cookie ở Cài đặt → Cookie trình duyệt",
    "Cookie file not found: {path}": "Không thấy file cookie: {path}",
    "Not a cookies.txt file (Netscape format): {path}": "Không phải file cookies.txt (định dạng Netscape): {path}",
    "Paste a channel / playlist link or enter search keywords": "Dán link kênh / playlist hoặc nhập từ khoá tìm",
    "Search works only on YouTube, Bilibili or Facebook, not {site}":
        "Chỉ tìm được trên YouTube, Bilibili hoặc Facebook, không phải {site}",
    "This source is already in the list": "Nguồn này đã có trong danh sách",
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
    "browser or the exported cookie file in Settings → Browser cookies":
        "Douyin đòi đăng nhập trước khi hiện kết quả tìm kiếm. Đăng nhập douyin.com trên trình duyệt, rồi chọn trình "
        "duyệt hoặc file cookie đã xuất trong Cài đặt → Cookie trình duyệt",
    "Douyin refused the search (the request looked like a bot). Open douyin.com in your browser while signed in, then "
    "try again":
        "Douyin từ chối tìm kiếm (request trông giống bot). Mở douyin.com trên trình duyệt đã đăng nhập rồi thử lại",
    "Type a keyword to search Douyin": "Nhập từ khoá để tìm trên Douyin",
    "Douyin gave no videos for this keyword": "Douyin không trả video nào cho từ khoá này",
    "Douyin's hot board gave no topics": "Bảng nóng Douyin không trả chủ đề nào",
    "Douyin's hot board needs Google Chrome (or Chromium / Edge) installed to read its videos. Install it, then try "
    "again":
        "Bảng nóng Douyin cần cài Google Chrome (hoặc Chromium / Edge) để đọc video. Hãy cài rồi thử lại",
    "Could not run Google Chrome for the Douyin hot board: {error}":
        "Không chạy được Google Chrome cho bảng nóng Douyin: {error}",
    "Douyin gave no recent videos for its hot topics": "Douyin không trả video mới nào cho các chủ đề nóng",
    "Douyin keyword search needs Google Chrome (or Chromium / Edge) installed. Install it, or set your own douyin.com "
    "cookies in Settings → Browser cookies":
        "Tìm kiếm Douyin cần cài Google Chrome (hoặc Chromium / Edge). Hãy cài, hoặc đặt cookie douyin.com của chính "
        "bạn trong Cài đặt → Cookie trình duyệt",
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
}
