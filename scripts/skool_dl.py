# Back up ONE Skool classroom the logged-in browser account can open: every lesson video,
# the lesson notes, and the docs/Looms linked under each lesson.
# Read-only: GETs the classroom page + each lesson page; never clicks, posts or marks anything.
# Usage: <yt-dlp's python> skool_dl.py <classroom url> <output folder> [--browser safari|brave|chrome]
# Other links (websites, apps) are listed in the notes, never fetched.
import argparse, json, re, shutil, subprocess, sys, time, unicodedata, urllib.request
from pathlib import Path
try:
    from yt_dlp.cookies import extract_cookies_from_browser
except ImportError:
    sys.exit("This Python cannot import yt_dlp. Run `pip install yt-dlp`, or use the Python that "
             "Homebrew's yt-dlp runs on: the path on the first line of `which yt-dlp`, after #!")

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15"
ap = argparse.ArgumentParser()
ap.add_argument("url"); ap.add_argument("out"); ap.add_argument("--browser", default="safari")
a = ap.parse_args()
URL, OUT = a.url, Path(a.out).expanduser()
base = URL.split("?")[0]
if not re.fullmatch(r"https://www\.skool\.com/[\w-]+/classroom/[\w-]+", base):
    sys.exit(f"Not a Skool classroom link: {URL}")
ck = "; ".join(f"{c.name}={c.value}" for c in extract_cookies_from_browser(a.browser)
               if c.domain.lstrip(".").endswith("skool.com"))
if not ck:
    sys.exit(f"No Skool login found in {a.browser}. Log in to skool.com in that browser, then run this again.")
if not shutil.which("ffmpeg"):
    sys.exit("ffmpeg is missing. Install it (macOS: `brew install ffmpeg`), then run this again.")


def get(url, cookies=False):
    h = {"User-Agent": UA, **({"Cookie": ck} if cookies else {})}
    r = urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60)
    return r.headers.get("Content-Type", ""), r.read()


def props(url):
    html = get(url, cookies=True)[1].decode()
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    pp = json.loads(m.group(1))["props"]["pageProps"] if m else {}
    if not pp.get("course"):
        sys.exit(f"Skool did not show this classroom to the {a.browser} login: {url}\n"
                 "Check that you are logged in and a member of the group.")
    return pp


def clean(s):
    s = "".join(ch for ch in s if unicodedata.category(ch) not in ("So", "Sk", "Cs", "Mn", "Cf"))  # drop emoji
    s = re.sub(r"^\d+\.\s*", "", s.strip())  # drop "3. "
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]', "", s)).strip() or "untitled"


def find(node, mid):
    if node.get("course", {}).get("id") == mid:
        return node
    for ch in node.get("children") or []:
        if (hit := find(ch, mid)):
            return hit


def md_text(nodes, depth=0):
    """Skool lesson text ('[v2]' + rich-text JSON) -> markdown."""
    out = []
    for n in nodes or []:
        t, kids = n.get("type"), n.get("content")
        if t == "text":
            s = n.get("text", "")
            for m in n.get("marks") or []:
                if m["type"] == "bold": s = f"**{s}**"
                elif m["type"] == "italic": s = f"*{s}*"
                elif m["type"] == "link": s = f"[{s}]({m.get('attrs', {}).get('href', '')})"
            out.append(s)
        elif t == "hardBreak": out.append("\n")
        elif t == "heading": out.append("#" * (n.get("attrs", {}).get("level", 2) + 1) + " " + md_text(kids) + "\n\n")
        elif t in ("orderedList", "bulletList"):
            for i, li in enumerate(kids or [], 1):
                mark = f"{i}." if t == "orderedList" else "-"
                out.append("   " * depth + f"{mark} " + md_text(li.get("content"), depth + 1).strip() + "\n")
            out.append("\n")
        elif t == "image": out.append(f"![image]({n.get('attrs', {}).get('src', '')})\n\n")
        elif t == "paragraph": out.append(md_text(kids, depth) + ("\n" if depth else "\n\n"))
        else: out.append(md_text(kids, depth))
    return "".join(out)


def ytdlp(link, dest):
    r = subprocess.run([sys.executable, "-m", "yt_dlp", "-q", "--no-warnings", "-N", "4", "--referer", "https://www.skool.com/",
                        "-f", "bv*+ba/b", "--merge-output-format", "mp4", "-o", str(dest), link])
    return r.returncode == 0 and dest.exists()


