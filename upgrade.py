from pathlib import Path


def patch(path, old, new, label):
    p = Path(path)
    s = p.read_text(encoding="utf-8")
    if old not in s:
        if new.strip() and new in s:
            print(f"  = {label}: уже применён")
            return
        raise SystemExit(f"  ! {label}: фрагмент не найден в {path}")
    p.write_text(s.replace(old, new, 1), encoding="utf-8")
    print(f"  + {label}")


print("db.py")
patch("db.py",
"""        self.conn.executescript(SCHEMA)
        self.conn.commit()
""",
"""        self.conn.executescript(SCHEMA)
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
""", "миграция predictions")

patch("db.py",
'''    def add_prediction(self, statement, trigger, check_date, confidence, exposure_ref):
        return self.execute(
            "INSERT INTO predictions (statement,trigger_condition,check_date,confidence,exposure_ref,created_at)"
            " VALUES (?,?,?,?,?,?)",
            (statement, trigger, check_date, confidence, exposure_ref, now()),
        )
''',
'''    def add_prediction(self, statement, trigger, check_date, confidence, exposure_ref,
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
''', "add_prediction + basis")

print("pipeline.py")
patch("pipeline.py",
"def parse_json(content):",
'''def cosine_sim(a, b):
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(x * x for x in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def profile_keyword_hits(profile, text):
    low = (text or "").lower()
    out = []

    def walk(node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "keywords" and isinstance(v, list):
                    hits = [str(w) for w in v if str(w).lower() in low]
                    if hits:
                        out.append({"slot": path or "profile", "hits": hits})
                else:
                    walk(v, f"{path}.{k}" if path else k)

    walk(profile, "")
    return out


def ground_facts(facts, source_text):
    low = (source_text or "").lower()
    for key in ("numbers", "entities"):
        kept = []
        for item in facts.get(key) or []:
            s = str(item)
            if key == "numbers":
                digits = re.findall(r"\\d+", s)
                if digits and all(d in low for d in digits):
                    kept.append(s)
            else:
                words = [w for w in s.split() if len(w) > 3]
                if s.lower() in low or any(w.lower() in low for w in words):
                    kept.append(s)
        facts[key] = kept
    return facts


def parse_json(content):''', "helpers: cosine / keyword hits / grounding")

patch("pipeline.py",
'''        if not data.get("what_happened"):
            data["what_happened"] = row["title"]''',
'''        data = ground_facts(data, row["text"])
        if not data.get("what_happened"):
            data["what_happened"] = row["title"]''', "заземление фактов")

patch("pipeline.py",
'''        data = llm_json(
            prompts.RELEVANCE.format(profile=ptext, event=json.dumps(compact_event(ev), ensure_ascii=False)),
            config, max_tokens=600,
        )''',
'''        hay = " ".join([ev["title"], ev["summary"], json.dumps(ev["facts"], ensure_ascii=False)])
        hits = profile_keyword_hits(profile, hay)
        hints = "; ".join(f"{h['slot']} (совпало: {', '.join(h['hits'])})" for h in hits) or "нет совпадений"
        data = llm_json(
            prompts.RELEVANCE.format(
                profile=ptext,
                event=json.dumps(compact_event(ev), ensure_ascii=False),
                hints=hints,
            ),
            config, max_tokens=600,
        )''', "подсказки в relevance gate")

s = Path("pipeline.py").read_text(encoding="utf-8")
idx = s.find("def weekly_review(config, db, profile):")
if idx < 0:
    raise SystemExit("  ! weekly_review не найден")

