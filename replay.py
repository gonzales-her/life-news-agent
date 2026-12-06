"""Фаза 0: воспроизводимый прогон gate на замороженном датасете.
Боевая БД не затрагивается — используется in-memory SQLite."""
import hashlib
import json
from datetime import datetime
from pathlib import Path

import yaml

import pipeline
from db import DB
from metrics import compute

ROOT = Path(__file__).resolve().parent
FX = ROOT / "fixtures" / "events_v1.json"
LB = ROOT / "fixtures" / "labels_v1.json"
OUT = ROOT / "reports"
OUT.mkdir(exist_ok=True)
FALLBACK = "нет механизма влияния на профиль"


def fingerprint():
    return hashlib.sha256(
        b"".join((ROOT / f).read_bytes() for f in ("pipeline.py", "prompts.py", "config.yaml"))
    ).hexdigest()[:16]


def main():
    fx = json.loads(FX.read_text(encoding="utf-8"))
    labels = json.loads(LB.read_text(encoding="utf-8")).get("labels", {})
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    profile = yaml.safe_load((ROOT / "profile.yaml").read_text(encoding="utf-8"))

    src = fx["events"]
    evs = [{
        "event_id": e["event_id"], "cluster_key": e["cluster_key"], "title": e["title"],
        "summary": e["summary_model"], "facts": e["facts_model"], "sources": e["sources"],
    } for e in src]

    db = DB(":memory:")
    relevant, discarded = pipeline.relevance_gate(cfg, db, profile, evs)
    db.close()

    verdicts = {}
    for it in relevant:
        h = it["hypothesis"]
        verdicts[str(it["event"]["event_id"])] = {
            "verdict": "PASS", "exposure_ref": h["exposure_ref"],
            "confidence": h["confidence"], "mechanism": h.get("mechanism", ""),
            "considered": h.get("considered", []),
        }
    for ev, reason in discarded:
        verdicts[str(ev["event_id"])] = {
            "verdict": "DROP", "discard_reason": reason,
            "reason_is_fallback": (reason == FALLBACK or not reason),
            "considered": ev.get("considered", []),
        }

    replayed = []
    for e in src:
        e2 = dict(e)
        e2["system"] = verdicts.get(str(e["event_id"]), {"verdict": "PENDING"})
        replayed.append(e2)

    m = compute(replayed, labels)
    s, l = m["strict"], m["loose"]
    fp = fingerprint()

    summary = {
        "fingerprint": fp, "dataset_sha": fx["sha256"][:16],
        "at": datetime.now().isoformat(timespec="seconds"),
        "pass_count": sum(1 for v in verdicts.values() if v["verdict"] == "PASS"),
        "strict": {k: s[k] for k in ("tp", "fp", "fn", "tn")},
        "strict_prf": [round(s["precision"], 3), round(s["recall"], 3), round(s["f1"], 3)],
        "loose_prf": [round(l["precision"], 3), round(l["recall"], 3), round(l["f1"], 3)],
        "slot_hits": m["slot_hits"], "slot_total": m["slot_total"],
        "block_hits": m["block_hits"],
        "fallback": m["fallback"], "drops": m["drops"],
        "fp_ids": s["fp_ids"], "fn_ids": s["fn_ids"],
    }

    prev = sorted(x for x in OUT.glob("replay_*.json") if not x.name.endswith("_full.json"))
    print(f"\nfingerprint {fp} · датасет {fx['sha256'][:16]}")
    print(f"PASS: {summary['pass_count']} из {len(src)}")
    print(f"строгий  TP {s['tp']} FP {s['fp']} FN {s['fn']} TN {s['tn']} · "
          f"P {s['precision']:.2f} R {s['recall']:.2f} F1 {s['f1']:.2f}")
    print(f"мягкий   P {l['precision']:.2f} R {l['recall']:.2f} F1 {l['f1']:.2f}")
    print(f"слот верно: {m['slot_hits']}/{m['slot_total']}")
    print(f"область верна: {m['block_hits']}/{m['slot_total']}")
    print(f"fallback-причины: {m['fallback']}/{m['drops']}")
    print(f"FP: {s['fp_ids']}")
    print(f"FN: {s['fn_ids']}")

    if prev:
        old = json.loads(prev[-1].read_text(encoding="utf-8"))
        print(f"\n--- сравнение с {prev[-1].name} (fp {old['fingerprint']}) ---")
        for k in ("tp", "fp", "fn", "tn"):
            d = s[k] - old["strict"][k]
            print(f"  {k.upper()}: {old['strict'][k]} → {s[k]} ({d:+d})")
        print(f"  F1: {old['strict_prf'][2]:.3f} → {s['f1']:.3f} "
              f"({s['f1']-old['strict_prf'][2]:+.3f})")
        moved = set(s["fp_ids"]) ^ set(old["fp_ids"])
        moved |= set(s["fn_ids"]) ^ set(old["fn_ids"])
        print(f"  события, сменившие исход: {sorted(moved, key=int) or 'нет'}")
        if old["fingerprint"] == fp and moved:
            print("  ⚠️ КОД ТОТ ЖЕ, ИСХОДЫ РАЗНЫЕ → gate недетерминирован")

    # --- заморозка пространства ответов ---
    import slot_catalog
    catalog_sha = hashlib.sha256(
        Path(slot_catalog.__file__).read_bytes()).hexdigest()[:16]
    label_sha = hashlib.sha256(LB.read_bytes()).hexdigest()[:16]
    print(f"\ncatalog_sha {catalog_sha} · label_sha {label_sha}")
    summary["catalog_sha"] = catalog_sha
    summary["label_sha"] = label_sha

    # --- регресс-охрана ---
    def correct(eid, verdict):
        lab = labels.get(eid)
        if not lab or verdict == "PENDING":
            return None
        return (verdict == "PASS") == (lab["verdict"] == "действие")

    now_ok = {e: correct(e, d.get("verdict")) for e, d in verdicts.items()}
    fulls = sorted(OUT.glob("replay_*_full.json"))
    if not fulls:
        print("\n⚠️ РЕГРЕСС-ОХРАНА НЕ СМОГЛА ПРОВЕРИТЬ: нет replay_*_full.json")
        print("   это первый прогон с охраной; следующий будет сравнен с ним")
        summary["regressions"] = None
    if fulls:
        old_v = json.loads(fulls[-1].read_text(encoding="utf-8"))
        regress, gained = [], []
        for e, ok in now_ok.items():
            was = correct(e, old_v.get(e, {}).get("verdict"))
            if was is None or ok is None:
                continue
            if was and not ok:
                regress.append(e)
            elif not was and ok:
                gained.append(e)
        print(f"\n--- регресс-охрана vs {fulls[-1].name} ---")
        print(f"  исправлено: {sorted(gained, key=int) or 'нет'}")
        if regress:
            print(f"  ⚠️ РЕГРЕСС: {sorted(regress, key=int)}")
            print("  правило 6: изменение с регрессом не принимается без явного решения")
        else:
            print("  регрессов нет")
        summary["regressions"] = sorted(regress, key=int)
        summary["fixed"] = sorted(gained, key=int)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    (OUT / f"replay_{stamp}.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / f"replay_{stamp}_full.json").write_text(
        json.dumps(verdicts, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / f"replay_{stamp}.md").write_text(
        "# Replay\n\n```\n" + json.dumps(summary, ensure_ascii=False, indent=2) + "\n```\n\n"
        + "\n".join(f"- [{k}] {e['title']}" for k, e in
                    ((k, next(x for x in src if str(x['event_id']) == k)) for k in s['fn_ids'])),
        encoding="utf-8")
    print(f"\nСохранено: reports/replay_{stamp}.json")


if __name__ == "__main__":
    main()
