# Back up a Skool classroom the logged-in browser account can open: all of it, one module, or
# chosen lessons. Saves videos, notes, attached files, and linked Google Docs/Drive files/Looms.
# Read-only: loads the classroom page + chosen lesson pages, and asks Skool for the download link
# of each attached file; never clicks, comments or marks anything.
# Usage: <yt-dlp's python> skool_dl.py <classroom url> <output folder> [--browser safari|brave|chrome]
#        [--module NAME]... [--lesson NAME|ID|LINK]... [--video-only] [--list]
# Other links (websites, apps) are listed in the notes, never fetched. Files are saved, never opened.
import argparse, html, json, re, shutil, subprocess, sys, time, unicodedata, urllib.request
from pathlib import Path
try:
    from yt_dlp.cookies import extract_cookies_from_browser
except ImportError:
    sys.exit("This Python cannot import yt_dlp. Run `pip install yt-dlp`, or use the Python that "
             "Homebrew's yt-dlp runs on: the path on the first line of `which yt-dlp`, after #!")

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15"
ap = argparse.ArgumentParser()
ap.add_argument("url"); ap.add_argument("out", nargs="?"); ap.add_argument("--browser", default="safari")
ap.add_argument("--module", action="append", default=[], help="save this module (name or id); repeatable")
ap.add_argument("--lesson", action="append", default=[], help="save this lesson (name, id or ?md= link); repeatable")
ap.add_argument("--video-only", action="store_true", help="skip notes, attached files and linked docs")
ap.add_argument("--list", action="store_true", help="print modules and lessons, save nothing")
a = ap.parse_args()
if not a.out and not a.list:
    ap.error("an output folder is needed unless --list is used")
URL, OUT = a.url, Path(a.out or ".").expanduser()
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
    page = get(url, cookies=True)[1].decode()
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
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


def fetch(url, dest):
    """Stream a file to disk. A web page instead of a file means it is private or refused."""
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        if "attachment" not in (r.headers.get("Content-Disposition") or "") and "html" in r.headers.get("Content-Type", ""):
            raise ValueError("not public")
        with part.open("wb") as f:
            shutil.copyfileobj(r, f)
    part.rename(dest)


def save_attachment(r, folder, stem):
    """A file uploaded to the lesson on Skool."""
    dest = folder / f"{stem} - {clean(r.get('file_name') or r.get('title') or 'file')}"
    if not dest.exists():
        try:
            req = urllib.request.Request(f"https://api2.skool.com/files/{r['file_id']}/download-url?expire=28800",
                                         method="POST", headers={"User-Agent": UA, "Cookie": ck})
            with urllib.request.urlopen(req, timeout=60) as res:
                fetch(res.read().decode().strip().strip('"'), dest)
        except Exception as e:
            return f"NOT saved, Skool file failed ({type(e).__name__})"  # no URL: it is signed
    return f"saved: {dest.name}"


def save_drive_folder(gid, folder, stem, depth=0):
    """Public Google Drive folder, subfolders included (5 levels at most)."""
    try:
        page = get(f"https://drive.google.com/embeddedfolderview?id={gid}#list")[1].decode()
    except Exception as e:
        return f"NOT saved, Drive folder is not public ({e})"
    m = re.search(r"<title>(.*?)</title>", page, re.S)
    entries = re.findall(r'<a href="([^"]+)".*?class="flip-entry-title">(.*?)</div>', page, re.S)
    if not entries:
        return "NOT saved, Drive folder is empty or not public"
    sub = folder / (f"{stem} - " * bool(stem) + clean(html.unescape(m.group(1)) if m else "Drive folder"))
    sub.mkdir(exist_ok=True)
    got = []
    for link, name in entries:
        link, name = html.unescape(link), html.unescape(name)
        if "/folders/" in link and depth >= 5:
            got.append(f"NOT saved, too deep: {name}")
        else:
            got.append(save_resource(name, link, sub, "", depth + 1))
    bad = [g for g in got if not g.startswith("saved")]
    return f"saved: {sub.name}/ ({len(got) - len(bad)} of {len(got)})" + "".join(f"; {b}" for b in bad)


def save_resource(title, link, folder, stem, depth=0):
    """Google Docs/Sheets/Slides -> Office file, Drive file/folder as is, Loom -> mp4. Returns status text."""
    pre = f"{stem} - " if stem else ""
    g = re.match(r"https://docs\.google\.com/(document|spreadsheets|presentation)/d/([\w-]+)", link)
    if g:
        kind, gid = g.groups()
        ext = {"document": "docx", "spreadsheets": "xlsx", "presentation": "pptx"}[kind]
        name = f"Google {kind} {gid[:6]}" if title.startswith("http") else clean(title)
        dest = folder / f"{pre}{name}.{ext}"
        if dest.exists(): return f"saved: {dest.name}"
        try:
            fetch(f"https://docs.google.com/{kind}/d/{gid}/export?format={ext}", dest)
        except Exception as e:
            return f"NOT saved, doc is not public ({e})"
        return f"saved: {dest.name}"
    if (g := re.match(r"https://drive\.google\.com/drive/(?:u/\d+/)?folders/([\w-]+)", link)):
        return save_drive_folder(g.group(1), folder, stem, depth)
    if (g := re.match(r"https://drive\.google\.com/(?:file/d/|(?:open|uc)\?(?:.*&)?id=)([\w-]+)", link)):
        gid = g.group(1)
        try:
            url = f"https://drive.usercontent.google.com/download?id={gid}&export=download&confirm=t"
            if depth: name = clean(title)
            else:  # the link text is rarely the file name, so ask Drive
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                    m = re.search(r'filename="([^"]+)"', r.headers.get("Content-Disposition") or "")
                if not m: raise ValueError("not public")
                name = clean(m.group(1))
            dest = folder / f"{pre}{name}"
            if not dest.exists(): fetch(url, dest)
        except Exception as e:
            return f"NOT saved, Drive file is not public ({e})"
        return f"saved: {dest.name}"
    if "loom.com/share/" in link:
        dest = folder / f"{pre}{'Loom ' + link.split('/share/')[1][:6] if title.startswith('http') else clean(title)}.mp4"
        return f"saved: {dest.name}" if dest.exists() or ytdlp(link, dest) else "NOT saved, Loom download failed"
    return "link only (outside site, not opened)"


