import json
import os
import platform
import signal
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
import yaml

from db import DB

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "logs" / "jobs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
JOB_FILE = ROOT / "logs" / "ui_job.json"

st.set_page_config(page_title="Life News Agent", layout="wide", page_icon="🛰")


def load_yaml(name):
    with open(ROOT / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


CFG = load_yaml("config.yaml")
DB_PATH = ROOT / CFG["storage"]["sqlite_path"]
DIGESTS = ROOT / CFG["output"]["digests_dir"]

REACTIONS = {"принять": "принята", "отклонить": "отклонена", "сделал": "сделана", "знал": "уже_знал"}
CAT_ICON = {
    "ЗАЩИТИТЬ": "🛡", "ИЗБЕГАТЬ": "⛔", "ПРОВЕРИТЬ": "🔎", "СДЕЛАТЬ": "🔧",
    "КУПИТЬ/ПРОДАТЬ": "💰", "ЗАРАБОТАТЬ": "📈", "УЧИТЬСЯ": "📚",
    "НАБЛЮДАТЬ": "👁", "РЕШИТЬ": "🧭",
}


@contextmanager
def db():
    d = DB(str(DB_PATH))
    try:
        yield d
    finally:
        d.close()


# ---------------- jobs ----------------
def job_state():
    if not JOB_FILE.exists():
        return None
    try:
        j = json.loads(JOB_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None
    ef = Path(j["exit_file"])
    j["running"] = not ef.exists()
    j["exit_code"] = ef.read_text().strip() if ef.exists() else None
    return j


def start_job(label, script, args):
    if script == "main.py" and not str(args).strip():
        return False, "Ошибка конфигурации кнопки: не передана подкоманда main.py"
    j = job_state()
    if j and j["running"]:
        return False, "Задача уже выполняется — дождитесь завершения"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log = LOG_DIR / f"{label}_{stamp}.log"
    ef = LOG_DIR / f"{label}_{stamp}.exit"
    cmd = f'"{sys.executable}" -u "{ROOT / script}" {args} > "{log}" 2>&1; echo $? > "{ef}"'
    p = subprocess.Popen(["/bin/zsh", "-c", cmd], cwd=str(ROOT), start_new_session=True)
    JOB_FILE.write_text(json.dumps({
        "label": label, "script": script, "args": args, "pid": p.pid,
        "log": str(log), "exit_file": str(ef),
        "started": datetime.now().isoformat(timespec="seconds"),
    }, ensure_ascii=False), encoding="utf-8")
    return True, f"Запущено: {label}"


def stop_job():
    j = job_state()
    if not j or not j["running"]:
        return
    try:
        os.killpg(os.getpgid(j["pid"]), signal.SIGTERM)
    except Exception:
        pass
    Path(j["exit_file"]).write_text("stopped", encoding="utf-8")


def tail(path, n=80):
    p = Path(path)
    if not p.exists():
        return ""
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-n:])


def render_job():
    j = job_state()
    if not j:
        st.info("Задач пока не запускали из UI.")
        return
    if j["running"]:
        started = datetime.fromisoformat(j["started"])
        secs = int((datetime.now() - started).total_seconds())
        st.warning(f"⏳ Выполняется **{j['label']}** — {secs // 60} мин {secs % 60} сек")
        if st.button("Остановить", key="stop_job"):
            stop_job()
            st.rerun()
    else:
        code = j.get("exit_code")
        if code == "0":
            st.success(f"✅ {j['label']} завершён успешно")
        elif code == "2":
            st.error(f"❌ {j['label']}: ошибка аргументов командной строки (код 2)")
        else:
            st.error(f"❌ {j['label']} завершён с кодом {code} — смотрите лог ниже")
    st.code(tail(j["log"]) or "(лог пуст)", language="text")
    st.checkbox("Включать лог этой задачи в пакет для отправки", value=True, key="inc_current_job")


live_job = st.fragment(run_every=5)(render_job) if hasattr(st, "fragment") else render_job


def feedback(cid, reaction, comment=""):
    with db() as d:
        d.set_card_status(cid, REACTIONS[reaction])
        d.add_feedback(cid, reaction, comment)


