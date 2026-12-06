"""Проверка гипотезы: поднимает ли embedding-retrieval размеченные слоты наверх.
Gate не затрагивается, только эмбеддинги."""
import json
from pathlib import Path

import ollama
import yaml

from slot_catalog import CATALOG

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "reports"
OUT.mkdir(exist_ok=True)


def embed(text, model):
    r = ollama.embeddings(model=model, prompt=text[:4000])
    return r.get("embedding") if isinstance(r, dict) else getattr(r, "embedding", None)


def cos(a, b):
    if not a or not b:
        return 0.0
    d = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(x * x for x in b) ** 0.5
    return d / (na * nb) if na and nb else 0.0


def subtree(profile, path):
    cur = profile
    for p in path.split("."):
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return ""

    def flat(x):
        if isinstance(x, dict):
            return " ".join(flat(v) for k, v in x.items() if k != "keywords")
        if isinstance(x, list):
            return " ".join(flat(v) for v in x)
        return str(x)
    return flat(cur)


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    profile = yaml.safe_load((ROOT / "profile.yaml").read_text(encoding="utf-8"))
    fx = json.loads((ROOT / "fixtures" / "events_v1.json").read_text(encoding="utf-8"))
    labels = json.loads((ROOT / "fixtures" / "labels_v1.json").read_text(encoding="utf-8")).get("labels", {})
    model = cfg["llm"]["embed_model"]

    slot_vecs = []
    for c in CATALOG:
        desc = f"{c['group']}. {c['ru']}. {c['hint']}. {subtree(profile, c['path'])}"
        v = embed(desc, model)
        slot_vecs.append((c["path"], f"{c['group']} · {c['ru']}", v))
    print(f"Слотов векторизовано: {len(slot_vecs)}")

    rows, pairs = [], []
    for e in fx["events"]:
        eid = str(e["event_id"])
        lab = labels.get(eid)
        if not lab or not lab.get("slots"):
            continue
        text = f"{e['title']}. {e['summary_model']}"
        ev = embed(text, model)
        ranked = sorted(((cos(ev, v), p, n) for p, n, v in slot_vecs), reverse=True)
        top = [(p, n, s) for s, p, n in ranked]
        ranks = {}
        for slot in lab["slots"]:
            r = next((i + 1 for i, (p, _, _) in enumerate(top) if p == slot), None)
            ranks[slot] = r
            pairs.append((eid, lab["verdict"], slot, r))
        rows.append((eid, lab["verdict"], e["title"], ranks, top[:5]))

    L = ["# Проверка retrieval-гипотезы", ""]
    strict = [p for p in pairs if p[1] == "действие"]
    for k in (1, 3, 5, 8):
        hit = sum(1 for _, _, _, r in strict if r and r <= k)
        L.append(f"- recall@{k} (действие): {hit}/{len(strict)}")
    allp = pairs
    for k in (3, 5):
        hit = sum(1 for _, _, _, r in allp if r and r <= k)
        L.append(f"- recall@{k} (все со слотами): {hit}/{len(allp)}")
    L.append("")
    L.append("## Ранги ваших слотов")
    for eid, verdict, title, ranks, top in rows:
        L.append(f"- [{eid}] ({verdict}) {title[:66]}")
        for slot, r in ranks.items():
            L.append(f"      {slot} → ранг {r if r else 'не найден'}")
    L.append("")
    L.append("## Top-5 кандидатов по спорным событиям")
    focus = {"8", "15", "21", "28", "36", "9", "19", "37", "40"}
    for eid, verdict, title, ranks, top in rows:
        if eid not in focus:
            continue
        L.append(f"- [{eid}] {title[:66]}")
        for p, n, s in top:
            L.append(f"      {s:.3f}  {n}")
    text = "\n".join(L)
    (OUT / "probe_retrieval.md").write_text(text, encoding="utf-8")
    print(text)
    print(f"\nСохранено: reports/probe_retrieval.md")


if __name__ == "__main__":
    main()
