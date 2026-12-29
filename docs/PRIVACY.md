# Motio privacy policy

Motio is a personal desktop app with one user, its owner. It runs on the owner's own computers (macOS, Windows, or a
server the owner rents). There is no Motio company server, no account, no analytics and no advertising.

## Google user data

When the owner signs Motio in to Google Drive, Motio asks for one permission: `drive.file`, "see, edit, create and
delete only the specific Google Drive files you use with this app". With it Motio:

- creates a folder named `Motio` in the owner's My Drive and uploads the videos the owner picks, with their subtitles
  and an `info.json` (link, channel, numbers, the owner's note);
- reads back only those files and folders, to check an upload and avoid sending a file twice;
- reads the account's email address and free space, to show "Signed in as …" in Settings.

Motio cannot see any other file in the Drive. It does not share, sell or send Google data to anyone: the data goes only
between the owner's computer and Google (`oauth2.googleapis.com`, `www.googleapis.com`). It is not used to train any
AI model.

The sign-in (a refresh token) is stored only in the `settings.json` of the computer that runs Motio's engine. To remove
it: press **Sign out** in Settings → General → Google Drive, or remove Motio at
<https://myaccount.google.com/permissions>. Files already uploaded stay in the owner's Drive until the owner deletes
them.

Motio's use of information received from Google APIs adheres to the
[Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including
the Limited Use requirements.

## Other data

Motio reads public pages and lists of video sites (YouTube, TikTok, Facebook, Bilibili, Douyin and others) as a visitor
would, or with cookies the owner exported from their own browser. What it reads is kept on the owner's computer.

## Contact

Questions: open an issue at <https://github.com/flowitup/motio/issues>.