# ---------------- pages ----------------
def page_control():
    st.header("Пульт управления")
    skip = st.checkbox("Пропускать preflight (быстрее)", value=True)
    flag = " --skip-preflight" if skip else ""

    c1, c2, c3, c4 = st.columns(4)
    runs = [
        (c1, "Проверка", "проверить", "main.py", "проверить"),
        (c2, "Дневной сбор", "ежедневно", "main.py", "ежедневно" + flag),
        (c3, "Недельный обзор", "обзор", "main.py", "обзор" + flag),
        (c4, "Переоценка", "переоценить", "reevaluate.py", ""),
    ]
    for col, title, label, script, args in runs:
        with col:
            if st.button(title, use_container_width=True):
                ok, msg = start_job(label, script, args)
                st.toast(msg)
                if ok:
                    st.rerun()

    st.subheader("Текущая задача")
    live_job()

    st.subheader("История запусков")
    with db() as d:
        rows = d.many("SELECT * FROM runs ORDER BY id DESC LIMIT 25")
    if rows:
        df = pd.DataFrame(rows)[["id", "run_type", "started_at", "finished_at", "status", "stats_json"]]
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.caption("Запусков ещё не было.")

    st.subheader("Расписание (launchd)")
    st.caption(f"Ежедневно: {CFG['schedule']['daily_cron']} · Недельный: {CFG['schedule']['weekly_cron']}")
    try:
        out = subprocess.run(["launchctl", "list"], capture_output=True, text=True, timeout=10).stdout
        lines = [l for l in out.splitlines() if "life-news-agent" in l]
        st.code("\n".join(lines) if lines else "Задачи launchd не загружены", language="text")
    except Exception as e:
        st.caption(f"launchctl недоступен: {e}")


def page_digest():
    st.header("Дайджест действий")
    with db() as d:
        dates = [r["digest_date"] for r in d.many(
            "SELECT DISTINCT digest_date FROM action_cards ORDER BY digest_date DESC")]
    if not dates:
        st.info("Карточек нет. Запустите дневной сбор на пульте.")
        return

    top = st.columns([2, 2, 2])
    date = top[0].selectbox("Дата", dates, index=0)
    with db() as d:
        cards = d.many("SELECT * FROM action_cards WHERE digest_date=? ORDER BY score DESC", (date,))
    cats = sorted({c["category"] for c in cards})
    sel_cat = top[1].multiselect("Категории", cats, default=cats)
    sel_status = top[2].multiselect("Статусы", sorted({c["status"] for c in cards}),
                                    default=sorted({c["status"] for c in cards}))
    cards = [c for c in cards if c["category"] in sel_cat and c["status"] in sel_status]
    st.caption(f"Карточек: {len(cards)}")

    md = DIGESTS / f"daily_{date}.md"
    if md.exists():
        with st.expander("Исходный Markdown-дайджест"):
            st.markdown(md.read_text(encoding="utf-8"))

    for c in cards:
        icon = CAT_ICON.get(c["category"], "•")
        with st.container(border=True):
            st.markdown(f"### {icon} [{c['category']}] {c['title']}")
            st.caption(f"ID {c['id']} · статус: {c['status']} · приоритет {c['score']:.2f} · "
                       f"уверенность {c['confidence']:.2f} · слот `{c['exposure_ref'] if 'exposure_ref' in c.keys() else ''}`")
            st.write(f"**Действие:** {c['action']}")
            st.write(f"**Первый шаг:** {c['first_step']} — {c['effort_min']} мин")
            if c["deadline"]:
                st.write(f"**Дедлайн:** {c['deadline']}")

            with db() as d:
                hyp = d.one("SELECT * FROM hypotheses WHERE id=?", (c["hypothesis_id"],))
                ev = d.one("SELECT * FROM events WHERE id=?", (c["event_id"],))
            if hyp:
                with st.expander("Обоснование"):
                    st.write(f"**Механизм:** {hyp['mechanism']}")
                    st.write(f"**Допущения:** {hyp['assumptions_json']}")
                    st.write(f"**Что опровергнет:** {hyp['falsifier']}")
                    st.write(f"**Контраргументы:** {hyp['counter_json']}")
            if ev:
                with st.expander("Событие и источники"):
                    st.write(f"**Событие:** {ev['title']}")
                    st.write(ev["summary"])
                    for s in json.loads(ev["sources_json"] or "[]"):
                        st.markdown(f"- [{s['name']}]({s['url']}) · надёжность {s.get('reliability', '?')}")
                        with db() as d:
                            raw = d.one("SELECT text FROM raw_items WHERE url=?", (s["url"],))
                        if raw:
                            st.text(raw["text"][:1500])

            comment = st.text_input("Комментарий", key=f"cm_{c['id']}", placeholder="причина оценки")
            b = st.columns(4)
            for col, (reaction, label) in zip(b, [("принять", "👍 Принять"), ("сделал", "✅ Сделал"),
                                                  ("знал", "🔁 Уже знал"), ("отклонить", "👎 Отклонить")]):
                with col:
                    if st.button(label, key=f"{reaction}_{c['id']}", use_container_width=True):
                        feedback(c["id"], reaction, comment)
                        st.rerun()


