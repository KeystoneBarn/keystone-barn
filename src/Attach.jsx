/*
  "Add photo, video or PDF", shared by the History notes box, the horses' week
  notes and the Today list (backend/note_files.py).

  AttachBar uploads each file as soon as it's picked, so saving the note is quick;
  the note then only carries the file ids. On an iPhone the button offers the photo
  library, the camera and Files. Photos are made smaller here first, which also
  turns an iPhone HEIC into a JPEG every screen can show.
  FileList shows what's attached.
*/
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import "./attach.css";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";
const MB = 1024 * 1024, EDGE = 2000, MAX_FILES = 10;
const LIMIT = { video: 100, pdf: 25 };
const kindOf = (f) => (f.type.startsWith("video/") || /\.(mov|mp4|m4v)$/i.test(f.name) ? "video" : f.type === "application/pdf" || /\.pdf$/i.test(f.name) ? "pdf" : "image");

async function smaller(file) {
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const k = Math.min(1, EDGE / Math.max(img.naturalWidth, img.naturalHeight));
    if (k === 1 && file.size < MB && /jpeg|png|webp/.test(file.type)) return file;
    const c = document.createElement("canvas");
    c.width = Math.round(img.naturalWidth * k); c.height = Math.round(img.naturalHeight * k);
    const g = c.getContext("2d");
    g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);
    g.drawImage(img, 0, 0, c.width, c.height);
    return (await new Promise((ok) => c.toBlob(ok, "image/jpeg", 0.85))) || file;
  } catch { return file; } finally { URL.revokeObjectURL(url); }
}

function put(blob, name, onPart) {
  return new Promise((ok, no) => {
    const x = new XMLHttpRequest();
    x.open("POST", `${API}/api/files?name=${encodeURIComponent(name)}`);
    x.upload.onprogress = (e) => e.lengthComputable && onPart(Math.round((100 * e.loaded) / e.total));
    x.onload = () => {
      let d = {}; try { d = JSON.parse(x.responseText); } catch { /* not ours */ }
      if (x.status === 200 && d.id) ok(d); else no(new Error(d.detail || "It didn't upload. Try again."));
    };
    x.onerror = () => no(new Error("It didn't upload. Check the connection and try again."));
    x.send(blob);
  });
}

/* files: what's uploaded so far. onChange gets a function, like a setState. onBusy: true while uploading. */
export function AttachBar({ files, onChange, onBusy }) {
  const input = useRef(null), alive = useRef(true);
  const [now, setNow] = useState(null);
  const [errs, setErrs] = useState([]);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const add = async (e) => {
    const picked = [...e.target.files];
    e.target.value = "";                // so the same file can be picked again
    if (!picked.length) return;
    const bad = [], room = MAX_FILES - files.length;
    if (picked.length > room) bad.push(`Up to ${MAX_FILES} files on one note. The rest weren't added.`);
    setErrs([]); onBusy(true);
    for (const [i, f] of picked.slice(0, room).entries()) {
      const kind = kindOf(f), label = picked.length > 1 ? `Adding ${i + 1} of ${Math.min(picked.length, room)}` : "Adding";
      if (LIMIT[kind] && f.size > LIMIT[kind] * MB) { bad.push(`${f.name} is too big. ${kind === "video" ? "Videos can be up to 100 MB, about a minute or two. Trim it and try again." : "PDFs can be up to 25 MB."}`); continue; }
      setNow(label);
      try {
        const done = await put(kind === "image" ? await smaller(f) : f, f.name, (p) => alive.current && setNow(`${label}: ${p}%`));
        if (!alive.current) return;
        onChange((xs) => [...xs, done]);
      } catch (x) { bad.push(`${f.name}: ${x.message}`); }
      if (!alive.current) return;
    }
    setNow(null); setErrs(bad); onBusy(false);
  };
  return (
    <div className="at-bar">
      <input ref={input} type="file" multiple hidden accept="image/*,video/*,application/pdf" onChange={add} aria-label="Photo, video or PDF" />
      <button type="button" className="at-add" disabled={!!now || files.length >= MAX_FILES} onClick={() => input.current.click()}>{now || "+ Photo, video or PDF"}</button>
      <FileList files={files} onRemove={now ? null : (id) => onChange((xs) => xs.filter((x) => x.id !== id))} />
      {errs.map((x) => <p key={x} className="at-err" role="alert">{x}</p>)}
    </div>
  );
}

const nameOf = (f) => (f.kind === "video" ? "Video" : f.name);

export function FileList({ files, onRemove }) {
  const [open, setOpen] = useState(null);
  if (!files?.length) return null;
  return (
    <div className="at-list">
      {files.map((f) => (
        <span key={f.id} className="at-file" data-kind={f.kind}>
          {f.kind === "pdf"
            ? <a href={API + f.url} target="_blank" rel="noreferrer">📄 {f.name}</a>
            : <button type="button" aria-label={f.kind === "video" ? "Play video" : "Open photo"} onClick={() => setOpen(f)}>{f.kind === "image" ? <img src={API + f.url} alt="" loading="lazy" /> : "▶ Video"}</button>}
          {onRemove && <button type="button" className="at-x" aria-label={`Remove ${nameOf(f)}`} onClick={() => onRemove(f.id)}>×</button>}
        </span>
      ))}
      {open && createPortal(
        <div className="at-view" role="dialog" aria-label={nameOf(open)} onClick={(e) => e.target === e.currentTarget && setOpen(null)}>
          {open.kind === "image" ? <img src={API + open.url} alt="" /> : <video src={API + open.url} controls autoPlay playsInline />}
          <button type="button" onClick={() => setOpen(null)}>Close</button>
        </div>, document.body)}
    </div>
  );
}
