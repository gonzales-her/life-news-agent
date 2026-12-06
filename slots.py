"""Канонический перечень слотов профиля. Только стандартная библиотека."""


def profile_slots(profile, max_depth=3, skip=("keywords",)):
    """Возвращает все валидные пути профиля: business, finance.deposits, ..."""
    out = []

    def walk(node, path, depth):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in skip:
                    continue
                np = f"{path}.{k}" if path else k
                out.append(np)
                if depth < max_depth:
                    walk(v, np, depth + 1)

    walk(profile, "", 0)
    return out


def has_slot(profile, path):
    if not path:
        return False
    cur = profile
    for part in str(path).split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False
    return True