def page_archive():
    st.header("Архив выводов")
    kind = st.radio("Тип", ["daily", "weekly"], horizontal=True)
    files = sorted(DIGESTS.glob(f"{kind}_*.md"), reverse=True)
    if not files:
        st.info("Файлов нет.")
        return
    pick = st.selectbox("Файл", files, format_func=lambda p: p.name)
    text = pick.read_text(encoding="utf-8")
    st.download_button("Скачать .md", text, file_name=pick.name)
    st.markdown(text)


def page_predictions():
    st.header("Журнал прогнозов")
    with db() as d:
        rows = d.get_predictions()
    if not rows:
        st.info("Прогнозов нет. Запустите недельный обзор.")
        return

    stats = {}
    for r in rows:
        stats[r["status"]] = stats.get(r["status"], 0) + 1
    cols = st.columns(len(stats))
    for col, (k, v) in zip(cols, stats.items()):
        col.metric(k, v)

    resolved = [r for r in rows if r["status"] in ("сбылся", "не_сбылся")]
    if resolved:
        hit = sum(1 for r in resolved if r["status"] == "сбылся") / len(resolved)
        st.caption(f"Проверено: {len(resolved)} · доля сбывшихся: {hit:.0%}")

    status = st.selectbox("Фильтр", ["все"] + sorted({r["status"] for r in rows}))
    for r in rows:
        if status != "все" and r["status"] != status:
            continue
        with st.container(border=True):
            st.markdown(f"#### #{r['id']} · {r['statement']}")
            st.caption(f"{r['status']} · проверить {r['check_date']} · уверенность {r['confidence']:.2f} · слот `{r['exposure_ref']}`")
            st.write(f"**Триггер:** {r['trigger_condition']}")
            if r.get("measurable_target"):
                st.write(f"**Измеримая цель:** {r['measurable_target']}")
            if r.get("verification_source"):
                st.write(f"**Где проверить:** {r['verification_source']}")
            if r.get("basis_json"):
                st.write(f"**Основание:** события {r['basis_json']}")
            if r["outcome"]:
                st.info(f"Итог: {r['outcome']}")
            if r["status"] == "ожидает":
                outcome = st.text_input("Что произошло", key=f"po_{r['id']}")
                b = st.columns(4)
                for col, (cmd, label) in zip(b, [("сбылся", "✅ Сбылся"), ("не_сбылся", "❌ Не сбылся"),
                                                 ("частично", "◐ Частично"), ("отклонён", "🗑 Отклонить")]):
                    with col:
                        if st.button(label, key=f"p{cmd}_{r['id']}", use_container_width=True):
                            with db() as d:
                                if cmd == "отклонён":
                                    d.reject_prediction(r["id"], outcome or "отклонён вручную")
                                else:
                                    d.resolve_prediction(r["id"], cmd, outcome)
                            st.rerun()


