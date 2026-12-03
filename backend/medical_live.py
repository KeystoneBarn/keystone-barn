"""
Medical history for Care › Medical history: the major things a vet asks about
("when did Qu get Renovo?", "which eye was Tammy's surgery?"), live from the
ClickUp "🐴 Horse Health Log" list. Read-only.

What counts as major (no change to how things are logged):
* 🥼Surgery, 🩻Imaging, 💉Injection: always.
* 💊Treatment, 🦷Dental, 🤕Injury, 🤒Illness, 👀Observation: only when the
  task name or Product/Test field matches MAJOR (joint injections, Renovo,
  Adequan, Arthramid, shockwave, extraction, "diagnosis", ...). Daily oral
  meds (Bute, Dex, ...) never match.
* Series collapse into one entry: "Tammy: Adequan Dose 1..7" (and a parent
  "Tammy: Adequan series") become "Adequan · 7 doses" with first-last dates.

Each entry carries a short summary: the "Next time the vet asks:" line when
the description has one, else its first lines; plus the description as plain
text lines for the fold-out. ClickUp links and images are stripped (staff
never get sent into ClickUp).
"""
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone

from clickup_live import TOKEN, _dropdown_name, _field, _session
from feed_live import BARN_UTC_OFFSET, F_ANIMAL, F_PRODUCT, F_TEST_PRODUCT
from horses_live import _get_all, _horse, _name_horse

log = logging.getLogger("medical_live")

REFRESH_SECONDS = int(os.environ.get("CLICKUP_MEDICAL_REFRESH_SECONDS", "900"))

ALWAYS = {
    "a787a8dd-fb64-4814-a5c3-e943420422d3": "Surgery",     # 🥼Surgery
    "6f7f2584-64ff-4064-8c73-d273c523518d": "Imaging",     # 🩻Imaging
    "7d321906-8dfa-4e91-9ce5-64666aaf9f1f": "Injection",   # 💉Injection
}
IF_MAJOR = {
    "ad3ed7d8-11d9-4290-8c03-1a440dd765de": "Treatment",   # 💊Treatment
    "87dcba39-6858-4655-ab2c-23dc66c1c5ca": "Dental",      # 🦷Dental
    "f3e2f98d-8274-4d4f-898e-49039e3f73f8": "Injury",      # 🤕Injury
    "e7ec170a-c435-4227-a82d-440757b297b5": "Illness",     # 🤒Illness
    "afdd9023-6168-4828-b056-b0461e3e6808": "Diagnosis",   # 👀Observation
}
MAJOR = re.compile(
    r"inject|renovo|renuvo|renewal|adequan|arthramid|legend|pentosan|polyglycan|"
    r"\bprp\b|\birap\b|pro-?stride|shockwave|nerve block|surgery|ablation|laser|"
    r"extraction|biopsy|endoscop|ultrasound|x-?ray|radiograph|\bmri\b|\bct\b|"
    r"tildren|osphos|kenalog|vetalog|triamcinolone|diagnos|lameness eval|stitches|sutur",
    re.I,
)
MAJOR_PRODUCTS = {"Adequan", "Joint Injections", "Shockwave", "Vetalog", "IV Legend",
                  "Lameness Eval", "Prascend (IM)"}
DOSE = re.compile(r"\s*[-–:,]?\s*\bdose\s*#?\s*(\d+)\b.*$", re.I)
SERIES = re.compile(r"\s*\bseries\b\s*$", re.I)
NEXT_TIME = re.compile(r"next time the vet asks:?\**\s*(.+)", re.I)
LINK = re.compile(r"\[([^\]]*)\]\(([^)]+)\)")
URL = re.compile(r"\(?https?://\S+\)?")
IMG = re.compile(r"!\[[^\]]*\]\([^)]*\)")


def _day(ms):
    dt = datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc) + BARN_UTC_OFFSET
    return dt.strftime("%Y-%m-%d")


