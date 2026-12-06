"""Фаза 0: заморозка датасета. Ничего в reasoning не меняет."""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

import yaml

from db import DB

FALLBACK = "нет механизма влияния на профиль"
OUT = Path("fixtures")
OUT.mkdir(exist_ok=True)


def clean_text(text):
    """Убирает дубли абзацев (D2). Возвращает очищенный текст и число удалённых."""
    paras = [p.strip() for p in re.split(r"\n+", text or "") if p.strip()]
    seen, out, removed = set(), [], 0
    for p in paras:
        key = re.sub(r"\s+", " ", p).lower()
        if key in seen:
            removed += 1
            continue
        seen.add(key)
        out.append(p)
    return "\n".join(out), removed


def main():
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    db = DB(cfg["storage"]["sqlite_path"])

    events_out = []
    for ev in db.many("SELECT * FROM events ORDER BY id"):
        sources = json.loads(ev["sources_json"] or "[]")
        texts = []
        for s in sources:
            raw = db.one("SELECT url, title, text FROM raw_items WHERE url=?", (s["url"],))
            if not raw:
                continue
            cleaned, removed = clean_text(raw["text"])
            texts.append({
                "url": raw["url"],
                "title": raw["title"],
                "text_clean": cleaned,
                "raw_len": len(raw["text"] or ""),
                "clean_len": len(cleaned),
                "dup_paragraphs_removed": removed,
            })

        hyp = db.one("SELECT * FROM hypotheses WHERE event_id=? ORDER BY id DESC LIMIT 1", (ev["id"],))
        if hyp is None:
            system = {"verdict": "PENDING"}
        elif hyp["exposure_ref"]:
            system = {"verdict": "PASS", "exposure_ref": hyp["exposure_ref"],
                      "confidence": hyp["confidence"], "mechanism": hyp["mechanism"],
                      "assumptions": hyp["assumptions_json"], "falsifier": hyp["falsifier"]}
        else:
            reason = hyp["discard_reason"] or ""
            system = {"verdict": "DROP", "discard_reason": reason,
                      "reason_is_fallback": reason == FALLBACK or reason == ""}

        events_out.append({
            "event_id": ev["id"],
            "cluster_key": ev["cluster_key"],
            "title": ev["title"],
            "summary_model": ev["summary"],
            "facts_model": json.loads(ev["facts_json"] or "{}"),
            "sources": sources,
            "source_texts": texts,
            "first_seen": ev["first_seen"],
            "system": system,
        })

    payload = {
        "version": "events_v1",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "n_events": len(events_out),
        "events": events_out,
    }
    body = json.dumps(payload["events"], ensure_ascii=False, sort_keys=True).encode("utf-8")
    payload["sha256"] = hashlib.sha256(body).hexdigest()

    code = b"".join(Path(f).read_bytes() for f in ("pipeline.py", "prompts.py", "config.yaml"))
    payload["code_fingerprint"] = hashlib.sha256(code).hexdigest()[:16]

    path = OUT / "events_v1.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    labels = OUT / "labels_v1.json"
    if not labels.exists():
        labels.write_text(json.dumps({
            "fixture_version": "events_v1",
            "fixture_sha256": payload["sha256"],
            "labels": {},
        }, ensure_ascii=False, indent=2), encoding="utf-8")

    verdicts = {}
    dups = 0
    fallbacks = 0
    for e in events_out:
        v = e["system"]["verdict"]
        verdicts[v] = verdicts.get(v, 0) + 1
        if any(t["dup_paragraphs_removed"] > 0 for t in e["source_texts"]):
            dups += 1
        if e["system"].get("reason_is_fallback"):
            fallbacks += 1

    print(f"Заморожено событий: {len(events_out)}")
    print(f"Вердикты системы: {verdicts}")
    print(f"Событий с дублями текста (D2): {dups}")
    print(f"DROP с fallback-причиной (D6): {fallbacks}")
    print(f"sha256 датасета: {payload['sha256'][:16]}")
    print(f"code fingerprint: {payload['code_fingerprint']}")
    print(f"\nФайлы: {path}, {labels}")
    db.close()


if __name__ == "__main__":
    main()
