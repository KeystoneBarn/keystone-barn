"""
Edit and delete posts on the History tab. Meghann only (the site PIN).

GET    /api/history/edit              is this PIN right?
GET    /api/history/edit/{post_id}    the post's title and wording, to change
PUT    /api/history/edit/{post_id}    {title, text, was_title, was_text}
DELETE /api/history/edit/{post_id}    take it off History
POST   /api/history/edit/{post_id}/undo   put a record's post back

What "delete" does depends on the post:
* Barn Feed (group text) posts exist only for this tab, so the ClickUp task goes
  to ClickUp's trash, where it can be restored for 30 days.
* Health Log, Training Log and visit posts are the horses' records. They come
  off this tab only; the record in ClickUp isn't touched, and it can be undone.

What can be edited: Barn Feed posts and Training Log entries. The change is saved
in ClickUp. The lines the filer, the tick writer and once_each rely on (replies,
counts, "by:", "source:") are kept exactly as they are. Health records and visits
are long and full of links and headings, so they're edited in ClickUp.
"""
import logging
import re
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

import approvals
import barn_notes
import history_live as H
from clickup_live import BASE, HTTP_TIMEOUT, TOKEN, _session

log = logging.getLogger("history-edit")
router = APIRouter()
POST_ID = re.compile(r"^[A-Za-z0-9]+(@\d+)?$")
SOURCE_LINE = re.compile(r"^[\s*_]*source:", re.I)


def _need_pin(pin):
    if not approvals.pin_ok(pin):
        raise HTTPException(401, "Wrong PIN")


def _post(post_id):
    if POST_ID.match(post_id):
        with H.HISTORY.lock:
            for p in H.HISTORY.posts:
                if p["id"] == post_id:
                    return p
    raise HTTPException(404, "That post isn't on History any more")


def split_body(md, source):
    """(the wording, the bookkeeping lines after it)."""
    lines = (md or "").splitlines()
    for i, l in enumerate(lines):
        if SOURCE_LINE.match(l) or (source == "feed" and (H.REPLY.match(l) or H.META_BY.match(l) or H.META_COUNTS.match(l))):
            return "\n".join(lines[:i]).strip(), "\n".join(lines[i:]).strip()
    return "\n".join(lines).strip(), ""


def _task(session, p):
    r = session.get(f"{BASE}/task/{p.get('task_id') or p['id']}", timeout=HTTP_TIMEOUT,
                    params={"include_markdown_description": "true"})
    if r.status_code == 404:
        raise HTTPException(404, "That post is already gone from ClickUp")
    r.raise_for_status()
    return r.json()


def _call(fn):
    """Run a ClickUp call; a failure becomes a plain message instead of a crash."""
    if not TOKEN:
        raise HTTPException(503, "Can't reach ClickUp right now. Nothing changed.")
    try:
        return fn(_session())
    except HTTPException:
        raise
    except Exception as exc:
        log.warning("history edit failed: %s", exc)
        raise HTTPException(502, "ClickUp didn't answer. Check the post before you try again.")


def _editable(p):
    if p["source"] not in ("feed", "training"):
        raise HTTPException(400, "This is part of a horse's health record, so change it in ClickUp. History catches up in about 10 minutes.")


def _wording(t, source):
    body, tail = split_body(t.get("markdown_description") or t.get("description") or "", source)
    return {"title": t.get("name") or "", "text": body}, tail


@router.get("/api/history/edit")
def check_pin(x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    return {"ok": True}


@router.get("/api/history/edit/{post_id}")
def get_wording(post_id: str, x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    p = _post(post_id)
    _editable(p)
    return _call(lambda s: _wording(_task(s, p), p["source"])[0])


class Edit(BaseModel):
    title: str
    text: str
    was_title: str
    was_text: str


@router.put("/api/history/edit/{post_id}")
def save_wording(post_id: str, b: Edit, x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    p = _post(post_id)
    _editable(p)
    title, text = " ".join(b.title.split()), b.text.strip()
    if not title:
        raise HTTPException(400, "It needs a title")

    def go(s):
        t = _task(s, p)
        now, tail = _wording(t, p["source"])
        if (now["title"], now["text"]) != (b.was_title, b.was_text):
            raise HTTPException(409, "Someone changed this post while you were editing. Close it and open it again.")
        change = {}
        if title != now["title"]:
            change["name"] = title
        if text != now["text"]:
            change["markdown_content"] = "\n\n".join(x for x in (text, tail) if x) or " "
        if change:
            s.put(f"{BASE}/task/{t['id']}", timeout=HTTP_TIMEOUT, json=change).raise_for_status()
            t = _task(s, p)
        return t
    H.HISTORY.replace(_call(go), p)
    return {"ok": True}


@router.delete("/api/history/edit/{post_id}")
def take_off(post_id: str, x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    p = _post(post_id)
    if p["source"] != "feed":
        barn_notes.hide(post_id)
        return {"ok": True, "undo": True}

    def go(s):
        r = s.delete(f"{BASE}/task/{p['id']}", timeout=HTTP_TIMEOUT)
        if r.status_code != 404:            # already gone is fine
            r.raise_for_status()
    _call(go)
    H.HISTORY.drop(p["id"])
    return {"ok": True, "undo": False}


@router.post("/api/history/edit/{post_id}/undo")
def put_back(post_id: str, x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    barn_notes.unhide(post_id)
    return {"ok": True}
