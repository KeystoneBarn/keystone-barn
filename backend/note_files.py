"""
Photos, videos and PDFs people add to notes (Meghann, 2026-12-24).

A file is uploaded as soon as it's picked, then tied to whatever it was added to:

  note:12     a note pasted on the History tab (barn_notes.py)
  tick:5      work ticked in the horses' week (horse_week.py), or extra:5
  today:9     something on the Today list (today_list.py); stays on the site
  task:abc    a ClickUp record it was copied to

Copies reach ClickUp two ways. Files on ticks go onto the Training Log entry with
the note (training_log.py). Files on pasted notes wait for the barn-feed-filer,
which sorts the note and says where each file belongs.

GET  /api/files/{id}      the file (Range-aware, for iPhone video)
POST /api/files?name=     the file itself as the request body
POST /api/files/{id}/to   {task_id} or {tick} or {extra}: the filer placing one

The Health Log can't be a target: Meghann approves everything that goes there.

The disk is 1 GB, so a video or PDF is dropped from it once ClickUp has it, and is
played from ClickUp after that. A file nobody attached goes after a day.
"""
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel

from clickup_live import BASE, HTTP_TIMEOUT, TOKEN, _session

log = logging.getLogger("note-files")
router = APIRouter()
DB_PATH = os.environ.get("NOTE_FILES_DB", os.path.join(os.path.dirname(__file__), "data", "note_files.db"))
DIR = os.path.join(os.path.dirname(DB_PATH), "note_files")
MB = 1024 * 1024
LIMIT = {"image": 15 * MB, "pdf": 25 * MB, "video": 100 * MB}
KEEP_FREE = 150 * MB            # always left for the site's own databases
DAY = 86400
FEED_LIST, TRAINING_LIST = "1600910000001260", "901717915141"
ID = re.compile(r"^[0-9a-f]{32}$")
_sending = threading.Lock()