def page_diag():
    st.header("Диагностика")
    with db() as d:
        rows = d.many(
            "SELECT e.id, e.title, h.exposure_ref, h.confidence, h.discard_reason "
            "FROM events e LEFT JOIN hypotheses h ON h.event_id=e.id ORDER BY e.id DESC LIMIT 200")
    if rows:
        df = pd.DataFrame(rows)
        df["result"] = df["exposure_ref"].apply(
            lambda x: "PENDING" if pd.isna(x) else ("PASS" if x else "DROP"))
        only_drop = st.checkbox("Только отброшенные")
        if only_drop:
            df = df[df["result"] == "DROP"]
        st.dataframe(df[["id", "result", "title", "exposure_ref", "confidence", "discard_reason"]],
                     use_container_width=True, hide_index=True)

    st.subheader("Стоп-лист")
    with db() as d:
        bl = d.get_blacklist()
    st.dataframe(pd.DataFrame(bl), use_container_width=True, hide_index=True) if bl else st.caption("Пусто.")

    st.subheader("Обратная связь")
    with db() as d:
        fs = d.feedback_stats()
    st.dataframe(pd.DataFrame(fs), use_container_width=True, hide_index=True) if fs else st.caption("Оценок пока нет.")



# ---------------- logs ----------------
LOG_ROOT = ROOT / "logs"
BUNDLES = LOG_ROOT / "bundles"
BUNDLES.mkdir(parents=True, exist_ok=True)
MASK = "•••"


def list_logs():
    seen, out = set(), []
    for f in LOG_ROOT.rglob("*"):
        if not f.is_file() or f.suffix.lower() not in (".log", ".txt", ".exit"):
            continue
        if BUNDLES in f.parents:
            continue
        rp = f.resolve()
        if rp in seen:
            continue
        seen.add(rp)
        out.append(f)
    return sorted(out, key=lambda f: f.stat().st_mtime, reverse=True)


def tail_text(path, n):
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    if n and len(lines) > n:
        return f"[... пропущено {len(lines) - n} строк ...]\n" + "\n".join(lines[-n:]), len(lines)
    return "\n".join(lines), len(lines)


def mask_profile(node):
    if isinstance(node, dict):
        return {k: mask_profile(v) for k, v in node.items()}
    if isinstance(node, list):
        return [MASK] if node else []
    return MASK


def env_report():
    L = [f"python: {sys.version.split()[0]} ({sys.executable})", f"platform: {platform.platform()}"]
    from importlib.metadata import version as _pkg_version
    dists = {"streamlit": "streamlit", "ollama": "ollama", "chromadb": "chromadb",
             "feedparser": "feedparser", "trafilatura": "trafilatura",
             "PyYAML": "PyYAML", "pandas": "pandas", "posthog": "posthog"}
    for label, dist in dists.items():
        try:
            L.append(f"{label}: {_pkg_version(dist)}")
        except Exception as e:
            L.append(f"{label}: не определена ({e})")
    try:
        r = subprocess.run(["ollama", "list"], capture_output=True, text=True, timeout=20)
        L.append("--- ollama list ---")
        L.append(r.stdout.strip() or r.stderr.strip())
    except Exception as e:
        L.append(f"ollama list: {e}")
    try:
        r = subprocess.run(["launchctl", "list"], capture_output=True, text=True, timeout=15)
        rows = [x for x in r.stdout.splitlines() if "life-news-agent" in x]
        L.append("--- launchctl ---")
        L.append("\n".join(rows) if rows else "задачи не загружены")
    except Exception as e:
        L.append(f"launchctl: {e}")
    return "\n".join(L)


