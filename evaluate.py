"""Фаза 0: замер базовой линии. Вся логика расчёта — в metrics.py."""
import hashlib
import json
from pathlib import Path

from metrics import compute, render_markdown

ROOT = Path(__file__).resolve().parent
FX = ROOT / "fixtures" / "events_v1.json"
LB = ROOT / "fixtures" / "labels_v1.json"
OUT = ROOT / "reports"
OUT.mkdir(exist_ok=True)


def main():
    if not FX.exists():
        raise SystemExit("Нет fixtures/events_v1.json → выполните: python export_fixtures.py")
    if not LB.exists():
        raise SystemExit("Нет fixtures/labels_v1.json → разметьте события в label_app.py")

    fx = json.loads(FX.read_text(encoding="utf-8"))
    labels = json.loads(LB.read_text(encoding="utf-8")).get("labels", {})
    if not labels:
        raise SystemExit("Разметка пуста. Откройте label_app.py и разметьте события.")

    fingerprint = hashlib.sha256(
        b"".join((ROOT / f).read_bytes() for f in ("pipeline.py", "prompts.py", "config.yaml"))
    ).hexdigest()[:16]

    m = compute(fx["events"], labels)
    report = render_markdown(m, fingerprint)
    text = report + f"\n\n---\nДатасет: {fx['version']} · sha256 `{fx['sha256'][:16]}`\n"

    path = OUT / "baseline_v1.md"
    path.write_text(text, encoding="utf-8")

    print(text)
    print(f"\nСохранено: {path}")


if __name__ == "__main__":
    main()
