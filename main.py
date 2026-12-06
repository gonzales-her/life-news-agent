import argparse
import sys
from pathlib import Path

import yaml

import pipeline
import preflight
from db import DB


def load_yaml(path):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def ctx():
    config = load_yaml("config.yaml")
    profile = load_yaml("profile.yaml")
    return config, profile, DB(config["storage"]["sqlite_path"])


def guard(skip):
    if skip:
        return True
    if not preflight.run():
        print("\nPreflight не пройден. Запуск отменён.")
        sys.exit(1)
    return True


def cmd_check(args):
    sys.exit(0 if preflight.run() else 1)


def cmd_test(args):
    config, _, _ = ctx()
    print("Smoke-тест LLM и embeddings")
    data = pipeline.llm_json('Верни только JSON: {"ok": true}', config, fast=True, max_tokens=60)
    print(f"  fast_model JSON: {data}")
    data2 = pipeline.llm_json('Верни только JSON: {"ok": true}', config, max_tokens=60)
    print(f"  main_model JSON: {data2}")
    vec = pipeline.embed("проверка связи", config)
    print(f"  embedding размерность: {len(vec) if vec else 0}")
    ok = bool(data) and bool(data2) and bool(vec)
    print("\n✅ SMOKE-ТЕСТ ПРОЙДЕН" if ok else "\n❌ SMOKE-ТЕСТ НЕ ПРОЙДЕН")
    sys.exit(0 if ok else 1)


def cmd_daily(args):
    guard(args.skip_preflight)
    config, profile, db = ctx()
    run_id = db.start_run("daily")
    try:
        raw = pipeline.collect(config, db)
        if not raw:
            print("\nНовых публикаций нет. Дайджест не пересобираем.")
            db.finish_run(run_id, "ok", {"raw": 0})
            return
        items = pipeline.extract_facts(config, db, raw)
        events = pipeline.cluster_events(config, db, items)
        relevant, discarded = pipeline.relevance_gate(config, db, profile, events)
        cards = pipeline.design_actions(config, db, profile, relevant)
        actions, watch = pipeline.select(config, cards)
        stats = {"raw": len(raw), "events": len(events), "relevant": len(relevant), "cards": len(cards)}
        path = pipeline.render_daily(config, db, actions, watch, discarded, stats)
        db.finish_run(run_id, "ok", stats)
        print(f"\nГотово: {path}")
    except Exception as e:
        db.finish_run(run_id, "error", {"error": str(e)})
        print(f"\nОшибка: {e}")
        raise
    finally:
        db.close()


def cmd_weekly(args):
    guard(args.skip_preflight)
    config, profile, db = ctx()
    run_id = db.start_run("weekly")
    try:
        path = pipeline.weekly_review(config, db, profile)
        db.finish_run(run_id, "ok", {"path": str(path) if path else None})
    finally:
        db.close()


def cmd_digest(args):
    config = load_yaml("config.yaml")
    d = Path(config["output"]["digests_dir"])
    kind = "weekly" if getattr(args, "weekly", False) else "daily"
    date = getattr(args, "date", None)

    if date:
        path = d / f"{kind}_{date}.md"
        if not path.exists():
            print(f"Нет файла: {path}")
            return
        print(path.read_text(encoding="utf-8"))
        return

    files = sorted(d.glob(f"{kind}_*.md"))
    if not files:
        print(f"Нет файлов {kind}_*.md. Выполните: python main.py ежедневно")
        return
    print(files[-1].read_text(encoding="utf-8"))


def cmd_list(args):
    config, _, db = ctx()
    rows = db.all_cards(limit=args.limit)
    print(f"{'ID':<5}{'Категория':<18}{'Статус':<12}{'Score':<8}Заголовок")
    print("-" * 95)
    for c in rows:
        print(f"{c['id']:<5}{c['category']:<18}{c['status']:<12}{c['score']:<8.2f}{c['title'][:45]}")
    print("\nОбратная связь:")
    for r in db.feedback_stats():
        print(f"  {r['reaction']}: {r['n']}")
    db.close()


def cmd_feedback(args):
    mapping = {"принять": "принята", "отклонить": "отклонена", "сделал": "сделана", "знал": "уже_знал"}
    config, _, db = ctx()
    if not db.get_card(args.id):
        print(f"Карточка {args.id} не найдена")
        db.close()
        sys.exit(1)
    status = mapping[args.command]
    db.set_card_status(args.id, status)
    db.add_feedback(args.id, args.command, args.comment)
    print(f"Карточка {args.id}: {status}")
    db.close()