def save_resource(title, link, folder, stem):
    """Google Docs/Sheets/Slides -> Office file, Loom -> mp4. Returns status text."""
    g = re.match(r"https://docs\.google\.com/(document|spreadsheets|presentation)/d/([\w-]+)", link)
    if g:
        kind, gid = g.groups()
        ext = {"document": "docx", "spreadsheets": "xlsx", "presentation": "pptx"}[kind]
        dest = folder / f"{stem} - {clean(title)}.{ext}"
        if dest.exists(): return f"saved: {dest.name}"
        try:
            ctype, body = get(f"https://docs.google.com/{kind}/d/{gid}/export?format={ext}")
        except Exception as e:
            return f"NOT saved, Google refused ({e})"
        if "html" in ctype: return "NOT saved, doc is not public"
        dest.write_bytes(body)
        return f"saved: {dest.name}"
    if "loom.com/share/" in link:
        dest = folder / f"{stem} - {clean(title)}.mp4"
        return f"saved: {dest.name}" if dest.exists() or ytdlp(link, dest) else "NOT saved, Loom download failed"
    return "link only (outside site, not opened)"


tree = props(URL)["course"]
report = []
# Lessons sit inside levels ("sets"); lessons straight under the course go in a folder named after it.
loose = [ch for ch in tree.get("children") or [] if ch["course"].get("unitType") == "module"]
levels = [ch for ch in tree.get("children") or [] if ch["course"].get("unitType") != "module"]
if loose:
    levels.insert(0, {"course": tree["course"], "children": loose})
for level in levels:
    ltitle = level["course"]["metadata"]["title"]
    folder = OUT / clean(ltitle)
    folder.mkdir(parents=True, exist_ok=True)
    for i, mod in enumerate(level.get("children") or [], 1):
        mid = mod["course"]["id"]
        name = f"{i:02d} {clean(mod['course']['metadata']['title'])}"
        time.sleep(2)
        pp = props(f"{base}?md={mid}")
        md = (find(pp.get("course") or {}, mid) or mod)["course"].get("metadata") or {}
        v = pp.get("video") or {}
        row = {"level": clean(ltitle), "lesson": name}

        # 1. video
        dest = folder / f"{name}.mp4"
        if dest.exists():
            row["video"] = "saved"
        elif pp.get("selectedModule") == mid and v.get("playbackToken"):
            s = f"https://stream.video.skool.com/{v['playbackId']}.m3u8?token={v['playbackToken']}"
            row["video"] = "saved" if ytdlp(s, dest) else "FAILED"
        elif md.get("videoLink"):
            row["video"] = "saved (embed)" if ytdlp(md["videoLink"], dest) else f"FAILED embed {md['videoLink']}"
        else:
            row["video"] = "no video on Skool for this lesson"

        # 2. linked docs / Looms
        res = []
        for r in md.get("resources") if isinstance(md.get("resources"), list) else json.loads(md.get("resources") or "[]"):
            res.append((r.get("title", "link"), r.get("link", ""), save_resource(r.get("title", "link"), r.get("link", ""), folder, name)))
        row["files"] = res

        # 3. notes
        desc = md.get("desc") or ""
        body = md_text(json.loads(desc[4:])) if desc.startswith("[v2]") else desc
        notes = [f"# {clean(ltitle)} / {name}", "", f"Lesson: {base}?md={mid}", f"Video: {row['video']}", ""]
        if body.strip(): notes += ["## Lesson text", "", body.strip(), ""]
        if res: notes += ["## Resources", ""] + [f"- [{t}]({l}): {s}" for t, l, s in res] + [""]
        (folder / f"{name} - notes.md").write_text("\n".join(notes))
        row["notes"] = bool(body.strip())
        report.append(row)
        print(json.dumps(row), flush=True)

idx = ["# Index", "", f"Classroom: {base}", "", "| Level | Lesson | Video | Linked files |", "|---|---|---|---|"]
for r in report:
    idx.append(f"| {r['level']} | {r['lesson']} | {r['video']} | {'; '.join(s for _, _, s in r['files'])} |")
(OUT / "index.md").write_text("\n".join(idx) + "\n")
print(f"Done. Index: {OUT / 'index.md'}")