new_weekly = r'''def weekly_review(config, db, profile):
    print("\n=== НЕДЕЛЬНЫЙ СИСТЕМНЫЙ ОБЗОР ===")
    events = db.recent_events(days=7, limit=40)
    if not events:
        print("Нет событий за неделю. Сначала выполните: python main.py ежедневно")
        return None
    ptext = yaml.dump(profile, allow_unicode=True, sort_keys=False)
    etext = "\n".join(f"[{e['id']}] {e['title']}: {e['summary']}" for e in events)
    valid_ids = {int(e["id"]) for e in events}
    today = datetime.now()
    horizon = today + timedelta(days=90)
    min_date = today + timedelta(days=14)

    data = llm_json(
        prompts.SYSTEMIC.format(
            profile=ptext, events=etext,
            today=today.strftime("%Y-%m-%d"),
            min_date=min_date.strftime("%Y-%m-%d"),
            horizon=horizon.strftime("%Y-%m-%d"),
        ),
        config, max_tokens=1800,
    )
    if not isinstance(data, dict):
        print("LLM не вернул результат")
        return None

    rejected = []

    def basis_ids(raw):
        if not isinstance(raw, list) or not raw:
            return None
        try:
            nums = [int(x) for x in raw]
        except Exception:
            return None
        return nums if all(n in valid_ids for n in nums) else None

    second = []
    for h in data.get("second_order") or []:
        if not isinstance(h, dict):
            continue
        ref = h.get("exposure_ref", "")
        if not profile_has_path(profile, ref):
            rejected.append(f"second_order: нет слота '{ref}'")
            continue
        ids = basis_ids(h.get("basis_event_ids"))
        if not ids:
            rejected.append("second_order: нет валидных basis_event_ids")
            continue
        h["basis_event_ids"] = ids
        h["confidence"] = min(clamp(h.get("confidence", 0.3), 0.0, 1.0, 0.3), 0.5)
        second.append(h)

    active = [p for p in db.get_predictions() if p["status"] == "ожидает"]
    active_vecs = []
    for p in active:
        v = embed(p["statement"], config)
        if v:
            active_vecs.append((p["id"], v))

    preds = []
    for p in data.get("predictions") or []:
        if len(preds) >= config["pipeline"]["max_predictions_weekly"]:
            break
        if not isinstance(p, dict):
            continue
        stmt = (p.get("statement") or "").strip()
        trig = (p.get("trigger_condition") or "").strip()
        target = (p.get("measurable_target") or "").strip()
        source = (p.get("verification_source") or "").strip()
        ref = p.get("exposure_ref", "")

        if not stmt or not trig:
            rejected.append("prediction: пустое утверждение или триггер")
            continue
        if not profile_has_path(profile, ref):
            rejected.append(f"prediction: нет слота '{ref}'")
            continue
        ids = basis_ids(p.get("basis_event_ids"))
        if not ids:
            rejected.append("prediction: нет валидных basis_event_ids")
            continue
        if not target or not re.search(r"\d", target):
            rejected.append(f"prediction: неизмеримая цель '{target}'")
            continue
        if not source:
            rejected.append("prediction: нет verification_source")
            continue
        try:
            check = datetime.strptime(p.get("check_date", ""), "%Y-%m-%d")
        except Exception:
            rejected.append("prediction: невалидная check_date")
            continue
        if not (min_date.date() <= check.date() <= horizon.date()):
            rejected.append(f"prediction: дата {check.date()} вне окна 14-90 дней")
            continue
        years = [int(y) for y in re.findall(r"20\d{2}", stmt)]
        if years and max(years) > check.year:
            rejected.append("prediction: горизонт формулировки позже даты проверки")
            continue

        v = embed(stmt, config)
        dup = None
        if v:
            for pid0, v0 in active_vecs:
                if cosine_sim(v, v0) >= 0.90:
                    dup = pid0
                    break
        if dup:
            rejected.append(f"prediction: смысловой дубликат #{dup}")
            continue

        conf = min(clamp(p.get("confidence", 0.4), 0.0, 1.0, 0.4), 0.6)
        pid = db.add_prediction(stmt, trig, p.get("check_date", ""), conf, ref,
                                basis=ids, measurable_target=target, verification_source=source)
        if v:
            active_vecs.append((pid, v))
        p["confidence"] = conf
        p["basis_event_ids"] = ids
        preds.append((pid, p))

    stamp = today.strftime("%Y-%m-%d")
    L = [f"# Недельный системный обзор — {stamp}", "", f"Событий за неделю: {len(events)}", ""]
    L += ["## Тренды", ""]
    for t in data.get("trends") or []:
        L.append(f"- {t}")
    L += ["", "## Второй порядок (гипотезы, не факты)", ""]
    if second:
        for h in second:
            L.append(f"- **{h.get('hypothesis', '')}**")
            L.append(f"  - Слот: `{h.get('exposure_ref', '')}` | Уверенность: {h.get('confidence', 0.3):.2f}")
            L.append(f"  - Основание: события {h.get('basis_event_ids', [])}")
            L.append(f"  - Опровергнет: {h.get('falsifier', '')}")
    else:
        L.append("Валидных гипотез второго порядка нет.")
    L += ["", "## Противоречия между источниками", ""]
    for c in data.get("contradictions") or []:
        L.append(f"- {c}")
    L += ["", "## Прогнозы", ""]
    if preds:
        for pid, p in preds:
            L.append(f"### Прогноз #{pid}")
            L.append(f"- Утверждение: {p.get('statement', '')}")
            L.append(f"- Триггер: {p.get('trigger_condition', '')}")
            L.append(f"- Измеримая цель: {p.get('measurable_target', '')}")
            L.append(f"- Где проверить: {p.get('verification_source', '')}")
            L.append(f"- Основание: события {p.get('basis_event_ids', [])}")
            L.append(f"- Дата проверки: {p.get('check_date', '')} | Уверенность: {p.get('confidence', 0.4):.2f}")
            L.append(f"- Слот: `{p.get('exposure_ref', '')}`")
            L.append("")
    else:
        L.append("Валидных прогнозов не сформировано.")
    if rejected:
        L += ["## Отклонено системным фильтром", ""]
        for r in rejected[:12]:
            L.append(f"- {r}")
        L.append("")
    L += ["## Проверка прогнозов", "```",
          "python main.py прогнозы --status ожидает",
          "python main.py сбылся ID --outcome \"что произошло\"",
          "python main.py не_сбылся ID --outcome \"что произошло\"",
          "```", ""]

    path = Path(config["output"]["digests_dir"]) / f"weekly_{stamp}.md"
    path.write_text("\n".join(L), encoding="utf-8")
    print(f"  Обзор: {path}")
    print(f"  Валидных прогнозов: {len(preds)} | отклонено: {len(rejected)}")
    return path
'''
Path("pipeline.py").write_text(s[:idx] + new_weekly, encoding="utf-8")
print("  + weekly_review v3")

print("main.py")
patch("main.py",
"def main():",
'''def cmd_pred_clean(args):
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


def main():''', "команды: чистка / отклонение / диагностика")

patch("main.py",
"    args = p.parse_args()",
'''    sub.add_parser("прогнозы-чистка").set_defaults(func=cmd_pred_clean)

    prj = sub.add_parser("прогноз-отклонить")
    prj.add_argument("id", type=int)
    prj.add_argument("--outcome", default="")
    prj.set_defaults(func=cmd_pred_reject)

    dg2 = sub.add_parser("диагностика")
    dg2.add_argument("--limit", type=int, default=30)
    dg2.set_defaults(func=cmd_diag)

    args = p.parse_args()''', "парсеры новых команд")

print("\n✅ upgrade завершён")
