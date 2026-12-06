from pathlib import Path

p = Path("ui.py")
s = p.read_text(encoding="utf-8")


def rep(old, new, label):
    global s
    if old not in s:
        raise SystemExit(f"!! не найдено: {label}")
    s = s.replace(old, new, 1)
    print("  +", label)


rep("import json\nimport os\nimport signal\n",
    "import json\nimport os\nimport platform\nimport signal\n",
    "import platform")

rep('["Пульт", "Дайджест", "Архив", "Прогнозы", "Диагностика"]',
    '["Пульт", "Дайджест", "Архив", "Прогнозы", "Диагностика", "Логи"]',
    "пункт меню Логи")

rep('''{"Пульт": page_control, "Дайджест": page_digest, "Архив": page_archive,
 "Прогнозы": page_predictions, "Диагностика": page_diag}[page]()''',
    '''{"Пульт": page_control, "Дайджест": page_digest, "Архив": page_archive,
 "Прогнозы": page_predictions, "Диагностика": page_diag, "Логи": page_logs}[page]()''',
    "роутинг страницы Логи")

rep('''    st.code(tail(j["log"]) or "(лог пуст)", language="text")''',
    '''    st.code(tail(j["log"]) or "(лог пуст)", language="text")
    st.checkbox("Включать лог этой задачи в пакет для отправки", value=True, key="inc_current_job")''',
    "чекбокс текущего лога")

NEW = r'''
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
    for mod in ("streamlit", "ollama", "chromadb", "feedparser", "trafilatura", "yaml", "pandas"):
        try:
            m = __import__(mod)
            L.append(f"{mod}: {getattr(m, '__version__', 'unknown')}")
        except Exception as e:
            L.append(f"{mod}: ошибка импорта {e}")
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
            tag = "PASS" if r["exposure_ref"] else "DROP"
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


'''

rep("# ---------------- shell ----------------", NEW + "# ---------------- shell ----------------",
    "страница Логи")

p.write_text(s, encoding="utf-8")
print("\n✅ ui.py: добавлен раздел «Логи»")
