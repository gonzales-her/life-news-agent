from pathlib import Path


def rep(path, old, new, label):
    p = Path(path)
    s = p.read_text(encoding="utf-8")
    if old not in s:
        if new in s:
            print("  =", label, "(уже применён)")
            return
        raise SystemExit(f"!! не найдено: {label} в {path}")
    p.write_text(s.replace(old, new, 1), encoding="utf-8")
    print("  +", label)


rep("ui.py",
    '''    cmd = f'"{sys.executable}" "{ROOT / script}" {args} > "{log}" 2>&1; echo $? > "{ef}"' '''.rstrip(),
    '''    cmd = f'"{sys.executable}" -u "{ROOT / script}" {args} > "{log}" 2>&1; echo $? > "{ef}"' '''.rstrip(),
    "небуферизованный запуск (-u)")

rep("ui.py",
    '''    for mod in ("streamlit", "ollama", "chromadb", "feedparser", "trafilatura", "yaml", "pandas"):
        try:
            m = __import__(mod)
            L.append(f"{mod}: {getattr(m, '__version__', 'unknown')}")
        except Exception as e:
            L.append(f"{mod}: ошибка импорта {e}")''',
    '''    from importlib.metadata import version as _pkg_version
    dists = {"streamlit": "streamlit", "ollama": "ollama", "chromadb": "chromadb",
             "feedparser": "feedparser", "trafilatura": "trafilatura",
             "PyYAML": "PyYAML", "pandas": "pandas", "posthog": "posthog"}
    for label, dist in dists.items():
        try:
            L.append(f"{label}: {_pkg_version(dist)}")
        except Exception as e:
            L.append(f"{label}: не определена ({e})")''',
    "версии пакетов через metadata")

rep("ui.py",
    '''            tag = "PASS" if r["exposure_ref"] else "DROP"''',
    '''            ref = r["exposure_ref"]
            tag = "PENDING" if ref is None else ("PASS" if ref else "DROP")''',
    "PENDING в отчёте БД")

rep("ui.py",
    '''        df["result"] = df["exposure_ref"].apply(lambda x: "PASS" if x else "DROP")''',
    '''        df["result"] = df["exposure_ref"].apply(
            lambda x: "PENDING" if pd.isna(x) else ("PASS" if x else "DROP"))''',
    "PENDING в таблице диагностики")

rep("pipeline.py",
    "import chromadb\nfrom chromadb.config import Settings\n",
    '''import chromadb
from chromadb.config import Settings


def _silence_chroma_telemetry():
    for mod_path in ("chromadb.telemetry.product.posthog", "chromadb.telemetry.posthog"):
        try:
            mod = __import__(mod_path, fromlist=["Posthog"])
            cls = getattr(mod, "Posthog", None)
            if cls is not None:
                cls.capture = lambda self, event: None
        except Exception:
            pass


_silence_chroma_telemetry()
''',
    "жёсткое отключение телеметрии Chroma")

print("\n✅ патч применён")
