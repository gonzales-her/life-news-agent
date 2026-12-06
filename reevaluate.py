import json
from pathlib import Path

import yaml

import pipeline
from db import DB


def load_yaml(path):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def main():
    config = load_yaml("config.yaml")
    profile = load_yaml("profile.yaml")
    db = DB(config["storage"]["sqlite_path"])

    rows = db.recent_events(days=1, limit=200)
    if not rows:
        print("Нет событий за последние сутки.")
        db.close()
        return

    ids = [r["id"] for r in rows]
    print(f"Переоцениваем событий: {len(ids)}")

    # очищаем результаты прежней оценки только для этих событий
    for eid in ids:
        db.execute("DELETE FROM action_cards WHERE event_id=?", (eid,))
        db.execute("DELETE FROM hypotheses WHERE event_id=?", (eid,))
        db.execute("DELETE FROM processed_events WHERE event_id=?", (eid,))
        db.execute("DELETE FROM blacklist WHERE event_id=?", (eid,))
        db.execute("DELETE FROM watchlist WHERE event_id=?", (eid,))

    events = []
    for r in rows:
        events.append({
            "event_id": r["id"],
            "cluster_key": r["cluster_key"],
            "title": r["title"],
            "summary": r["summary"],
            "facts": json.loads(r["facts_json"] or "{}"),
            "sources": json.loads(r["sources_json"] or "[]"),
            "is_new": False,
        })

    relevant, discarded = pipeline.relevance_gate(config, db, profile, events)
    cards = pipeline.design_actions(config, db, profile, relevant)
    actions, watch = pipeline.select(config, cards)

    stats = {
        "raw": len(events),
        "events": len(events),
        "relevant": len(relevant),
        "cards": len(cards),
    }
    path = pipeline.render_daily(config, db, actions, watch, discarded, stats)
    print(f"\nГотово. Дайджест пересобран: {path}")
    db.close()


if __name__ == "__main__":
    main()
