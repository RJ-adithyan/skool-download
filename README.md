# skool-download

A Claude Code skill that saves Skool lessons to your computer. Paste a classroom link into Claude
Code and say what you want: the entire classroom, one module, or specific videos. Claude then asks
if you want only the video or also what is in its description. With everything on, you get:

- each lesson video as an MP4, in the best quality yt-dlp finds
- a notes file per lesson with its text and links
- files attached to a lesson on Skool, such as zips and PDFs
- files and folders on Google Drive linked in a lesson, when they are public
- Google Docs, Sheets and Slides linked in a lesson, saved as Word, Excel and PowerPoint files
  (when the doc is shared with "anyone with the link")
- Loom videos linked in a lesson, as MP4
- an `index.md` listing what was saved for each lesson

It never unpacks or runs a file it saved. Files land in one folder per module, with lessons numbered in course order.

It uses the Skool login already saved in your browser (Safari, Brave or Chrome). The script reads
that login from disk and loads the classroom pages from the terminal. It never opens your browser
window, and it only reads from Skool: it does not post anything or mark lessons complete.

Only use it on classrooms you have access to and the right to keep a copy of.

## Install

```bash
npx skills add RJ-adithyan/skool-download -g
```

Or copy it by hand:

```bash
git clone https://github.com/RJ-adithyan/skool-download ~/.claude/skills/skool-download
```

## What you need

- Python 3.8 or newer, with yt-dlp importable from it: `pip install yt-dlp`.
  If you installed yt-dlp with Homebrew instead, use Homebrew's Python for it (see below).
- [ffmpeg](https://ffmpeg.org) to join video and audio: `brew install ffmpeg` on a Mac
- Node.js, only for the `npx skills add` install route
- Safari: give your terminal app Full Disk Access (System Settings, Privacy & Security) so the
  script can read Safari's saved login
- Brave or Chrome: macOS asks for your login password once, to unlock the browser's saved login

Tested on macOS with Safari and Brave. Chrome goes through the same yt-dlp cookie reader but has
not been tested here, and neither have Windows or Linux.

## Use it without Claude

From the skill's folder (`~/.claude/skills/skool-download` after a manual install):

```bash
python3 scripts/skool_dl.py "https://www.skool.com/<group>/classroom/<id>" "~/Downloads/My Course" --browser safari
```

That saves the entire classroom. Add flags to save less:

- `--module "Module name"` saves one module
- `--lesson "Lesson name"` saves one lesson. An ID or the lesson's `?md=` link works too
- `--video-only` skips the notes and files
- `--list` prints the modules and lessons with their IDs, and saves nothing

Repeat `--module` or `--lesson` to save several.

With Homebrew's yt-dlp, swap `python3` for the Python it runs on:
`"$(head -1 "$(which yt-dlp)" | cut -c3-)"`.

Run it again to pick up where it stopped. It skips files it already saved.

## How it works

Every Skool lesson page holds a JSON block (`__NEXT_DATA__`). For Skool's own player it includes
a playback ID and a short-lived token, which together form a stream link:
`https://stream.video.skool.com/<playbackId>.m3u8?token=<token>`. The script reads that block for
each lesson and hands the link to yt-dlp. Lessons that embed YouTube, Vimeo or Loom carry that
link instead, and yt-dlp handles those too.

Some lessons in a course may have no video at all. Those show up in `index.md` as "no video on
Skool for this lesson".

## License

MIT