def _db():
    os.makedirs(DIR, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS files (id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
                   ext TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL, at REAL NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS links (file_id TEXT NOT NULL, owner TEXT NOT NULL, task_id TEXT, att_id TEXT,
                   tries INTEGER NOT NULL DEFAULT 0, again REAL NOT NULL DEFAULT 0, at REAL NOT NULL, PRIMARY KEY (file_id, owner))""")
    return con


def _path(f):
    return os.path.join(DIR, f"{f['id']}.{f['ext']}")


def sniff(head):
    """(kind, ext, mime) from the first bytes. The name and type a phone sends aren't trusted."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image", "jpg", "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "png", "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image", "webp", "image/webp"
    if head.startswith(b"%PDF-"):
        return "pdf", "pdf", "application/pdf"
    if head[4:8] == b"ftyp" and head[8:12] not in (b"heic", b"heix", b"hevc", b"mif1", b"msf1", b"avif", b"M4A "):
        return ("video", "mov", "video/quicktime") if head[8:12] == b"qt  " else ("video", "mp4", "video/mp4")
    return None


# ------------------------------------------------------------------ uploading
@router.post("/api/files")
async def upload(request: Request, name: str = ""):
    head, got = b"", None
    fid, tmp, out, size = uuid.uuid4().hex, None, None, 0
    await run_in_threadpool(tidy)
    try:
        async for chunk in request.stream():
            if got is None:
                head += chunk
                if len(head) < 16:
                    continue
                chunk, got = head, sniff(head)
                if not got:
                    raise HTTPException(400, "That kind of file can't be added. Photos, videos and PDFs work.")
                tmp = os.path.join(DIR, fid + ".part")
                out = open(tmp, "wb")
            size += len(chunk)
            if size > LIMIT[got[0]]:
                what = {"image": "photo", "pdf": "PDF", "video": "video"}[got[0]]
                raise HTTPException(413, f"That {what} is too big. The limit is {LIMIT[got[0]] // MB} MB"
                                         + (", about a minute or two. Trim it and try again." if what == "video" else "."))
            if shutil.disk_usage(DIR).free < KEEP_FREE:
                raise HTTPException(507, "The site is out of room for files right now. Tell Meghann.")
            await run_in_threadpool(out.write, chunk)
        if not got:
            raise HTTPException(400, "That file was empty")
        out.close()
        kind, ext, mime = got
        stem = re.sub(r"[^\w .,()&'-]", "", os.path.splitext(name)[0]).strip()[:60]
        f = {"id": fid, "name": f"{stem or kind}.{ext}", "kind": kind, "ext": ext, "mime": mime, "size": size, "at": time.time()}
        os.replace(tmp, _path(f))
        con = _db()
        con.execute("INSERT INTO files VALUES (:id,:name,:kind,:ext,:mime,:size,:at)", f)
        con.commit()
        con.close()
        return public(f)
    finally:
        if out:
            out.close()
        if tmp and os.path.exists(tmp):
            os.remove(tmp)


def public(f):
    return {"id": f["id"], "name": f["name"], "kind": f["kind"], "url": f"/api/files/{f['id']}"}


@router.get("/api/files/{fid}")
def read(fid: str, request: Request):
    con = _db()
    f = con.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone() if ID.match(fid) else None
    sent = con.execute("SELECT task_id, att_id FROM links WHERE file_id=? AND att_id IS NOT NULL", (fid,)).fetchall()
    con.close()
    if not f:
        raise HTTPException(404, "No such file")
    if os.path.exists(_path(f)):
        return FileResponse(_path(f), media_type=f["mime"], filename=f["name"], content_disposition_type="inline",
                            headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=86400"})
    from checklist import stream_media
    for l in sent:
        try:
            r = _session().get(f"{BASE}/task/{l['task_id']}", timeout=HTTP_TIMEOUT)
            r.raise_for_status()
            a = next((a for a in r.json().get("attachments") or [] if a.get("id") == l["att_id"]), None)
        except Exception as exc:
            log.warning("file %s: ClickUp lookup failed: %s", fid, exc)
            continue
        if a:
            return stream_media(a.get("url_w_query") or a.get("url"), f["mime"], request)
    raise HTTPException(404, "That file isn't there any more")


# ------------------------------------------------------------------ what it's attached to
def link(ids, owner):
    """Tie uploaded files to a note or a tick. Unknown ids are skipped."""
    ids = [i for i in dict.fromkeys(ids or []) if ID.match(i)][:20]
    if not ids:
        return
    con = _db()
    for i in ids:
        con.execute("INSERT OR IGNORE INTO links (file_id, owner, at) SELECT id, ?, ? FROM files WHERE id=?", (owner, time.time(), i))
    con.commit()
    con.close()


def unlink(owner):
    if os.path.exists(DB_PATH):
        con = _db()
        con.execute("DELETE FROM links WHERE owner=? AND att_id IS NULL", (owner,))
        con.commit()
        con.close()


def by_owner():
    """{owner: [file, ...]} for everything attached, in the order it was added."""
    if not os.path.exists(DB_PATH):
        return {}
    out = {}
    try:
        con = _db()
        for r in con.execute("SELECT l.owner, l.task_id, f.* FROM links l JOIN files f ON f.id = l.file_id ORDER BY l.at, l.rowid"):
            out.setdefault(r["owner"], []).append(public(r))
            if r["task_id"] and not r["owner"].startswith("task:"):
                out.setdefault("task:" + r["task_id"], []).append(public(r))
        con.close()
    except Exception as exc:
        log.warning("files unreadable: %s", exc)
    return out


def unplaced(note_id):
    """Files on a pasted note that aren't on a record or a session yet."""
    if not os.path.exists(DB_PATH):
        return []
    con = _db()
    rows = con.execute("""SELECT f.* FROM links l JOIN files f ON f.id = l.file_id WHERE l.owner=? AND NOT EXISTS
                          (SELECT 1 FROM links o WHERE o.file_id = l.file_id AND
                           (o.att_id IS NOT NULL OR o.owner LIKE 'tick:%' OR o.owner LIKE 'extra:%'))""", (f"note:{note_id}",)).fetchall()
    con.close()
    return [public(r) for r in rows]


def decorate(posts):
    """Put each History post's files on it. Barn Feed photos already come with the post."""
    files = by_owner()
    if not files:
        return posts
    for p in posts:
        mine = files.get(f"note:{p['note_id']}" if p["source"] == "note" else f"task:{p['id']}") or []
        mine = list({f["id"]: f for f in mine}.values())
        if p["source"] != "feed":
            p["photos"] = [*p["photos"], *(f["url"] for f in mine if f["kind"] == "image")]
        p["files"] = [f for f in mine if f["kind"] != "image"]
    return posts


# ------------------------------------------------------------------ copying to ClickUp
class _Form:
    """A one-file upload form read off the disk a piece at a time: the server has
    512 MB of memory, and requests would otherwise load a whole video into it."""
    def __init__(self, path, name, mime):
        self.mark = uuid.uuid4().hex
        name = name.replace('"', "'")
        self.head = (f'--{self.mark}\r\nContent-Disposition: form-data; name="attachment"; filename="{name}"\r\n'
                     f"Content-Type: {mime}\r\n\r\n").encode()
        self.tail = f"\r\n--{self.mark}--\r\n".encode()
        self.file, self.size = open(path, "rb"), os.path.getsize(path)
        self.len = len(self.head) + self.size + len(self.tail)      # what requests reads for Content-Length
        self.parts = self._parts()
        self.held = b""

    def _parts(self):
        yield self.head
        while True:
            b = self.file.read(256 * 1024)
            if not b:
                break
            yield b
        yield self.tail

    def read(self, n=-1):
        while n < 0 or len(self.held) < n:
            b = next(self.parts, None)
            if b is None:
                break
            self.held += b
        out, self.held = (self.held, b"") if n < 0 else (self.held[:n], self.held[n:])
        return out


def _put(session, f, task_id):
    form = _Form(_path(f), f["name"], f["mime"])
    try:
        r = session.post(f"{BASE}/task/{task_id}/attachment", data=form, timeout=(15, 300),
                         headers={"Content-Type": f"multipart/form-data; boundary={form.mark}"})
        r.raise_for_status()
        return r.json()["id"]
    finally:
        form.file.close()


def pending(owners):
    """Owners among these with files ClickUp doesn't have yet."""
    if not os.path.exists(DB_PATH):
        return set()
    con = _db()
    rows = con.execute("SELECT DISTINCT owner FROM links WHERE att_id IS NULL AND again < ?", (time.time(),)).fetchall()
    con.close()
    return {r["owner"] for r in rows} & set(owners)


def deliver(session, owner, task_id):
    """Copy an owner's files onto a ClickUp record, each one once. Returns how many went.
    One that fails is tried again later, waiting longer each time, up to 6 hours."""
    n = 0
    with _sending:
        con = _db()
        rows = con.execute("""SELECT f.*, l.tries FROM links l JOIN files f ON f.id = l.file_id
                              WHERE l.owner=? AND l.att_id IS NULL ORDER BY l.at, l.rowid""", (owner,)).fetchall()
        for f in rows:
            there = con.execute("SELECT att_id FROM links WHERE file_id=? AND task_id=? AND att_id IS NOT NULL", (f["id"], task_id)).fetchone()
            try:
                att = there["att_id"] if there else _put(session, f, task_id)
            except Exception as exc:
                log.warning("file %s didn't reach ClickUp task %s: %s", f["id"], task_id, exc)
                con.execute("UPDATE links SET tries=tries+1, again=? WHERE file_id=? AND owner=?",
                            (time.time() + min(120 * 2 ** f["tries"], 6 * 3600), f["id"], owner))
            else:
                con.execute("UPDATE links SET task_id=?, att_id=? WHERE file_id=? AND owner=?", (task_id, att, f["id"], owner))
                n += 1
            con.commit()
        con.close()
    return n


class To(BaseModel):
    task_id: Optional[str] = None
    tick: Optional[int] = None
    extra: Optional[int] = None


@router.post("/api/files/{fid}/to")
def place(fid: str, b: To):
    con = _db()
    f = con.execute("SELECT 1 FROM files WHERE id=?", (fid,)).fetchone()
    con.close()
    if not f:
        raise HTTPException(404, "No such file")
    if b.tick or b.extra:
        link([fid], f"tick:{b.tick}" if b.tick else f"extra:{b.extra}")     # training_log.py takes it from here
        return {"ok": True}
    if not b.task_id or not b.task_id.isalnum():
        raise HTTPException(400, "Say which record it goes on")
    if not TOKEN:
        raise HTTPException(503, "Can't reach ClickUp right now")
    s = _session()
    r = s.get(f"{BASE}/task/{b.task_id}", timeout=HTTP_TIMEOUT)
    if r.status_code >= 400 or str((r.json().get("list") or {}).get("id")) not in (FEED_LIST, TRAINING_LIST):
        raise HTTPException(400, "Files can only go on Barn Feed posts and Training Log entries from here")
    owner = f"task:{b.task_id}"
    link([fid], owner)
    deliver(s, owner, b.task_id)
    con = _db()
    ok = con.execute("SELECT 1 FROM links WHERE file_id=? AND owner=? AND att_id IS NOT NULL", (fid, owner)).fetchone()
    con.close()
    if not ok:
        raise HTTPException(502, "ClickUp didn't take the file. Try again.")
    return {"ok": True}


# ------------------------------------------------------------------ keeping the disk small
def tidy(now=None):
    now = now or time.time()
    con = _db()
    for f in con.execute("SELECT * FROM files WHERE at < ?", (now - DAY,)).fetchall():
        links = con.execute("SELECT * FROM links WHERE file_id=?", (f["id"],)).fetchall()
        if not links:
            con.execute("DELETE FROM files WHERE id=?", (f["id"],))
        elif f["kind"] == "image" or f["at"] > now - 2 * DAY or not any(l["att_id"] for l in links) \
                or any(not l["att_id"] and not l["owner"].startswith("note:") for l in links):
            continue
        if os.path.exists(_path(f)):
            os.remove(_path(f))
    con.commit()
    con.close()
    for n in os.listdir(DIR):               # an upload that was cut off
        p = os.path.join(DIR, n)
        if n.endswith(".part") and os.path.getmtime(p) < now - DAY:
            os.remove(p)
