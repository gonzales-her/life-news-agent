from pathlib import Path

p = Path("ui.py")
s = p.read_text(encoding="utf-8")


def rep(old, new, label):
    global s
    if old not in s:
        if new in s:
            print("  =", label, "(уже применён)")
            return
        raise SystemExit(f"!! не найдено: {label}")
    s = s.replace(old, new, 1)
    print("  +", label)


rep('(c1, "Проверка", "проверить", "main.py", ""),',
    '(c1, "Проверка", "проверить", "main.py", "проверить"),',
    "аргумент кнопки Проверка")

rep('''def start_job(label, script, args):
    j = job_state()''',
    '''def start_job(label, script, args):
    if script == "main.py" and not str(args).strip():
        return False, "Ошибка конфигурации кнопки: не передана подкоманда main.py"
    j = job_state()''',
    "guard от пустой подкоманды")

rep('''        if code == "0":
            st.success(f"✅ {j['label']} завершён успешно")''',
    '''        if code == "0":
            st.success(f"✅ {j['label']} завершён успешно")
        elif code == "2":
            st.error(f"❌ {j['label']}: ошибка аргументов командной строки (код 2)")''',
    "расшифровка кода 2")

rep('''            st.error(f"❌ {j['label']} завершён с кодом {code}")''',
    '''            st.error(f"❌ {j['label']} завершён с кодом {code} — смотрите лог ниже")''',
    "подсказка смотреть лог")

p.write_text(s, encoding="utf-8")
print("\n✅ ui.py исправлен")
