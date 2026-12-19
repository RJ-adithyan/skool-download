---
name: skool-download
description: Back up a Skool classroom to this computer (lesson videos, lesson notes, linked Google Docs and Looms) using the Skool login already saved in Safari, Brave or Chrome. Use when the user pastes a skool.com classroom link and asks to download, save, back up or archive its videos or lessons.
---

# Skool download

Saves one Skool classroom from the account already logged in on this computer. The script reads
the browser's saved Skool login from disk and loads pages from the terminal. The browser window
stays untouched.

## Guardrails

The logged-in account may belong to someone else (a client, a friend). Stay read-only and inside
the one classroom link:

- Load only that classroom page and its lesson pages (`?md=<lesson id>`). The script enforces this.
- Leave the browser window alone: no clicks, tabs, scrolling or screenshots of it.
- Account banners (payment, upgrade, "fix payment issue") are out of scope. Report them and move on.
- Links to other websites go into the notes as text. Google Docs/Sheets/Slides and Loom links
  inside lessons are the only outside links fetched, and only as public exports.

## Steps

1. Get the classroom link and which browser holds the login (`safari` default; `brave` and
   `chrome` also work). Done when both are known.
2. Pick the output folder, `~/Downloads/<Group> - <Course>/` unless the user names one. Done
   when the path is stated to the user.
3. Set `PY` to a Python that can import yt-dlp. First try `PY=python3` and check
   `"$PY" -c "import yt_dlp"`. If that fails and yt-dlp came from Homebrew, use the Python its
   launcher names on line 1: `PY="$(head -1 "$(which yt-dlp)" | cut -c3-)"`. If neither works, ask
   before installing anything. Then run the script from this skill's folder:

   ```bash
   "$PY" "<this skill's folder>/scripts/skool_dl.py" "<classroom url>" "<output folder>" --browser safari
   ```

   Run it in the background; 31 lessons (15 videos, 2.5 h) took about 15 minutes. Pipe output
   through `sed -u 's/token=[^ "&]*/token=X/g'` so stream tokens never reach the chat.
   Re-running skips files already saved.
4. Check every video with `ffprobe` for duration, height and an audio stream. Done when every
   `.mp4` has a length, picture and sound.
5. Read `index.md` in the output folder and report: videos saved per level, total hours and MB,
   lessons with no video, docs that were not public, and outside links left unopened.

## Errors

- Cookie read fails on Safari: the terminal app needs Full Disk Access (System Settings,
  Privacy & Security). Tell the user; changing settings is theirs to do.
- "No Skool login found" or "Skool did not show this classroom": the user is logged out in that
  browser, or the account is not a member. Ask which browser holds the login.
- Brave or Chrome: macOS shows a password prompt to unlock the saved login. Tell the user to expect it.

## How Skool serves video (for debugging)

- Each lesson page has `__NEXT_DATA__` JSON. `pageProps.video.playbackId` + `playbackToken`
  make `https://stream.video.skool.com/<playbackId>.m3u8?token=<playbackToken>` (Mux HLS).
  The token is the only key the stream needs; yt-dlp takes the link as is.
- `pageProps.course` is the whole tree: levels (`unitType: set`) holding lessons
  (`unitType: module`) with `metadata.title`, `desc` (`[v2]` + rich-text JSON), `resources`
  (JSON list of `{title, link}`) and `videoLink` for Loom/YouTube/Vimeo embeds.
- The tree marks lessons `lockFreeTrial` and hides their details even when they play. The
  lesson's own page is the truth: a lesson whose page returns only a title has no video on
  Skool, so report it as empty.