def cmd_predictions(args):
    config, _, db = ctx()
    rows = db.get_predictions(status=args.status)
    if not rows:
        print("Прогнозов нет. Выполните: python main.py обзор")
        db.close()
        return
    print(f"{'ID':<5}{'Статус':<14}{'Дата':<13}{'Conf':<7}Прогноз")
    print("-" * 100)
    for p in rows:
        print(f"{p['id']:<5}{p['status']:<14}{p['check_date']:<13}{p['confidence']:<7.2f}{p['statement'][:50]}")
    db.close()


def cmd_resolve(args):
    mapping = {"сбылся": "сбылся", "не_сбылся": "не_сбылся", "частично": "частично"}
    config, _, db = ctx()
    db.resolve_prediction(args.id, mapping[args.command], args.outcome)
    print(f"Прогноз {args.id}: {mapping[args.command]}")
    db.close()


def cmd_blacklist(args):
    config, _, db = ctx()
    rows = db.get_blacklist()
    if not rows:
        print("Стоп-лист пуст.")
        db.close()
        return
    for r in rows:
        print(f"[{r['id']}] {r['item']} — {r['reason']} ({r['created_at']})")
    db.close()


def cmd_pred_clean(args):
    config, _, db = ctx()
    rows = db.ungrounded_predictions()
    for r in rows:
        db.reject_prediction(r["id"], "создан до включения фильтра заземления")
        print(f"  отклонён #{r['id']}: {r['statement'][:60]}")
    print(f"Итого отклонено: {len(rows)}")
    db.close()


def cmd_pred_reject(args):
    config, _, db = ctx()
    db.reject_prediction(args.id, args.outcome or "отклонён вручную")
    print(f"Прогноз {args.id}: отклонён")
    db.close()


def cmd_diag(args):
    config, _, db = ctx()
    rows = db.many(
        "SELECT e.id, e.title, h.exposure_ref, h.confidence, h.discard_reason "
        "FROM events e LEFT JOIN hypotheses h ON h.event_id = e.id "
        "ORDER BY e.id DESC LIMIT ?", (args.limit,))
    for r in rows:
        mark = "PASS" if r["exposure_ref"] else "DROP"
        print(f"[{r['id']}] {mark} {r['title'][:65]}")
        if r["exposure_ref"]:
            print(f"      слот: {r['exposure_ref']} conf={r['confidence']}")
        else:
            print(f"      причина: {r['discard_reason']}")
    db.close()


def main():
    p = argparse.ArgumentParser(description="Life News Agent")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("проверить").set_defaults(func=cmd_check)
    sub.add_parser("тест").set_defaults(func=cmd_test)

    d = sub.add_parser("ежедневно")
    d.add_argument("--skip-preflight", action="store_true")
    d.set_defaults(func=cmd_daily)

    w = sub.add_parser("обзор")
    w.add_argument("--skip-preflight", action="store_true")
    w.set_defaults(func=cmd_weekly)

    dg = sub.add_parser("дайджест")
    dg.add_argument("--weekly", action="store_true")
    dg.add_argument("--date", default=None)
    dg.set_defaults(func=cmd_digest)
    sub.add_parser("стоп-лист").set_defaults(func=cmd_blacklist)

    lst = sub.add_parser("список")
    lst.add_argument("--limit", type=int, default=30)
    lst.set_defaults(func=cmd_list)

    for name in ["принять", "отклонить", "сделал", "знал"]:
        s = sub.add_parser(name)
        s.add_argument("id", type=int)
        s.add_argument("--comment", default="")
        s.set_defaults(func=cmd_feedback)

    pr = sub.add_parser("прогнозы")
    pr.add_argument("--status", default=None)
    pr.set_defaults(func=cmd_predictions)

    for name in ["сбылся", "не_сбылся", "частично"]:
        s = sub.add_parser(name)
        s.add_argument("id", type=int)
        s.add_argument("--outcome", default="")
        s.set_defaults(func=cmd_resolve)

    sub.add_parser("прогнозы-чистка").set_defaults(func=cmd_pred_clean)

    prj = sub.add_parser("прогноз-отклонить")
    prj.add_argument("id", type=int)
    prj.add_argument("--outcome", default="")
    prj.set_defaults(func=cmd_pred_reject)

    dg2 = sub.add_parser("диагностика")
    dg2.add_argument("--limit", type=int, default=30)
    dg2.set_defaults(func=cmd_diag)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
