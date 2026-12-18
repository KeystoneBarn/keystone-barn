"""
Tags on History posts, from one fixed list so we never get "bath" and "Bath "
and "bathe" side by side.

* The list lives in DATA_DIR/history-tags.json (persistent disk). First run
  starts it from DEFAULT; only Meghann (APPROVER_PIN) can add a word.
* Anyone can put a listed tag on a post or take it off. The tag is written to the
  post's ClickUp task, so the group-text filer and ClickUp see the same tags.
* Horse names are tags too (lower case in ClickUp, shown with the horse's color).

GET  /api/tags                      -> {"tags": [...]}
POST /api/tags  {"tag"}   X-Pin     -> add a word to the list
POST /api/history/tag {"id","tag","on"} -> put on / take off one post
"""
import json
import logging
import os
import re
import threading

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

import approvals
import history_live
from clickup_live import BASE, DATA_DIR, HTTP_TIMEOUT, TOKEN, _session

log = logging.getLogger("tag_list")
router = APIRouter()

PATH = os.path.join(DATA_DIR, "history-tags.json")
HORSES = ["avelin", "dahlia", "denozzo", "hugo", "linka", "mickey", "qu",
          "ratatouille", "stendahl", "tammy", "ulyssa"]
OTHER_ANIMALS = ["tyson"]
TOPICS = ["ride", "ground", "vet", "farrier", "meds", "health", "squawk", "turnout",
          "blankets", "bath", "grooming", "chores", "barn", "routine", "focus", "video"]
DEFAULT = HORSES + OTHER_ANIMALS + TOPICS
WORD = re.compile(r"^[a-z][a-z0-9-]{1,23}$")
_lock = threading.Lock()


def vocab():
    try:
        with open(PATH) as f:
            tags = json.load(f)
        if isinstance(tags, list) and tags:
            return tags
    except FileNotFoundError:
        pass
    except Exception as exc:
        log.warning("tag list unreadable, using defaults: %s", exc)
    return list(DEFAULT)


def _save(tags):
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(tags, f, indent=1)
    os.replace(tmp, PATH)


class NewTag(BaseModel):
    tag: str


@router.get("/api/tags")
def get_tags():
    return {"tags": vocab(), "horses": HORSES}


@router.post("/api/tags")
def add_tag(body: NewTag, x_pin: str = Header(default="")):
    if not approvals.pin_ok(x_pin):
        raise HTTPException(401, "PIN needed")
    t = body.tag.strip().lower().lstrip("#")
    if not WORD.match(t):
        raise HTTPException(400, "One word, letters and dashes, up to 24 characters.")
    with _lock:
        tags = vocab()
        if t not in tags:
            tags.append(t)
            _save(tags)
    return {"tags": vocab(), "horses": HORSES}


class PostTag(BaseModel):
    id: str
    tag: str
    on: bool = True


def _clickup_tag(task_id, tag, on):
    s = _session()
    url = f"{BASE}/task/{task_id}/tag/{tag}"
    r = (s.post if on else s.delete)(url, timeout=HTTP_TIMEOUT)
    if on and r.status_code >= 400:
        # The word may not exist as a tag in that ClickUp space yet: make it, retry.
        t = s.get(f"{BASE}/task/{task_id}", timeout=HTTP_TIMEOUT)
        t.raise_for_status()
        space = (t.json().get("space") or {}).get("id")
        if space:
            s.post(f"{BASE}/space/{space}/tag", json={"tag": {"name": tag}}, timeout=HTTP_TIMEOUT)
            r = s.post(url, timeout=HTTP_TIMEOUT)
    r.raise_for_status()


@router.post("/api/history/tag")
def tag_post(body: PostTag):
    t = body.tag.strip().lower()
    if t not in vocab():
        raise HTTPException(400, "That tag isn't on the list.")
    if not re.match(r"^[A-Za-z0-9]+$", body.id):
        raise HTTPException(400, "Bad post id")
    if not TOKEN:
        raise HTTPException(503, "Can't reach ClickUp right now.")
    try:
        _clickup_tag(body.id, t, body.on)
    except Exception as exc:
        log.warning("tag %s %s on %s failed: %s", "add" if body.on else "remove", t, body.id, exc)
        raise HTTPException(502, "ClickUp didn't save that tag. Try again.")
    history_live.set_post_tag(body.id, t, body.on)
    return {"ok": True}