def db_report():
    L = []
    with db() as d:
        L.append("--- runs (10) ---")
        for r in d.many("SELECT * FROM runs ORDER BY id DESC LIMIT 10"):
            L.append(f"#{r['id']} {r['run_type']} {r['status']} {r['started_at']} -> {r['finished_at']} {r['stats_json']}")
        L.append("--- cards by category/status ---")
        for r in d.many("SELECT category, status, COUNT(*) AS n FROM action_cards GROUP BY category, status"):
            L.append(f"{r['category']} / {r['status']}: {r['n']}")
        L.append("--- predictions by status ---")
        for r in d.many("SELECT status, COUNT(*) AS n FROM predictions GROUP BY status"):
            L.append(f"{r['status']}: {r['n']}")
        L.append("--- feedback (10) ---")
        for r in d.many("SELECT * FROM feedback ORDER BY id DESC LIMIT 10"):
            L.append(f"card {r['card_id']} {r['reaction']} {r['created_at']} {r['comment']}")
        L.append("--- events + hypotheses (25) ---")
        for r in d.many("SELECT e.id, e.title, h.exposure_ref, h.confidence, h.discard_reason "
                        "FROM events e LEFT JOIN hypotheses h ON h.event_id=e.id ORDER BY e.id DESC LIMIT 25"):
            ref = r["exposure_ref"]
            tag = "PENDING" if ref is None else ("PASS" if ref else "DROP")
            L.append(f"[{r['id']}] {tag} {r['title']}")
            L.append(f"    slot={r['exposure_ref']} conf={r['confidence']} reason={r['discard_reason']}")
    return "\n".join(L)


def preset_files(preset):
    logs = list_logs()
    j = job_state()
    cur = None
    if j and Path(j["log"]).exists():
        cur = Path(j["log"]).resolve()
    if preset == "Последний запуск":
        pick = [cur] if cur else ([logs[0]] if logs else [])
    elif preset == "Дневной сбор":
        pick = [f for f in logs if "ежедневно" in f.name][:1]
        pick += [f for f in logs if f.name.startswith("daily")]
    elif preset == "Недельный обзор":
        pick = [f for f in logs if "обзор" in f.name][:1]
        pick += [f for f in logs if f.name.startswith("weekly")]
    elif preset == "Всё за сегодня":
        today = datetime.now().date()
        pick = [f for f in logs if datetime.fromtimestamp(f.stat().st_mtime).date() == today]
    else:
        pick = logs[:6]
    out, seen = [], set()
    for f in pick:
        if f and f.resolve() not in seen:
            seen.add(f.resolve())
            out.append(f)
    return out, logs


def build_bundle(files, lines, inc_env, inc_cfg, inc_prof, inc_db):
    j = job_state()
    head = ["=" * 78,
            f"ОТЧЁТ life-news-agent · {datetime.now().isoformat(timespec='seconds')}",
            f"проект: {ROOT}"]
    if j:
        head.append(f"задача: {j['label']} · args: {j.get('args') or '(нет)'} · старт: {j['started']}")
        head.append(f"состояние: {'выполняется' if j['running'] else 'завершена, код ' + str(j.get('exit_code'))}")
    head.append("=" * 78)
    parts = ["\n".join(head)]
    if inc_env:
        parts.append("\n########## ОКРУЖЕНИЕ ##########\n" + env_report())
    if inc_cfg:
        parts.append("\n########## config.yaml ##########\n" + (ROOT / "config.yaml").read_text(encoding="utf-8"))
    if inc_prof:
        masked = yaml.dump(mask_profile(load_yaml("profile.yaml")), allow_unicode=True, sort_keys=False)
        parts.append("\n########## profile.yaml (значения скрыты) ##########\n" + masked)
    if inc_db:
        parts.append("\n########## СОСТОЯНИЕ БД ##########\n" + db_report())
    for f in files:
        try:
            body, total = tail_text(f, lines)
        except Exception as e:
            body, total = f"ошибка чтения: {e}", 0
        rel = f.relative_to(ROOT) if f.is_relative_to(ROOT) else f
        parts.append(f"\n########## ЛОГ: {rel} ##########\n"
                     f"[строк всего: {total}, показано: {min(total, lines) if lines else total}]\n{body}")
    return "\n".join(parts)


