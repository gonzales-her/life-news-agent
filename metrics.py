"""Фаза 0: чистый расчёт метрик на замороженном размеченном наборе."""
from collections import Counter


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def compute(events, labels):
    by_id = {str(e["event_id"]): e for e in events}
    labeled = [k for k in labels if k in by_id]
    pending = [k for k in labeled if by_id[k]["system"]["verdict"] == "PENDING"]
    scored = [k for k in labeled if k not in pending]

    verdicts = Counter(labels[k]["verdict"] for k in labeled)
    sys_pass = {k for k in scored if by_id[k]["system"]["verdict"] == "PASS"}

    def block(positives):
        truth = {k for k in scored if labels[k]["verdict"] in positives}
        tp = len(truth & sys_pass)
        fp = len(sys_pass - truth)
        fn = len(truth - sys_pass)
        tn = len(scored) - tp - fp - fn
        p, r, f = prf(tp, fp, fn)
        return dict(tp=tp, fp=fp, fn=fn, tn=tn, precision=p, recall=r, f1=f,
                    truth=truth,
                    fp_ids=sorted(sys_pass - truth, key=int),
                    fn_ids=sorted(truth - sys_pass, key=int))

    strict = block({"действие"})
    loose = block({"действие", "знание"})

    inter = strict["truth"] & sys_pass
    hits = sum(1 for k in inter
               if by_id[k]["system"].get("exposure_ref") in labels[k].get("slots", []))

    block_hits = 0
    for k in inter:
        ref = (by_id[k]["system"].get("exposure_ref") or "").split(".")[0]
        if ref in {x.split(".")[0] for x in labels[k].get("slots", [])}:
            block_hits += 1

    blocks = {}
    for k in strict["truth"]:
        ref = by_id[k]["system"].get("exposure_ref") or ""
        for s in labels[k].get("slots", []):
            b = s.split(".")[0]
            d = blocks.setdefault(b, dict(total=0, hit=0))
            d["total"] += 1
            if ref.startswith(b):
                d["hit"] += 1

    drops = [e for e in events if e["system"]["verdict"] == "DROP"]
    fb = sum(1 for e in drops if e["system"].get("reason_is_fallback"))
    dups = sum(1 for e in events
               if any(t["dup_paragraphs_removed"] > 0 for t in e["source_texts"]))
    stories = Counter(labels[k].get("story_id", "").strip() for k in labeled)
    stories.pop("", None)
    flags = Counter(f for k in labeled for f in labels[k].get("flags", []))
    no_slot = sum(1 for k in labeled
                  if labels[k]["verdict"] == "действие" and not labels[k].get("slots"))

    return dict(
        n_events=len(events), n_labeled=len(labeled),
        coverage=len(labeled) / len(events) if events else 0.0,
        pending=pending, scored=scored, verdicts=verdicts,
        strict=strict, loose=loose,
        slot_hits=hits, slot_total=len(inter), block_hits=block_hits,
        blocks=blocks,
        drops=len(drops), fallback=fb, dups=dups,
        stories=stories, flags=flags, no_slot=no_slot,
        by_id=by_id, labels=labels,
    )


BLOCK_RU = {
    "business": "Бизнес", "finance": "Финансы", "health": "Здоровье",
    "family": "Семья", "technology": "Технологии",
    "future_vision": "Будущее", "security": "Безопасность",
}


def render_markdown(m, fingerprint=""):
    L = []
    a = L.append
    a("# Базовая линия — events_v1")
    a("")
    a(f"Code fingerprint: `{fingerprint}`")
    a(f"Размечено: {m['n_labeled']} / {m['n_events']} · в зачёте: {len(m['scored'])} · PENDING: {len(m['pending'])}")
    a("")
    a("## Распределение вердиктов")
    for k, n in m["verdicts"].most_common():
        a(f"- {k}: {n}")
    a("")
    for name, key in (("строгий: только «действие»", "strict"),
                      ("мягкий: «действие» + «знание»", "loose")):
        b = m[key]
        a(f"## Бинарная релевантность — {name}")
        a(f"- TP {b['tp']} · FP {b['fp']} · FN {b['fn']} · TN {b['tn']}")
        a(f"- precision {b['precision']:.2f} · recall {b['recall']:.2f} · F1 {b['f1']:.2f}")
        a("")
    a("## Ложные срабатывания")
    for k in m["strict"]["fp_ids"]:
        e = m["by_id"][k]
        a(f"- [{k}] {e['title']} → `{e['system'].get('exposure_ref')}`")
    if not m["strict"]["fp_ids"]:
        a("- нет")
    a("")
    a("## Пропуски")
    for k in m["strict"]["fn_ids"]:
        e = m["by_id"][k]
        a(f"- [{k}] {e['title']}")
        a(f"      ваши слоты: {m['labels'][k].get('slots')}")
        a(f"      причина системы: {e['system'].get('discard_reason')}")
    if not m["strict"]["fn_ids"]:
        a("- нет")
    a("")
    a("## Точность выбора слота")
    a(f"- среди совпавших по релевантности: {m['slot_hits']} / {m['slot_total']}")
    a("")
    a("## Recall по блокам профиля")
    for b, d in sorted(m["blocks"].items(), key=lambda x: -x[1]["total"]):
        a(f"- {BLOCK_RU.get(b, b)}: {d['hit']} / {d['total']}")
    a("")
    a("## Замеры дефектов")
    a(f"- D6 fallback-причины: {m['fallback']} / {m['drops']}")
    a(f"- D2 события с дублями текста: {m['dups']} / {m['n_events']}")
    frag = {k: n for k, n in m["stories"].items() if n > 1}
    a(f"- D5 сюжеты, разбитые на несколько events: {frag if frag else 'не отмечены'}")
    a(f"- D8 действия без слота: {m['no_slot']}")
    a(f"- отметки качества: {dict(m['flags']) if m['flags'] else 'нет'}")
    a("")
    a("## Что это значит")
    a("Числа выше — точка отсчёта. Любое изменение reasoning проверяется повторным "
      "замером на этом же датасете с тем же sha256. Сравнение по code fingerprint.")
    return "\n".join(L)