def text_links(nodes):
    """(text, link) for every link inside the lesson text."""
    for n in nodes or []:
        for m in n.get("marks") or []:
            if m["type"] == "link": yield n.get("text", "link"), m.get("attrs", {}).get("href") or ""
        yield from text_links(n.get("content"))


def pick(wanted, nodes, what):
    """Match each wanted id, ?md= link or name to exactly one node; stop on none or several."""
    ids = set()
    for w in wanted:
        key = (re.search(r"[?&]md=(\w+)", w) or [None, w])[1]
        name = clean(key).lower()
        title = lambda n: clean(n["course"]["metadata"]["title"]).lower()
        hits = ([n for n in nodes if n["course"]["id"] == key] or [n for n in nodes if title(n) == name]
                or [n for n in nodes if name in title(n)])
        if len(hits) != 1:
            sys.exit(f"{'No' if not hits else 'More than one'} {what} matches {w!r}. Use an id from --list."
                     + "".join(f"\n  {n['course']['id']}  {n['course']['metadata']['title']}" for n in hits))
        ids.add(hits[0]["course"]["id"])
    return ids


tree = props(URL)["course"]
report = []
# Lessons sit inside levels ("sets"); lessons straight under the course go in a folder named after it.
loose = [ch for ch in tree.get("children") or [] if ch["course"].get("unitType") == "module"]
levels = [ch for ch in tree.get("children") or [] if ch["course"].get("unitType") != "module"]
if loose:
    levels.insert(0, {"course": tree["course"], "children": loose})
if a.list:
    for level in levels:
        print(f"MODULE {level['course']['id']}  {level['course']['metadata']['title']}")
        for i, mod in enumerate(level.get("children") or [], 1):
            print(f"  {i:02d} {mod['course']['id']}  {mod['course']['metadata']['title']}")
    sys.exit()
want_levels = pick(a.module, levels, "module")
want_lessons = pick(a.lesson, [m for l in levels for m in l.get("children") or []], "lesson")
everything = not (want_levels or want_lessons)
for level in levels:
    whole = everything or level["course"]["id"] in want_levels
    if not whole and not any(m["course"]["id"] in want_lessons for m in level.get("children") or []):
        continue
    ltitle = level["course"]["metadata"]["title"]
    folder = OUT / clean(ltitle)
    folder.mkdir(parents=True, exist_ok=True)
    for i, mod in enumerate(level.get("children") or [], 1):
        mid = mod["course"]["id"]
        if not whole and mid not in want_lessons:
            continue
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

        if a.video_only:
            row["files"] = None
            report.append(row)
            print(json.dumps(row), flush=True)
            continue

        # 2. attached files, linked docs / Drive files / Looms (resource list, then links in the text)
        desc = md.get("desc") or ""
        nodes = json.loads(desc[4:]) if desc.startswith("[v2]") else []
        res, seen = [], set()
        for r in md.get("resources") if isinstance(md.get("resources"), list) else json.loads(md.get("resources") or "[]"):
            title, link = r.get("title") or "link", r.get("link") or ""
            seen.add(link)
            res.append((title, link, save_attachment(r, folder, name) if r.get("file_id") else save_resource(title, link, folder, name)))
        for title, link in text_links(nodes):
            if link not in seen:
                seen.add(link)
                res.append((title, link, save_resource(title, link, folder, name)))
        row["files"] = res

        # 3. notes
        body = md_text(nodes) if nodes else desc
        notes = [f"# {clean(ltitle)} / {name}", "", f"Lesson: {base}?md={mid}", f"Video: {row['video']}", ""]
        if body.strip(): notes += ["## Lesson text", "", body.strip(), ""]
        if res: notes += ["## Resources", ""] + [f"- [{t}]({l}): {s}" if l else f"- {t}: {s}" for t, l, s in res] + [""]
        (folder / f"{name} - notes.md").write_text("\n".join(notes))
        row["notes"] = bool(body.strip())
        report.append(row)
        print(json.dumps(row), flush=True)

# Rows from earlier runs into the same folder stay; this run's rows replace their own.
index, rows = OUT / "index.md", {}
if index.exists():
    for line in index.read_text().splitlines()[6:]:
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) == 4: rows[c[0], c[1]] = c[2:]
for r in report:
    key = r["level"], r["lesson"]
    files = "; ".join(s for _, _, s in r["files"]).replace("|", "/") if r["files"] is not None else rows.get(key, ["", "not asked for"])[1]
    rows[key] = [r["video"].replace("|", "/"), files]
idx = ["# Index", "", f"Classroom: {base}", "", "| Module | Lesson | Video | Files |", "|---|---|---|---|"]
idx += [f"| {l} | {n} | {v} | {f} |" for (l, n), (v, f) in rows.items()]
index.write_text("\n".join(idx) + "\n")
print(f"Done. Index: {index}")
