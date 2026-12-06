"""Фаза 0: разметка + экран результатов. Автономное приложение."""
import hashlib
import json
from datetime import datetime
from pathlib import Path

import streamlit as st
import yaml

from slot_catalog import CATALOG, slot_label, slot_hint
from metrics import compute, render_markdown, BLOCK_RU

ROOT = Path(__file__).resolve().parent
FX = ROOT / "fixtures" / "events_v1.json"
LB = ROOT / "fixtures" / "labels_v1.json"
REPORTS = ROOT / "reports"
REPORTS.mkdir(exist_ok=True)

st.set_page_config(page_title="Decision Radar · Разметка", layout="wide", page_icon="◈")

CSS = """
<style>
:root{
  --void:#060912; --deep:#0A1020; --surface:#111A2E; --surface2:#16223A;
  --line:#22314F; --line2:#31456B;
  --text:#E9EFFB; --muted:#8FA2C4; --dim:#5E7096;
  --cyan:#25E8D0; --amber:#FFB020; --violet:#9B7BFF; --blue:#3D8BFF;
  --green:#35D07F; --red:#FF4D5E; --magenta:#FF5FA2; --slate:#64789E;
}
.stApp{
  background:
    radial-gradient(1100px 620px at 10% -10%, rgba(37,232,208,.13), transparent 62%),
    radial-gradient(900px 520px at 90% -4%, rgba(155,123,255,.14), transparent 60%),
    radial-gradient(1000px 760px at 55% 112%, rgba(255,176,32,.08), transparent 62%),
    linear-gradient(180deg,#060912 0%,#0A1020 42%,#070C18 100%);
  background-attachment:fixed; color:var(--text);
}
.stApp:before{
  content:""; position:fixed; inset:0; pointer-events:none; z-index:0; opacity:.045;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3'/%3E%3C/filter%3E%3Crect width='160' height='160' filter='url(%23n)'/%3E%3C/svg%3E");
}
.block-container{padding-top:2.1rem; padding-bottom:5rem; max-width:1360px; position:relative; z-index:1;}
html,body,[class*="css"]{font-family:'Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;}
h1,h2,h3{color:var(--text); letter-spacing:-.02em;}
::-webkit-scrollbar{width:11px;height:11px}
::-webkit-scrollbar-track{background:#0A1020;border-left:1px solid var(--line)}
::-webkit-scrollbar-thumb{background:linear-gradient(180deg,#25E8D0,#3D8BFF);border-radius:99px;border:3px solid #0A1020}
::-webkit-scrollbar-thumb:hover{background:linear-gradient(180deg,#5FFCEA,#6FA9FF)}
*{scrollbar-color:#25E8D0 #0A1020; scrollbar-width:thin}
section[data-testid="stSidebar"]{background:linear-gradient(180deg,#0A1020,#0D1526);border-right:1px solid var(--line);}
section[data-testid="stSidebar"] *{color:var(--text);}
.stButton>button,.stDownloadButton>button{
  background:linear-gradient(180deg,#16223A,#111A2E); color:var(--text);
  border:1px solid var(--line2); border-radius:11px; font-weight:600; padding:.5rem .9rem;
  transition:transform .14s ease, box-shadow .18s ease, border-color .18s ease;
}
.stButton>button:hover,.stDownloadButton>button:hover{
  border-color:var(--cyan); box-shadow:0 0 0 1px rgba(37,232,208,.35),0 10px 26px -14px rgba(37,232,208,.7);
  transform:translateY(-1px); color:#fff;
}
.stButton>button[kind="primary"]{
  background:linear-gradient(120deg,#25E8D0,#3D8BFF); color:#04121A; border:none; font-weight:800;
}
.stButton>button[kind="primary"]:hover{box-shadow:0 14px 34px -14px rgba(37,232,208,.95); color:#04121A;}
.stTextInput input,.stTextArea textarea{background:#0C1424!important;border:1px solid var(--line)!important;color:var(--text)!important;border-radius:10px!important;}
.stTextInput input:focus{border-color:var(--cyan)!important;box-shadow:0 0 0 3px rgba(37,232,208,.16)!important;}
div[data-baseweb="select"]>div{background:#0C1424!important;border-color:var(--line)!important;border-radius:10px!important;}
.stMultiSelect [data-baseweb="tag"]{background:rgba(37,232,208,.16)!important;border:1px solid rgba(37,232,208,.4)!important;}
.stMultiSelect [data-baseweb="tag"] span{color:#BFFCF3!important;}
div[role="radiogroup"] label{background:#0F1829;border:1px solid var(--line);border-radius:99px;padding:.3rem .85rem;margin-right:.4rem;}
div[role="radiogroup"] label:hover{border-color:var(--cyan);}
.stProgress>div>div>div{background:linear-gradient(90deg,#25E8D0,#3D8BFF,#9B7BFF);}
.stCodeBlock,pre{background:#080E1B!important;border:1px solid var(--line)!important;border-radius:12px!important;}
code{color:#8FF6E8!important;}
.stAlert{background:#0E1728!important;border:1px solid var(--line2)!important;border-radius:12px!important;}
hr{border-color:var(--line)!important;}
.hero{position:relative;overflow:hidden;border:1px solid var(--line2);border-radius:20px;padding:26px 28px;
  background:linear-gradient(135deg,rgba(37,232,208,.12),rgba(61,139,255,.07) 45%,rgba(155,123,255,.12));margin-bottom:20px;}
.hero:after{content:"";position:absolute;width:520px;height:520px;right:-140px;top:-260px;border-radius:50%;
  background:conic-gradient(from 0deg,transparent 0deg,rgba(37,232,208,.22) 40deg,transparent 90deg);animation:sweep 9s linear infinite;}
@keyframes sweep{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion:reduce){.hero:after{animation:none}}
.hero-in{position:relative;z-index:2;display:flex;gap:26px;align-items:center;flex-wrap:wrap;}
.eyebrow{font-size:11px;letter-spacing:.24em;text-transform:uppercase;color:var(--cyan);font-weight:800;}
.hero h1{margin:.28rem 0 .3rem;font-size:31px;font-weight:800;}
.hero p{margin:0;color:var(--muted);font-size:14px;max-width:640px;line-height:1.55;}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(178px,1fr));gap:13px;margin:6px 0 20px;}
.card{background:linear-gradient(180deg,var(--surface2),var(--surface));border:1px solid var(--line);
  border-radius:15px;padding:15px 16px;position:relative;overflow:hidden;}
.card:before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--acc,var(--cyan));}
.card .k{font-size:10.5px;letter-spacing:.15em;text-transform:uppercase;color:var(--dim);font-weight:700;}
.card .v{font-size:29px;font-weight:800;margin-top:5px;font-variant-numeric:tabular-nums;color:var(--acc,var(--text));line-height:1.1;}
.card .s{font-size:12px;color:var(--muted);margin-top:5px;}
.panel{background:linear-gradient(180deg,var(--surface2),var(--surface));border:1px solid var(--line);border-radius:16px;padding:18px 20px;margin-bottom:16px;}
.panel h3{margin:0 0 3px;font-size:15px;font-weight:750;}
.panel .sub{color:var(--dim);font-size:12px;margin-bottom:14px;}
.legend{display:flex;flex-direction:column;gap:9px;margin-top:12px;}
.lg{display:flex;align-items:center;gap:10px;font-size:13px;}
.dot{width:11px;height:11px;border-radius:4px;flex:none;}
.lg b{margin-left:auto;font-variant-numeric:tabular-nums;}
.cm{display:grid;grid-template-columns:1fr 1fr;gap:10px;}
.tile{border-radius:13px;padding:14px;border:1px solid var(--line2);}
.tile .n{font-size:27px;font-weight:800;font-variant-numeric:tabular-nums;line-height:1;}
.tile .l{font-size:11px;letter-spacing:.1em;text-transform:uppercase;margin-top:6px;font-weight:700;}
.tile .d{font-size:11.5px;color:var(--muted);margin-top:4px;}
.bar{margin-bottom:11px;}
.bar .t{display:flex;font-size:12.5px;margin-bottom:5px;}
.bar .t b{margin-left:auto;font-variant-numeric:tabular-nums;color:var(--muted);}
.track{height:9px;background:#0B1220;border:1px solid var(--line);border-radius:99px;overflow:hidden;}
.fill{height:100%;border-radius:99px;}
.def{display:grid;grid-template-columns:repeat(auto-fit,minmax(258px,1fr));gap:13px;}
.dcard{background:#0E1728;border:1px solid var(--line);border-radius:14px;padding:15px;}
.dhead{display:flex;align-items:center;gap:9px;margin-bottom:8px;}
.did{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;font-weight:800;color:var(--cyan);}
.pill{font-size:10px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;padding:2px 8px;border-radius:99px;margin-left:auto;}
.dtitle{font-size:13.5px;font-weight:650;line-height:1.35;margin-bottom:9px;}
.dval{font-size:22px;font-weight:800;font-variant-numeric:tabular-nums;}
.dcrit{font-size:11.5px;color:var(--dim);margin-top:7px;line-height:1.45;}
.chips{display:flex;flex-wrap:wrap;gap:8px;}
.chip{border:1px solid var(--line2);background:#0E1728;border-radius:99px;padding:5px 12px;font-size:12.5px;}
.chip b{color:var(--amber);}
.item{background:#0E1728;border:1px solid var(--line);border-left:3px solid var(--acc,var(--red));
  border-radius:12px;padding:12px 14px;margin-bottom:9px;}
.item .ttl{font-size:13.5px;font-weight:650;line-height:1.4;}
.item .meta{font-size:11.5px;color:var(--muted);margin-top:5px;font-family:ui-monospace,Menlo,monospace;}
.sec{display:flex;align-items:center;gap:11px;margin:26px 0 12px;}
.sec .n{width:26px;height:26px;border-radius:8px;display:grid;place-items:center;font-size:12px;font-weight:800;
  background:linear-gradient(135deg,var(--cyan),var(--blue));color:#04121A;}
.sec h2{margin:0;font-size:19px;font-weight:750;}
.sec .r{margin-left:auto;font-size:12px;color:var(--dim);}
.next{border:1px solid rgba(37,232,208,.38);border-radius:16px;padding:20px 22px;
  background:linear-gradient(120deg,rgba(37,232,208,.10),rgba(61,139,255,.06));}
.next h3{margin:0 0 6px;font-size:16px;}
.next p{margin:0 0 12px;color:var(--muted);font-size:13px;line-height:1.55;}
.src{background:#080E1B;border:1px solid var(--line);border-radius:12px;padding:14px;
  font-size:12.5px;line-height:1.6;color:#C6D4EC;white-space:pre-wrap;max-height:340px;overflow:auto;}
.slotcard{background:#0E1728;border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin-bottom:8px;}
.slotcard .g{font-size:10.5px;letter-spacing:.14em;text-transform:uppercase;color:var(--cyan);font-weight:800;}
.slotcard .r{font-size:14px;font-weight:650;margin:3px 0;}
.slotcard .h{font-size:12px;color:var(--muted);}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

if not FX.exists():
    st.error("Нет fixtures/events_v1.json. Выполните: python export_fixtures.py")
    st.stop()

fixture = json.loads(FX.read_text(encoding="utf-8"))
events = fixture["events"]
by_id = {e["event_id"]: e for e in events}
SLOT_PATHS = [c["path"] for c in CATALOG]
fingerprint = hashlib.sha256(
    b"".join((ROOT / f).read_bytes() for f in ("pipeline.py", "prompts.py", "config.yaml"))
).hexdigest()[:16]

if "labels" not in st.session_state:
    st.session_state.labels = (
        json.loads(LB.read_text(encoding="utf-8")).get("labels", {}) if LB.exists() else {}
    )
labels = st.session_state.labels


def save_labels():
    LB.write_text(json.dumps({
        "fixture_version": fixture["version"],
        "fixture_sha256": fixture["sha256"],
        "labels": labels,
    }, ensure_ascii=False, indent=2), encoding="utf-8")


def ring(pct, size=104, stroke=9, color="#25E8D0"):
    r = (size - stroke) / 2
    c = 2 * 3.14159265 * r
    off = c * (1 - pct)
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" style="flex:none">'
        f'<circle cx="{size/2}" cy="{size/2}" r="{r}" fill="none" stroke="#1B2740" stroke-width="{stroke}"/>'
        f'<circle cx="{size/2}" cy="{size/2}" r="{r}" fill="none" stroke="{color}" stroke-width="{stroke}"'
        f' stroke-linecap="round" stroke-dasharray="{c:.2f}" stroke-dashoffset="{off:.2f}"'
        f' transform="rotate(-90 {size/2} {size/2})"/>'
        f'<text x="50%" y="47%" text-anchor="middle" fill="#E9EFFB" font-size="23" font-weight="800"'
        f' font-family="Inter,sans-serif">{int(round(pct*100))}%</text>'
        f'<text x="50%" y="65%" text-anchor="middle" fill="#5E7096" font-size="9.5"'
        f' font-family="Inter,sans-serif" letter-spacing="1.4">ГОТОВО</text></svg>'
    )


def donut(parts, size=210, stroke=26):
    total = sum(v for _, v, _ in parts) or 1
    r = (size - stroke) / 2
    c = 2 * 3.14159265 * r
    segs, acc = [], 0.0
    for name, val, col in parts:
        if val <= 0:
            continue
        frac = val / total
        segs.append(
            f'<circle cx="{size/2}" cy="{size/2}" r="{r}" fill="none" stroke="{col}"'
            f' stroke-width="{stroke}" stroke-dasharray="{c*frac:.2f} {c*(1-frac):.2f}"'
            f' transform="rotate({acc*360-90:.2f} {size/2} {size/2})"/>'
        )
        acc += frac
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" style="display:block;margin:0 auto">'
        f'<circle cx="{size/2}" cy="{size/2}" r="{r}" fill="none" stroke="#141F35" stroke-width="{stroke}"/>'
        + "".join(segs) +
        f'<text x="50%" y="47%" text-anchor="middle" fill="#E9EFFB" font-size="34" font-weight="800"'
        f' font-family="Inter,sans-serif">{total}</text>'
        f'<text x="50%" y="63%" text-anchor="middle" fill="#5E7096" font-size="10.5"'
        f' font-family="Inter,sans-serif" letter-spacing="1.6">СОБЫТИЙ</text></svg>'
    )


def card(k, v, s, acc):
    return (f'<div class="card" style="--acc:{acc}"><div class="k">{k}</div>'
            f'<div class="v">{v}</div><div class="s">{s}</div></div>')


def sec(n, title, right=""):
    st.markdown(f'<div class="sec"><div class="n">{n}</div><h2>{title}</h2>'
                f'<div class="r">{right}</div></div>', unsafe_allow_html=True)


all_done = len(labels) >= len(events)
review = st.session_state.get("review", False)
show_dashboard = all_done and not review

with st.sidebar:
    st.markdown('<div class="eyebrow">Decision Radar</div>', unsafe_allow_html=True)
    st.markdown("### Фаза 0 · Разметка")
    st.caption(f"{fixture['version']} · `{fixture['sha256'][:12]}`")
    st.progress(len(labels) / len(events))
    st.write(f"Размечено **{len(labels)}** из {len(events)}")
    st.divider()

    if show_dashboard:
        if st.button("Пересмотреть разметку", use_container_width=True):
            st.session_state.review = True
            st.rerun()
        st.caption("Экран результатов активен. Разметка сохранена и не потеряется.")
        st.divider()
        st.download_button("labels_v1.json",
                           json.dumps({"labels": labels}, ensure_ascii=False, indent=2),
                           file_name="labels_v1.json", use_container_width=True)
        pool = []
        pick = None
    else:
        if all_done:
            if st.button("← К результатам", use_container_width=True):
                st.session_state.review = False
                st.rerun()
        blind = st.toggle("Слепой режим", value=True)
        only_unlabeled = st.toggle("Только неразмеченные", value=False)
        verdict_filter = "все"
        if review:
            verdict_filter = st.selectbox("Фильтр по вердикту",
                                          ["все", "действие", "знание", "шум"])
        st.divider()

        pool = events
        if only_unlabeled:
            pool = [e for e in pool if str(e["event_id"]) not in labels]
        if review and verdict_filter != "все":
            pool = [e for e in pool if labels.get(str(e["event_id"]), {}).get("verdict") == verdict_filter]
        if not pool:
            pool = events

        ids = [e["event_id"] for e in pool]
        move = st.session_state.pop("move", 0)
        if move:
            cur = st.session_state.get("pick_id")
            if cur in ids:
                j = max(0, min(len(ids) - 1, ids.index(cur) + move))
                st.session_state.pick_id = ids[j]
            else:
                st.session_state.pick_id = ids[0]
        if st.session_state.get("pick_id") not in ids:
            st.session_state.pick_id = ids[0]

        pick = st.selectbox("Событие", ids, key="pick_id",
                            format_func=lambda i: f"[{i}] {by_id[i]['title'][:52]}")
        c1, c2 = st.columns(2)
        if c1.button("← пред.", use_container_width=True):
            st.session_state.move = -1
            st.rerun()
        if c2.button("след. →", use_container_width=True):
            st.session_state.move = 1
            st.rerun()
        st.divider()
        st.caption(f"Слотов: {len(SLOT_PATHS)} · fingerprint `{fingerprint[:8]}`")


if show_dashboard:
    try:
        m = compute(events, labels)
    except Exception as exc:
        st.error(f"Не удалось посчитать метрики: {exc}")
        st.download_button("Скачать labels_v1.json",
                           json.dumps({"labels": labels}, ensure_ascii=False, indent=2),
                           file_name="labels_v1.json")
        st.stop()

    st.markdown(
        '<div class="hero"><div class="hero-in">' + ring(1.0) +
        '<div><div class="eyebrow">Разметка завершена</div>'
        '<h1>Базовая линия зафиксирована</h1>'
        f'<p>Все {m["n_events"]} событий размечены вручную. Это точка отсчёта: '
        'любое изменение gate, промптов или профиля теперь проверяется повторным замером '
        'на этом же датасете. Ваши вердикты — истина, вердикты системы — то, что измеряем.</p>'
        '</div></div></div>', unsafe_allow_html=True)

    s = m["strict"]
    agree = (s["tp"] + s["tn"]) / len(m["scored"]) if m["scored"] else 0.0
    st.markdown('<div class="cards">' +
                card("Покрытие", f'{m["n_labeled"]}/{m["n_events"]}', "размечено вручную", "#25E8D0") +
                card("Совпадение", f"{agree*100:.0f}%", f'по {len(m["scored"])} оценённым', "#3D8BFF") +
                card("Precision", f'{s["precision"]:.2f}', "строгий: только «действие»", "#35D07F") +
                card("Recall", f'{s["recall"]:.2f}', "сколько действий нашли", "#FFB020") +
                card("F1", f'{s["f1"]:.2f}', "баланс точности и полноты", "#9B7BFF") +
                card("Слот верно", f'{m["slot_hits"]}/{m["slot_total"]}', "среди совпавших", "#FF5FA2") +
                '</div>', unsafe_allow_html=True)

    sec(1, "Как вы распределили события", "ваша разметка — ground truth")
    a, b = st.columns([1, 1.15])
    with a:
        parts = [("Шум", m["verdicts"].get("шум", 0), "#64789E"),
                 ("Знание", m["verdicts"].get("знание", 0), "#9B7BFF"),
                 ("Действие", m["verdicts"].get("действие", 0), "#FFB020")]
        legend = "".join(
            f'<div class="lg"><span class="dot" style="background:{c}"></span>{n}'
            f'<b>{v} · {v/m["n_labeled"]*100:.0f}%</b></div>' for n, v, c in parts)
        st.markdown('<div class="panel"><h3>Распределение вердиктов</h3>'
                    '<div class="sub">шум / знание / действие</div>' + donut(parts) +
                    f'<div class="legend">{legend}</div></div>', unsafe_allow_html=True)
    with b:
        mx = max(s["tp"], s["fp"], s["fn"], s["tn"], 1)

        def tile(n, lbl, desc, col):
            op = 0.10 + 0.42 * (n / mx)
            return (f'<div class="tile" style="background:{col}{int(op*255):02x};'
                    f'border-color:{col}66"><div class="n" style="color:{col}">{n}</div>'
                    f'<div class="l" style="color:{col}">{lbl}</div>'
                    f'<div class="d">{desc}</div></div>')

        st.markdown('<div class="panel"><h3>Матрица совпадений</h3>'
                    '<div class="sub">система против вашей разметки</div><div class="cm">' +
                    tile(s["tp"], "TP · совпало", "оба считают действием", "#35D07F") +
                    tile(s["fp"], "FP · ложное", "система видит действие, вы нет", "#FF4D5E") +
                    tile(s["fn"], "FN · пропуск", "вы видите действие, система нет", "#FFB020") +
                    tile(s["tn"], "TN · верно отсеяно", "оба считают не действием", "#3D8BFF") +
                    '</div></div>', unsafe_allow_html=True)

    l = m["loose"]
    loose_html = (
        '<div class="panel"><h3>Мягкий зачёт: «действие» + «знание»</h3>'
        '<div class="sub">проверяет, отличает ли система полезный контент от шума</div>'
        '<div class="cards" style="margin:0">'
        + card("Precision", f'{l["precision"]:.2f}', f'TP {l["tp"]} · FP {l["fp"]}', "#35D07F")
        + card("Recall", f'{l["recall"]:.2f}', f'FN {l["fn"]}', "#FFB020")
        + card("F1", f'{l["f1"]:.2f}', f'TN {l["tn"]}', "#9B7BFF")
        + card("PENDING", len(m["pending"]), "система ещё не оценила", "#64789E")
        + '</div></div>'
    )
    st.markdown(loose_html, unsafe_allow_html=True)

    sec(2, "Где система расходится с вами", "кликните, чтобы открыть событие")
    a, b = st.columns(2)
    with a:
        st.markdown(f'<div class="panel"><h3 style="color:#FF4D5E">Ложные срабатывания · {len(s["fp_ids"])}</h3>'
                    '<div class="sub">система пропустила то, что вы действием не считаете</div></div>',
                    unsafe_allow_html=True)
        if not s["fp_ids"]:
            st.markdown('<div class="item" style="--acc:#35D07F"><div class="ttl">'
                        'Ложных срабатываний нет</div></div>', unsafe_allow_html=True)
        for k in s["fp_ids"]:
            e = m["by_id"][k]
            st.markdown(f'<div class="item" style="--acc:#FF4D5E"><div class="ttl">{e["title"]}</div>'
                        f'<div class="meta">#{k} → {e["system"].get("exposure_ref")} · '
                        f'conf {e["system"].get("confidence")}</div></div>', unsafe_allow_html=True)
            if st.button("Открыть и пересмотреть", key=f"fp_{k}"):
                st.session_state.pick_id = int(k)
                st.session_state.review = True
                st.rerun()
    with b:
        st.markdown(f'<div class="panel"><h3 style="color:#FFB020">Пропуски · {len(s["fn_ids"])}</h3>'
                    '<div class="sub">вы видите действие, система отбросила</div></div>',
                    unsafe_allow_html=True)
        if not s["fn_ids"]:
            st.markdown('<div class="item" style="--acc:#35D07F"><div class="ttl">'
                        'Пропусков нет</div></div>', unsafe_allow_html=True)
        for k in s["fn_ids"]:
            e = m["by_id"][k]
            sl = ", ".join(slot_label(x) for x in labels[k].get("slots", [])) or "слот не указан"
            st.markdown(f'<div class="item" style="--acc:#FFB020"><div class="ttl">{e["title"]}</div>'
                        f'<div class="meta">#{k} · ваши слоты: {sl}</div>'
                        f'<div class="meta">причина: {e["system"].get("discard_reason") or "—"}</div></div>',
                        unsafe_allow_html=True)
            if st.button("Открыть и пересмотреть", key=f"fn_{k}"):
                st.session_state.pick_id = int(k)
                st.session_state.review = True
                st.rerun()

    sec(3, "Полнота по областям жизни", "сколько ваших действий система нашла")
    if m["blocks"]:
        pal = ["#25E8D0", "#FFB020", "#9B7BFF", "#3D8BFF", "#35D07F", "#FF5FA2", "#FF4D5E"]
        rows = ""
        for i, (blk, d) in enumerate(sorted(m["blocks"].items(), key=lambda x: -x[1]["total"])):
            pct = d["hit"] / d["total"] if d["total"] else 0
            col = pal[i % len(pal)]
            rows += (f'<div class="bar"><div class="t"><span>{BLOCK_RU.get(blk, blk)}</span>'
                     f'<b>{d["hit"]} / {d["total"]}</b></div>'
                     f'<div class="track"><div class="fill" style="width:{max(pct*100,2):.1f}%;'
                     f'background:linear-gradient(90deg,{col},{col}88)"></div></div></div>')
        st.markdown(f'<div class="panel">{rows}</div>', unsafe_allow_html=True)
    else:
        st.markdown('<div class="panel"><div class="sub" style="margin:0">'
                    'Вы не отметили ни одного действия — сравнивать по блокам нечего.</div></div>',
                    unsafe_allow_html=True)

    sec(4, "Замеры дефектов", "реестр defects.yaml")
    frag = {k: n for k, n in m["stories"].items() if n > 1}
    dcards = [
        ("D2", "Дублирование текста при парсинге", f'{m["dups"]}/{m["n_events"]}',
         "событий с повторами абзацев", "цель: 0", m["dups"] == 0),
        ("D5", "Сюжет разбит на несколько событий", f"{len(frag)}",
         ", ".join(f"{k}×{n}" for k, n in frag.items()) or "сюжеты не отмечены",
         "цель: 1 событие на сюжет", not frag),
        ("D6", "Причина отказа подменена заглушкой", f'{m["fallback"]}/{m["drops"]}',
         "DROP без причины от модели", "цель: 0", m["fallback"] == 0),
        ("D8", "Действие без подходящего слота", f'{m["no_slot"]}',
         "профиль не описывает экспозицию", "цель: 0", m["no_slot"] == 0),
    ]
    html = '<div class="def">'
    for did, title, val, sub, crit, ok in dcards:
        col = "#35D07F" if ok else "#FF4D5E"
        state = "чисто" if ok else "открыт"
        html += (f'<div class="dcard"><div class="dhead"><span class="did">{did}</span>'
                 f'<span class="pill" style="background:{col}22;color:{col};border:1px solid {col}55">{state}</span>'
                 f'</div><div class="dtitle">{title}</div>'
                 f'<div class="dval" style="color:{col}">{val}</div>'
                 f'<div class="dcrit">{sub}<br>{crit}</div></div>')
    html += '</div>'
    st.markdown(html, unsafe_allow_html=True)

    if m["flags"]:
        chips = "".join(f'<div class="chip">{k} <b>{v}</b></div>' for k, v in m["flags"].most_common())
        st.markdown(f'<div class="panel" style="margin-top:14px"><h3>Отметки качества</h3>'
                    f'<div class="sub">что вы заметили в текстах</div><div class="chips">{chips}</div></div>',
                    unsafe_allow_html=True)

    sec(5, "Что дальше", "экспорт и следующий шаг")
    report = render_markdown(m, fingerprint)
    (REPORTS / "baseline_v1.md").write_text(report, encoding="utf-8")

    st.markdown('<div class="next"><h3>Базовая линия сохранена в reports/baseline_v1.md</h3>'
                '<p>Отправьте отчёт — по нему видно, где gate действительно ошибается, '
                'сколько пропусков приходится на конкретные области профиля и подтверждается ли '
                'разделение «знание против действия». Дальше берёмся за D1 и D5, '
                'и каждое исправление замеряем на этом же датасете.</p></div>', unsafe_allow_html=True)

    c1, c2, c3 = st.columns(3)
    with c1:
        st.download_button("Скачать baseline_v1.md", report,
                           file_name="baseline_v1.md", use_container_width=True)
    with c2:
        st.download_button("Скачать labels_v1.json",
                           json.dumps({"labels": labels}, ensure_ascii=False, indent=2),
                           file_name="labels_v1.json", use_container_width=True)
    with c3:
        if st.button("Пересмотреть разметку", use_container_width=True):
            st.session_state.review = True
            st.rerun()

    st.markdown('<div class="panel" style="margin-top:16px"><h3>Команда для терминала</h3>'
                '<div class="sub">наведите на блок — справа появится кнопка копирования</div></div>',
                unsafe_allow_html=True)
    st.code("cd ~/life-news-agent && source venv/bin/activate && python evaluate.py", language="bash")

    with st.expander("Полный текст отчёта"):
        st.markdown(f'<div class="src">{report}</div>', unsafe_allow_html=True)

else:
    ev = by_id[pick]
    eid = str(ev["event_id"])
    prev = labels.get(eid, {})

    st.markdown(f'<div class="hero"><div class="hero-in">'
                f'{ring(len(labels)/len(events))}'
                f'<div><div class="eyebrow">Событие {ev["event_id"]} из {len(events)}</div>'
                f'<h1>{ev["title"]}</h1>'
                f'<p>Оцените, что это меняет лично у вас. Слепой режим скрывает вердикт системы, '
                f'пока вы не сохраните свой.</p></div></div></div>', unsafe_allow_html=True)

    for src in ev["sources"]:
        st.markdown(f'- [{src["name"]}]({src["url"]})')

    st.markdown('<div class="panel"><h3>Текст источника</h3>'
                '<div class="sub">то, что реально читала модель</div></div>', unsafe_allow_html=True)
    if not ev["source_texts"]:
        st.error("Исходный текст не сохранён — отметьте флаг «текст не извлечён».")
    for t in ev["source_texts"]:
        if t["dup_paragraphs_removed"]:
            st.warning(f'Удалено дублей абзацев: {t["dup_paragraphs_removed"]} — дефект D2')
        body = (t["text_clean"][:3000] or "(пусто)").replace("<", "&lt;").replace(">", "&gt;")
        st.markdown(f'<div class="src">{body}</div>', unsafe_allow_html=True)

    with st.expander("Что извлекла модель — аудит, не подсказка"):
        st.json(ev["facts_model"])
        st.caption("Пересказ быстрой модели:")
        st.write(ev["summary_model"])

    with st.expander("Как выбирать слоты"):
        st.markdown(
            "**Слот — не тема новости, а область, где у вас есть что терять, приобретать или менять.**\n\n"
            "1. **шум** — никак не влияет; **знание** — полезно изучить, но действия нет; "
            "**действие** — можно назвать конкретный шаг.\n"
            "2. Для «действие» выберите 1–2 слота, максимум 3.\n"
            "3. Если новость про отрасль, но у вас нет экспозиции — это не действие.\n"
            "4. Нет подходящего слота — отметьте флаг и напишите комментарий. Это дефект профиля.\n\n"
            "Ставка ЦБ → Вклады. Утечка данных вашего сервиса → Цифровая безопасность. "
            "Отзыв сока → Безопасность продуктов. RAG на Mac → Технологические интересы. "
            "Утечка хлора → Физическая безопасность, не цифровая."
        )

    VERDICTS = ["шум", "знание", "действие"]
    v = st.radio("Как это влияет на вас?", VERDICTS,
                 index=VERDICTS.index(prev["verdict"]) if prev.get("verdict") in VERDICTS else 0,
                 horizontal=True, key=f"v_{eid}")

    slots = []
    if v in ("действие", "знание"):
        legacy = [x for x in prev.get("slots", []) if x not in SLOT_PATHS]
        options = SLOT_PATHS + legacy
        slots = st.multiselect("Затронутые области жизни", options,
                               default=[x for x in prev.get("slots", []) if x in options],
                               format_func=slot_label, key=f"slots_{eid}")
        if slots:
            html = ""
            for x in slots:
                html += (f'<div class="slotcard"><div class="g">{slot_label(x).split(" · ")[0]}</div>'
                         f'<div class="r">{slot_label(x).split(" · ")[-1]}</div>'
                         f'<div class="h">{slot_hint(x)}</div></div>')
            st.markdown(html, unsafe_allow_html=True)

    flags = st.multiselect("Отметки о качестве",
                           ["дубль текста", "сатира/мнение", "текст не извлечён",
                            "пересказ без первоисточника", "нет подходящего слота"],
                           default=prev.get("flags", []), key=f"flags_{eid}")
    story = st.text_input("ID сюжета", value=prev.get("story_id", ""), key=f"story_{eid}")
    note = st.text_input("Комментарий", value=prev.get("note", ""), key=f"note_{eid}")

    def commit(verdict, chosen):
        labels[eid] = {"verdict": verdict, "slots": chosen, "flags": flags,
                       "story_id": story.strip(), "note": note,
                       "blind": blind,
                       "labeled_at": datetime.now().isoformat(timespec="seconds")}
        save_labels()
        st.session_state.move = 1
        st.rerun()

    b1, b2, b3 = st.columns([3, 2, 1])
    with b1:
        if st.button("Сохранить и далее →", type="primary", use_container_width=True):
            if v == "действие" and not slots and "нет подходящего слота" not in flags:
                st.error("Выберите слот или отметьте «нет подходящего слота».")
            else:
                commit(v, slots)
    with b2:
        if st.button("Шум → далее", use_container_width=True):
            commit("шум", [])
    with b3:
        if st.button("Пропустить", use_container_width=True):
            st.session_state.move = 1
            st.rerun()

    if not blind or eid in labels:
        st.divider()
        st.markdown('<div class="panel"><h3>Вердикт системы</h3>'
                    '<div class="sub">то, что измеряем</div></div>', unsafe_allow_html=True)
        st.json(ev["system"])
        if eid in labels:
            mine = labels[eid]["verdict"]
            sv = ev["system"].get("verdict")
            if sv == "PENDING":
                st.info("Система это событие ещё не оценила")
            elif (sv == "PASS") == (mine == "действие"):
                st.success("Совпало по бинарной релевантности")
            else:
                st.error(f"Расхождение: вы — {mine}, система — {sv}")
