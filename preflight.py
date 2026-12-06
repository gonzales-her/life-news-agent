import sys
import importlib
from pathlib import Path

import yaml
import requests
import feedparser
import ollama

REQUIRED_CONFIG_SECTIONS = [
    "sources", "topics", "keywords", "llm", "pipeline",
    "scoring", "output", "storage", "logging"
]

REQUIRED_PROFILE_BLOCKS = [
    "business", "finance", "health", "family",
    "technology", "future_vision", "security"
]

REQUIRED_PACKAGES = [
    "yaml", "requests", "feedparser", "ollama",
    "chromadb", "trafilatura", "dateutil"
]


def load_yaml(path):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def model_names_from_ollama():
    data = ollama.list()

    if isinstance(data, dict):
        models = data.get("models", [])
    else:
        models = getattr(data, "models", []) or []

    names = set()
    for m in models:
        if isinstance(m, dict):
            name = m.get("name") or m.get("model") or ""
        else:
            name = getattr(m, "name", None) or getattr(m, "model", None) or ""

        name = str(name) if name else ""
        if not name:
            continue

        names.add(name)
        names.add(name.split(":")[0])

    return names


def check_packages(errors):
    print("Проверка Python-зависимостей:")
    for pkg in REQUIRED_PACKAGES:
        try:
            importlib.import_module(pkg)
            print(f"  ✅ {pkg}")
        except Exception as e:
            errors.append(f"Не импортируется пакет {pkg}: {e}")
            print(f"  ❌ {pkg}: {e}")


def check_files_and_structure(errors, warnings):
    print("Проверка файлов и структуры:")

    for path in ["config.yaml", "profile.yaml"]:
        if not Path(path).exists():
            errors.append(f"Нет файла: {path}")
            print(f"  ❌ {path}")
        else:
            print(f"  ✅ {path}")

    if errors:
        return None, None

    config = load_yaml("config.yaml")
    profile = load_yaml("profile.yaml")

    for section in REQUIRED_CONFIG_SECTIONS:
        if section not in config:
            errors.append(f"В config.yaml нет секции: {section}")

    for block in REQUIRED_PROFILE_BLOCKS:
        if block not in profile:
            errors.append(f"В profile.yaml нет блока: {block}")

    for key in ["model", "fast_model", "embed_model"]:
        if key not in config.get("llm", {}):
            errors.append(f"В config.yaml нет llm.{key}")

    sources = config.get("sources", [])
    if not sources:
        errors.append("config.yaml: список sources пуст")

    for i, s in enumerate(sources):
        for key in ["name", "url", "type"]:
            if key not in s:
                errors.append(f"Источник #{i + 1}: нет поля {key}")
        if s.get("type") not in {"rss", "html"}:
            errors.append(f"Источник {s.get('name', i + 1)}: type должен быть rss или html")

    if not errors:
        print("  ✅ config.yaml и profile.yaml структурно валидны")

    return config, profile


def check_ollama(config, errors):
    print("\nПроверка Ollama и моделей:")
    try:
        names = model_names_from_ollama()
        print("  ✅ Ollama API отвечает")
    except Exception as e:
        errors.append(f"Ollama не отвечает: {e}")
        print(f"  ❌ Ollama: {e}")
        return

    required = [
        config["llm"]["model"],
        config["llm"]["fast_model"],
        config["llm"]["embed_model"],
    ]

    for model in required:
        if model in names or model.split(":")[0] in names:
            print(f"  ✅ модель доступна: {model}")
        else:
            errors.append(f"Модель не загружена: {model}. Выполните: ollama pull {model}")
            print(f"  ❌ модель отсутствует: {model}")


def check_sources(config, warnings):
    print("\nПроверка источников:")
    headers = {"User-Agent": "Mozilla/5.0 life-news-agent/preflight"}

    for s in config.get("sources", []):
        name = s["name"]
        url = s["url"]
        typ = s["type"]

        try:
            r = requests.get(url, timeout=15, headers=headers)
            r.raise_for_status()

            if typ == "rss":
                feed = feedparser.parse(r.content)
                count = len(feed.entries)
                if count == 0:
                    warnings.append(f"{name}: RSS доступен, но записей нет")
                    print(f"  ⚠️ {name}: RSS без записей")
                else:
                    print(f"  ✅ {name}: {count} записей")
            else:
                print(f"  ✅ {name}: HTML доступен")

        except Exception as e:
            warnings.append(f"{name}: недоступен или не читается: {e}")
            print(f"  ⚠️ {name}: {e}")


def check_dirs(config, errors):
    print("\nПроверка папок и путей:")
    dirs = [
        config["output"]["digests_dir"],
        config["logging"]["dir"],
        config["storage"]["chroma_path"],
        str(Path(config["storage"]["sqlite_path"]).parent),
        "launchd",
    ]

    for d in dirs:
        try:
            Path(d).mkdir(parents=True, exist_ok=True)
            print(f"  ✅ {d}")
        except Exception as e:
            errors.append(f"Не удалось создать папку {d}: {e}")
            print(f"  ❌ {d}: {e}")


def report(errors, warnings):
    print("\n" + "=" * 60)
    print("ИТОГ PRE-FLIGHT")
    print("=" * 60)

    if errors:
        print(f"\n❌ КРИТИЧЕСКИЕ ОШИБКИ: {len(errors)}")
        for e in errors:
            print(f"  - {e}")

    if warnings:
        print(f"\n⚠️ ПРЕДУПРЕЖДЕНИЯ: {len(warnings)}")
        for w in warnings:
            print(f"  - {w}")

    if not errors:
        print("\n✅ КРИТИЧЕСКИХ ОШИБОК НЕТ. МОЖНО СОЗДАВАТЬ КОД АГЕНТА.")

    print("=" * 60)


def run():
    errors = []
    warnings = []

    print("=" * 60)
    print("PRE-FLIGHT: детерминированные проверки без LLM")
    print("=" * 60)

    check_packages(errors)
    config, profile = check_files_and_structure(errors, warnings)

    if config:
        check_ollama(config, errors)
        check_sources(config, warnings)
        check_dirs(config, errors)

    report(errors, warnings)
    return len(errors) == 0


if __name__ == "__main__":
    ok = run()
    sys.exit(0 if ok else 1)