def page_logs():
    st.header("Логи и пакет для отправки")
    st.caption("Соберите пакет под конкретное действие и скопируйте его одной кнопкой.")

    presets = ["Последний запуск", "Дневной сбор", "Недельный обзор", "Всё за сегодня", "Полная диагностика"]
    preset = st.radio("Пресет", presets, horizontal=True, key="log_preset")
    default_files, all_logs = preset_files(preset)
    full = preset == "Полная диагностика"

    c1, c2, c3 = st.columns([1, 1, 2])
    lines = c1.number_input("Строк из конца файла", 50, 5000, 200 if full else 500, step=50)
    if c2.button("Обновить список", use_container_width=True):
        st.rerun()
    c3.caption(f"Найдено логов: {len(all_logs)}")

    labels = {}
    for f in all_logs:
        rel = str(f.relative_to(ROOT)) if f.is_relative_to(ROOT) else str(f)
        labels[rel] = f"{rel} · {datetime.fromtimestamp(f.stat().st_mtime):%d.%m %H:%M} · {f.stat().st_size // 1024} KB"
    defaults = [str(f.relative_to(ROOT)) for f in default_files if f.is_relative_to(ROOT)]
    chosen = st.multiselect("Файлы в пакете", list(labels.keys()), default=defaults,
                            format_func=lambda k: labels[k], key=f"files_{preset}")

    k1, k2, k3, k4 = st.columns(4)
    inc_env = k1.checkbox("Окружение", value=full)
    inc_cfg = k2.checkbox("config.yaml", value=full)
    inc_prof = k3.checkbox("Профиль (скрыт)", value=full)
    inc_db = k4.checkbox("Состояние БД", value=full)

    if st.button("Собрать пакет", type="primary", use_container_width=True):
        files = [ROOT / c for c in chosen]
        if st.session_state.get("inc_current_job", True):
            j = job_state()
            if j and Path(j["log"]).exists():
                cur = Path(j["log"])
                if cur not in files:
                    files.insert(0, cur)
        st.session_state["bundle"] = build_bundle(files, int(lines), inc_env, inc_cfg, inc_prof, inc_db)
        st.session_state["bundle_name"] = f"report_{datetime.now():%Y%m%d_%H%M%S}.txt"

    bundle = st.session_state.get("bundle")
    if not bundle:
        st.info("Выберите пресет и нажмите «Собрать пакет».")
        return

    size = len(bundle)
    m1, m2, m3 = st.columns(3)
    m1.metric("Символов", size)
    m2.metric("Строк", bundle.count("\n") + 1)
    m3.metric("Файлов", bundle.count("########## ЛОГ:"))
    if size > 80000:
        st.warning("Пакет большой. Уменьшите число строк или количество файлов.")

    st.success("Наведите курсор на блок ниже — в правом верхнем углу появится кнопка копирования.")
    st.code(bundle, language="text")

    b1, b2 = st.columns(2)
    with b1:
        st.download_button("Скачать .txt", bundle, file_name=st.session_state["bundle_name"],
                           use_container_width=True)
    with b2:
        if st.button("Сохранить в logs/bundles", use_container_width=True):
            path = BUNDLES / st.session_state["bundle_name"]
            path.write_text(bundle, encoding="utf-8")
            st.toast(f"Сохранено: {path.name}")

    st.divider()
    st.subheader("Просмотр по файлам")
    for c in chosen:
        f = ROOT / c
        with st.expander(labels.get(c, c)):
            try:
                body, _ = tail_text(f, int(lines))
            except Exception as e:
                body = f"ошибка чтения: {e}"
            st.code(body, language="text")


# ---------------- shell ----------------
with st.sidebar:
    st.title("🛰 Life News Agent")
    page = st.radio("Раздел", ["Пульт", "Дайджест", "Архив", "Прогнозы", "Диагностика", "Логи"])
    st.divider()
    with db() as d:
        n_cards = d.one("SELECT COUNT(*) AS n FROM action_cards")["n"]
        n_pred = d.one("SELECT COUNT(*) AS n FROM predictions WHERE status='ожидает'")["n"]
        last = d.one("SELECT * FROM runs ORDER BY id DESC LIMIT 1")
    st.metric("Карточек всего", n_cards)
    st.metric("Прогнозов ожидает", n_pred)
    if last:
        st.caption(f"Последний запуск: {last['run_type']} · {last['status']} · {last['started_at']}")
    if st.button("Обновить данные", use_container_width=True):
        st.rerun()

{"Пульт": page_control, "Дайджест": page_digest, "Архив": page_archive,
 "Прогнозы": page_predictions, "Диагностика": page_diag, "Логи": page_logs}[page]()
