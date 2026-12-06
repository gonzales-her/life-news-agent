import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS raw_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT UNIQUE,
    title TEXT,
    text TEXT,
    source TEXT,
    reliability REAL,
    fetched_at TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cluster_key TEXT UNIQUE,
    title TEXT,
    summary TEXT,
    facts_json TEXT,
    sources_json TEXT,
    first_seen TEXT,
    last_seen TEXT
);
CREATE TABLE IF NOT EXISTS processed_events (
    event_id INTEGER PRIMARY KEY,
    processed_at TEXT
);
CREATE TABLE IF NOT EXISTS hypotheses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER,
    exposure_ref TEXT,
    mechanism TEXT,
    confidence REAL,
    assumptions_json TEXT,
    falsifier TEXT,
    counter_json TEXT,
    discard_reason TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS action_cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hypothesis_id INTEGER,
    event_id INTEGER,
    category TEXT,
    title TEXT,
    action TEXT,
    first_step TEXT,
    effort_min INTEGER,
    deadline TEXT,
    impact INTEGER,
    urgency INTEGER,
    confidence REAL,
    novelty REAL,
    score REAL,
    status TEXT DEFAULT 'новая',
    created_at TEXT,
    digest_date TEXT
);
CREATE TABLE IF NOT EXISTS blacklist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item TEXT,
    reason TEXT,
    event_id INTEGER,
    created_at TEXT,
    active INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS watchlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    condition TEXT,
    review_date TEXT,
    event_id INTEGER,
    created_at TEXT,
    active INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    statement TEXT,
    trigger_condition TEXT,
    check_date TEXT,
    confidence REAL,
    exposure_ref TEXT,
    status TEXT DEFAULT 'ожидает',
    outcome TEXT,
    resolved_at TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    card_id INTEGER,
    reaction TEXT,
    comment TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_type TEXT,
    started_at TEXT,
    finished_at TEXT,
    status TEXT,
    stats_json TEXT
);
"""


def now():
    return datetime.now().isoformat(timespec="seconds")


def today():
    return datetime.now().strftime("%Y-%m-%d")


def jdump(x):
    return json.dumps(x, ensure_ascii=False)


def jload(s, default):
    try:
        return json.loads(s) if s else default
    except Exception:
        return default


class DB:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        self._migrate()

    def _migrate(self):
        cols = {r["name"] for r in self.many("PRAGMA table_info(predictions)")}
        for col, ddl in [
            ("basis_json", "ALTER TABLE predictions ADD COLUMN basis_json TEXT"),
            ("measurable_target", "ALTER TABLE predictions ADD COLUMN measurable_target TEXT"),
            ("verification_source", "ALTER TABLE predictions ADD COLUMN verification_source TEXT"),
        ]:
            if col not in cols:
                self.execute(ddl)

    def close(self):
        self.conn.close()

    def one(self, sql, params=()):
        r = self.conn.execute(sql, params).fetchone()
        return dict(r) if r else None

    def many(self, sql, params=()):
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def execute(self, sql, params=()):
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur.lastrowid

    # --- raw ---
    def add_raw(self, url, title, text, source, reliability):
        if self.one("SELECT id FROM raw_items WHERE url=?", (url,)):
            return None
        return self.execute(
            "INSERT INTO raw_items (url,title,text,source,reliability,fetched_at) VALUES (?,?,?,?,?,?)",
            (url, title, text, source, reliability, now()),
        )

    def get_raw(self, rid):
        return self.one("SELECT * FROM raw_items WHERE id=?", (rid,))

    # --- events ---
    def upsert_event(self, cluster_key, title, summary, facts, sources):
        row = self.one("SELECT id FROM events WHERE cluster_key=?", (cluster_key,))
        if row:
            self.execute("UPDATE events SET last_seen=? WHERE id=?", (now(), row["id"]))
            return row["id"], False
        eid = self.execute(
            "INSERT INTO events (cluster_key,title,summary,facts_json,sources_json,first_seen,last_seen)"
            " VALUES (?,?,?,?,?,?,?)",
            (cluster_key, title, summary, jdump(facts), jdump(sources), now(), now()),
        )
        return eid, True

    def is_processed(self, event_id):
        return self.one("SELECT event_id FROM processed_events WHERE event_id=?", (event_id,)) is not None

    def mark_processed(self, event_id):
        self.execute(
            "INSERT OR REPLACE INTO processed_events (event_id,processed_at) VALUES (?,?)",
            (event_id, now()),
        )

    def recent_events(self, days=7, limit=60):
        cutoff = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
        return self.many(
            "SELECT * FROM events WHERE last_seen>=? ORDER BY last_seen DESC LIMIT ?",
            (cutoff, limit),
        )

    # --- hypotheses ---
    def add_hypothesis(self, event_id, exposure_ref, mechanism, confidence,
                       assumptions, falsifier, counter=None, discard_reason=None):
        return self.execute(
            "INSERT INTO hypotheses (event_id,exposure_ref,mechanism,confidence,assumptions_json,"
            "falsifier,counter_json,discard_reason,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (event_id, exposure_ref, mechanism, confidence, jdump(assumptions or []),
             falsifier, jdump(counter or []), discard_reason, now()),
        )

    # --- cards ---
    def add_card(self, **k):
        return self.execute(
            "INSERT INTO action_cards (hypothesis_id,event_id,category,title,action,first_step,"
            "effort_min,deadline,impact,urgency,confidence,novelty,score,created_at,digest_date)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (k["hypothesis_id"], k["event_id"], k["category"], k["title"], k["action"],
             k["first_step"], k["effort_min"], k["deadline"], k["impact"], k["urgency"],
             k["confidence"], k["novelty"], k["score"], now(), k["digest_date"]),
        )

    def get_card(self, cid):
        return self.one("SELECT * FROM action_cards WHERE id=?", (cid,))

    def all_cards(self, limit=30):
        return self.many("SELECT * FROM action_cards ORDER BY id DESC LIMIT ?", (limit,))

    def set_card_status(self, cid, status):
        self.execute("UPDATE action_cards SET status=? WHERE id=?", (status, cid))

    def add_feedback(self, cid, reaction, comment=""):
        self.execute(
            "INSERT INTO feedback (card_id,reaction,comment,created_at) VALUES (?,?,?,?)",
            (cid, reaction, comment, now()),
        )

    def feedback_stats(self):
        return self.many("SELECT reaction, COUNT(*) AS n FROM feedback GROUP BY reaction ORDER BY n DESC")

    # --- blacklist / watchlist ---
    def add_blacklist(self, item, reason, event_id):
        return self.execute(
            "INSERT INTO blacklist (item,reason,event_id,created_at) VALUES (?,?,?,?)",
            (item, reason, event_id, now()),
        )

    def get_blacklist(self):
        return self.many("SELECT * FROM blacklist WHERE active=1 ORDER BY id DESC")

    def add_watchlist(self, condition, review_date, event_id):
        return self.execute(
            "INSERT INTO watchlist (condition,review_date,event_id,created_at) VALUES (?,?,?,?)",
            (condition, review_date, event_id, now()),
        )

    # --- predictions ---
    def add_prediction(self, statement, trigger, check_date, confidence, exposure_ref,
                       basis=None, measurable_target="", verification_source=""):
        return self.execute(
            "INSERT INTO predictions (statement,trigger_condition,check_date,confidence,exposure_ref,"
            "created_at,basis_json,measurable_target,verification_source) VALUES (?,?,?,?,?,?,?,?,?)",
            (statement, trigger, check_date, confidence, exposure_ref, now(),
             jdump(basis or []), measurable_target, verification_source),
        )

    def ungrounded_predictions(self):
        return self.many(
            "SELECT * FROM predictions WHERE status='ожидает' AND "
            "(basis_json IS NULL OR basis_json='' OR basis_json='[]')"
        )

    def reject_prediction(self, pid, reason):
        self.execute(
            "UPDATE predictions SET status='отклонён', outcome=?, resolved_at=? WHERE id=?",
            (reason, now(), pid),
        )

    def get_predictions(self, status=None):
        if status:
            return self.many("SELECT * FROM predictions WHERE status=? ORDER BY check_date", (status,))
        return self.many("SELECT * FROM predictions ORDER BY check_date")

    def due_predictions(self, days=7):
        end = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")
        return self.many(
            "SELECT * FROM predictions WHERE status='ожидает' AND check_date<>'' AND check_date<=?"
            " ORDER BY check_date",
            (end,),
        )

    def resolve_prediction(self, pid, status, outcome=""):
        self.execute(
            "UPDATE predictions SET status=?, outcome=?, resolved_at=? WHERE id=?",
            (status, outcome, now(), pid),
        )

    # --- runs ---
    def start_run(self, run_type):
        return self.execute(
            "INSERT INTO runs (run_type,started_at,status) VALUES (?,?,?)",
            (run_type, now(), "running"),
        )

    def finish_run(self, run_id, status, stats):
        self.execute(
            "UPDATE runs SET finished_at=?, status=?, stats_json=? WHERE id=?",
            (now(), status, jdump(stats), run_id),
        )