def _plain(text):
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|~<>=])", r"\1", text or "")  # markdown escapes: "1\." -> "1."
    text = IMG.sub("", text)
    text = LINK.sub(lambda m: m.group(1), text)
    text = URL.sub("", text)
    text = re.sub(r"[*_`]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _lines(markdown, limit=40):
    """Description -> readable plain lines (headings kept, tables flattened)."""
    out = []
    for raw in (markdown or "").splitlines():
        s = raw.strip()
        if not s or re.fullmatch(r"[\s|:\-]+", s) or re.fullmatch(r"(\*\s*){3,}|-{3,}", s):
            continue
        heading = s.startswith("#")
        if s.startswith("|"):
            s = " · ".join(c.strip() for c in s.strip("|").split("|") if c.strip())
        s = re.sub(r"^#+\s*", "", s)
        s = re.sub(r"^[*\-]\s+", "• ", s)
        text = _plain(s)
        if not text or re.match(r"^(•\s*)?(vet appt|source visit|other (horses|records)|visit:|from vet:)", text, re.I) and "(" in s:
            continue
        out.append({"h": True, "t": text} if heading else {"t": text})
        if len(out) >= limit:
            break
    return out


def _summary(markdown, lines):
    m = NEXT_TIME.search(markdown or "")
    if m:
        return _plain(m.group(1))
    body = [ln["t"].lstrip("• ") for ln in lines if not ln.get("h")]
    for i, t in enumerate(body):
        if len(t) <= 3:
            continue
        if t.endswith(":") and len(t) <= 30:
            # a label like "REASON:" -> "Reason: <the points under it>"
            points = []
            for nxt in body[i + 1:]:
                if nxt.endswith(":") and len(nxt) <= 30:
                    break
                points.append(re.sub(r"^\d+[.)]\s*", "", nxt))
            if not points:
                continue
            t = t[:-1].strip().capitalize() + ": " + "; ".join(points)
        return t if len(t) <= 220 else t[:217].rsplit(" ", 1)[0] + "…"
    return None


def _text(task, field_id):
    f = _field(task, field_id)
    v = (f or {}).get("value")
    return v if isinstance(v, str) else ""


def _is_major(task, kind):
    if kind in ALWAYS.values():
        return True
    name = task.get("name") or ""
    product = _dropdown_name(task, F_PRODUCT) or ""
    test = _text(task, F_TEST_PRODUCT)
    if kind == "Diagnosis":
        return bool(re.search(r"diagnos", name, re.I))
    return bool(product in MAJOR_PRODUCTS or MAJOR.search(name) or MAJOR.search(test))


def _title(task, horse):
    name = task.get("name") or ""
    if horse and name.lower().startswith(horse.lower()):
        name = name[len(horse):].lstrip(" :–-")
    return name.strip() or "(untitled)"


def build(tasks_by_kind):
    """{kind: [task]} -> {horse: [entry]} newest first."""
    singles, doses, parents = [], {}, {}
    seen = set()
    for kind, tasks in tasks_by_kind.items():
        for t in tasks:
            if t.get("id") in seen:
                continue
            raw = _dropdown_name(t, F_ANIMAL) or ""
            if raw and "🐴" not in raw:
                continue
            horse = _horse(t) or _name_horse(t)
            if not horse or not _is_major(t, kind):
                continue
            seen.add(t.get("id"))
            when = t.get("due_date") or t.get("start_date")
            title = _title(t, horse)
            md = t.get("markdown_description") or ""
            if DOSE.search(title):
                key = (horse, DOSE.sub("", title).strip())
                doses.setdefault(key, []).append((int(when) if when else None, kind, md))
                continue
            if SERIES.search(title):
                parents[(horse, SERIES.sub("", title).strip())] = (t, kind)
                continue
            lines = _lines(md)
            singles.append({
                "horse": horse, "kind": kind, "title": title,
                "date": _day(when) if when else None, "end": None,
                "summary": _summary(md, lines), "lines": lines,
                "open": (t.get("status") or {}).get("type") != "closed"
                        and (t.get("status") or {}).get("status") not in ("complete", "closed", "done"),
            })
    # series: doses grouped, merged with a "... series" parent when there is one
    for key in set(doses) | set(parents):
        horse, what = key
        ds = sorted(d for d in doses.get(key, []) if d[0])
        parent, pkind = parents.get(key, (None, None))
        md = (parent or {}).get("markdown_description") or ""
        lines = _lines(md)
        start = ds[0][0] if ds else (parent or {}).get("start_date") or (parent or {}).get("due_date")
        end = ds[-1][0] if ds else (parent or {}).get("due_date")
        n = len(doses.get(key, []))
        dates = [ _day(d[0]) for d in ds ]
        singles.append({
            "horse": horse, "kind": pkind or (ds[0][1] if ds else "Treatment"),
            "title": f"{what}" + (f" · {n} doses" if n else " series"),
            "date": _day(start) if start else None,
            "end": _day(end) if end and end != start else None,
            "summary": _summary(md, lines) or (f"Doses on {', '.join(d[5:].replace('-', '/') for d in dates)}" if dates else None),
            "lines": lines, "open": False,
        })
    return _collapse_recurring(singles)


def _today():
    return (datetime.now(timezone.utc) + BARN_UTC_OFFSET).strftime("%Y-%m-%d")


def _base(title):
    """'IM Prascend (0.25ml)' / 'IV Legend series' / 'IV Legend Loading · 3 doses' -> 'im prascend' / 'iv legend'."""
    t = re.sub(r"\s*\(.*?\)", "", title)
    t = re.sub(r"\s*·.*$", "", t)
    t = re.sub(r"\s*\b(series|loading)\b", "", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip().lower()


def _every(days):
    if days <= 10:
        return f"about every {days} days"
    weeks = round(days / 7)
    if weeks < 6:
        return f"about every {weeks} weeks"
    return f"about every {round(days / 30.4)} months"


def _collapse_recurring(entries):
    """Drop future (scheduled) entries; fold anything given 3+ times into one line."""
    today = _today()
    past = [e for e in entries if not e["date"] or e["date"] <= today]
    groups = {}
    for e in past:
        groups.setdefault((e["horse"], _base(e["title"])), []).append(e)
    out = {}
    for (horse, _), es in groups.items():
        if len(es) < 3:
            for e in es:
                out.setdefault(horse, []).append(e)
            continue
        es.sort(key=lambda e: e["date"] or "")
        # a "... series" parent isn't a dose of its own
        dates = [e["date"] for e in es if e["date"] and not re.search(r"\bseries\b", e["title"], re.I)]
        name = re.sub(r"\s*\(.*?\)", "", re.sub(r"\s*·.*$", "", min((e["title"] for e in es), key=len)))
        name = re.sub(r"\s*\b(series|loading)\b", "", name, flags=re.I).strip()
        gaps = [
            (datetime.fromisoformat(b) - datetime.fromisoformat(a)).days
            for a, b in zip(dates, dates[1:])
            if b != a
        ]
        gaps.sort()
        every = _every(gaps[len(gaps) // 2]) if gaps else None
        last = dates[-1] if dates else None
        variants = sorted({e["title"] for e in es})
        out.setdefault(horse, []).append({
            "horse": horse, "kind": es[-1]["kind"],
            "title": f"{name} · given {len(dates)} times",
            "date": dates[0] if dates else None, "end": last,
            "summary": "Recurring" + (f", {every}" if every else "") + (f". Last given {last[5:7]}/{last[8:]}/{last[:4]}" if last else ""),
            "lines": ([{"h": True, "t": "Recorded as"}] + [{"t": v} for v in variants] if len(variants) > 1 else [])
                     + [{"h": True, "t": "Dates"}, {"t": ", ".join(f"{d[5:7]}/{d[8:]}/{d[2:4]}" for d in dates)}],
            "open": any(e["open"] for e in es),
            "recurring": True,
        })
    for es in out.values():
        es.sort(key=lambda e: e.get("end") or e["date"] or "", reverse=True)
    return out


class _Cache:
    def __init__(self):
        self.lock = threading.Lock()
        self.history = {}
        self.fetched_at = 0.0
        self.error = None

    def refresh(self):
        if not TOKEN:
            with self.lock:
                self.error = "CLICKUP_TOKEN is not set"
            return
        try:
            s = _session()
            by_kind = {}
            for type_id, kind in {**ALWAYS, **IF_MAJOR}.items():
                by_kind.setdefault(kind, []).extend(_get_all(s, type_id))
            history = build(by_kind)
            with self.lock:
                self.history = history
                self.fetched_at = time.time()
                self.error = None
            log.info("medical refresh ok: %d horses, %d entries",
                     len(history), sum(len(v) for v in history.values()))
        except Exception as exc:
            log.warning("medical refresh failed: %s", exc)
            with self.lock:
                self.error = str(exc)

    def loop(self):
        while True:
            self.refresh()
            time.sleep(max(120, REFRESH_SECONDS))


CACHE = _Cache()


def start():
    if not TOKEN:
        log.warning("CLICKUP_TOKEN unset — no medical history")
        return
    threading.Thread(target=CACHE.loop, name="medical-live-refresh", daemon=True).start()


def medical_payload():
    with CACHE.lock:
        return {
            "live": bool(CACHE.history),
            "age_seconds": round(time.time() - CACHE.fetched_at, 1) if CACHE.fetched_at else None,
            "error": CACHE.error,
            "history": CACHE.history,
        }
