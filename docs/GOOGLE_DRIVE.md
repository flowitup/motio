# Google Drive: downloaded videos go into your Drive

Once Motio is signed in to your Google Drive, every video you pick (and every video the Content project downloads
through the connector) is uploaded to **My Drive → Motio**, one folder per video:

```
Motio/
  2026-12-28 bilibili 为什么凌晨3点没有高铁 - b05634d2bf965164/
    BiliBili_BV1aa.mp4
    subtitles.ai-zh.srt        (when the platform has subtitles)
    info.json                  (link, channel, numbers, your note and language)
```

Motio talks to the Drive API itself, so it works the same on the Windows PC, the Mac and a server, with nothing else to
install. It uses the `drive.file` permission: it sees only the files it made, never the rest of your Drive. The video
also stays on the engine's computer, so the connector's download links keep working.

## Set up once (about 5 minutes)

1. Open <https://console.cloud.google.com> with the Google account that holds your Drive and create a project (any
   name, e.g. "Motio Drive"), or use the existing "Motio" project.
2. **APIs & Services → Library** → **Google Drive API** → **Enable**.
3. **Google Auth platform** (formerly "OAuth consent screen"): **Get started**, app name "Motio", your email, audience
   **External**. In **Branding** fill **Application home page** `https://github.com/flowitup/motio`, **privacy policy
   link** `https://github.com/flowitup/motio/blob/master/docs/PRIVACY.md` and **Authorized domains** `github.com`,
   then **Save**: Google keeps **Publish app** greyed out until both links are there. Then **Audience → Publish app**
   so it says **In production**. This matters: in *Testing* Google signs
   Motio out after 7 days. `drive.file` needs no review by Google; when you sign in Google shows "Google hasn't verified
   this app": choose **Advanced → Go to Motio**, it is your own app.
4. **Clients → Create client**, type **TVs and Limited Input devices**, name "Motio". Copy the **Client ID** and the
   **Client secret**.
5. In Motio: **Settings → General → Google Drive**. Paste the client ID and secret, press **Save**.
6. Press **Sign in with Google**. Motio shows a code: open `google.com/device` on any device (phone, the Mac), choose the
   account that holds your Drive and type the code. Settings then shows "Signed in as …" and the free space.

A remote engine (the Windows PC used from the Mac app, a server) signs in on its own: do steps 5 and 6 in the app while
it is connected to that engine. The sign-in (a refresh token) is saved in that engine's `settings.json`; never paste it
anywhere else.

## Using it

- **Pick for Content** on a video: Motio downloads it at once and uploads it. **Picked** shows "in Google Drive" (click
  it to open the folder in Drive).
- A failed upload (no network, Drive full) shows "Google Drive upload failed" with the reason on hover, and an
  **Upload to Drive again** button. Files already up are not sent again.
- Videos picked before signing in: press **Download to Drive** on their row in Picked.
- The connector's `get_video` tells Content where the video is in Drive (`google_drive.folder`, `google_drive.link`).

## Limits

- Tried against the real Google on the Windows PC with 0.7.37 (2026-12-29): a 1:32 YouTube video (30 MB) and its
  subtitles reached Drive about 25 s after **Download to Drive**. 0.7.36 and older hang at "downloading" in the Windows
  app (yt-dlp temp file in `C:\Windows\system32`): update first.
- Signed out (password changed, access removed at myaccount.google.com/permissions, or the app left in *Testing*):
  Settings shows the error; sign in again.
- Google allows about 750 GB of uploads a day per account.
- Signing in with another account sends the next videos to that account's Drive; videos already uploaded stay where
  they are.
