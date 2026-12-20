"""Picture report in Tan's chosen style (9:16 heatmap set, first made 25 Nov 2026).

Builds three 1080x1920 PNGs from data/prices.csv using the HTML templates in
reports/kit/ and renders them with Playwright:
  1_jeju_fare_heatmap.png  departure date x check day heatmap + best-time-to-buy heatmap + 3 cards
  2_cheapest_dates.png     departures ranked by latest fare, change since first check, week range
  3_key_takeaways.png      6 cards + bottom line

Tan prefers heatmaps for price data (cleaner, easier to read).
Usage: python bot/picture_report.py [--out reports/YYYY-MM-DD]
"""
import argparse
import asyncio
import datetime as dt
import html
import json
import os
import re

import pandas as pd

from common import PRICES_CSV, ROOT, SGT, load_config

KIT = os.path.join(ROOT, "reports", "kit")
DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
fd = dt.date.fromisoformat


def money(v):
    return f"S${v:,.0f}"


def short(dep):
    return fd(dep).strftime("%-d %b")


def long(dep):
    return fd(dep).strftime("%a %-d %b")


def fh(h):
    return "12am" if h == 0 else f"{h}am" if h < 12 else "12pm" if h == 12 else f"{h - 12}pm"


def load():
    d = pd.read_csv(PRICES_CSV)
    d = d[(d["rank"] == 1) & (d["price_per_person_sgd"] > 0)].copy()
    d["ts"] = pd.to_datetime(d["checked_at_utc"])
    d = d.sort_values("ts")
    d["cd"] = d["checked_at_sgt"].str[:10]
    return d


def stats(d, cfg):
    g = d.groupby("depart")["price_per_person_sgd"]
    last = d.groupby("depart").tail(1).set_index("depart")["price_per_person_sgd"]
    first = d.groupby("depart").head(1).set_index("depart")["price_per_person_sgd"]
    recent = d[d["ts"] >= d["ts"].max() - pd.Timedelta(days=7)].groupby("depart")["price_per_person_sgd"]
    week_ago = d[d["ts"] <= d["ts"].max() - pd.Timedelta(days=7)].groupby("depart")["price_per_person_sgd"].last()
    t = pd.DataFrame({"now": last, "first": first, "wlo": recent.min(), "whi": recent.max(),
                      "lo": g.min(), "hi": g.max(), "week_ago": week_ago}).round(0)
    t["wlo"] = t["wlo"].fillna(t["now"])
    t["whi"] = t["whi"].fillna(t["now"])
    t["chg"] = t["now"] - t["first"]
    t = t.sort_values(["now", "chg"])
    return t


def best_time(d):
    """Average gap (S$) vs each flight's 7-day rolling median, by check day x hour (SGT)."""
    x = d.set_index("ts")
    base = x.groupby("depart")["price_per_person_sgd"].transform(
        lambda s: s.rolling("7D", center=True, min_periods=1).median())
    d = d.copy()
    d["diff"] = (x["price_per_person_sgd"] - base).values
    m = d.pivot_table(index="check_dow", columns="check_hour_sgt", values="diff", aggfunc="mean")
    m = m.reindex(DOW).reindex(columns=range(24))
    M = {k: [None if pd.isna(v) else round(float(v), 1) for v in r] for k, r in m.iterrows()}
    cells = sorted((v, k, h) for k, r in M.items() for h, v in enumerate(r) if v is not None)
    return M, cells


def heatmap_cols(d):
    """Up to 8 check days, evenly spread from the first to the latest check."""
    c0, c1 = fd(d["cd"].min()), fd(d["cd"].max())
    span = (c1 - c0).days
    n = min(8, span + 1)
    return sorted({c0 + dt.timedelta(days=round(i * span / max(1, n - 1))) for i in range(n)})


def build(out_dir):
    cfg = load_config()
    plan_dep = (cfg.get("focus_departures") or ["2027-06-01"])[0]
    pax = cfg["adults"] + cfg["children"]
    d = load()
    t = stats(d, cfg)
    M, cells = best_time(d)
    c0, c1 = fd(d["cd"].min()), fd(d["cd"].max())
    rng = (f"{c0.day}–{c1.day} {c1.strftime('%b %Y')}" if (c0.year, c0.month) == (c1.year, c1.month)
           else f"{c0.strftime('%-d %b')}–{c1.strftime('%-d %b %Y')}")
    note = f"Data: Google Flights · Flight Scout bot<br>Hourly checks · {rng}<br>Not financial advice"
    mn = t["now"].min()
    best = t[t["now"] <= mn + 0.5].index.tolist()
    plan = t.loc[plan_dep, "now"] if plan_dep in t.index else None
    save = round((plan - mn) * pax / 10) * 10 if plan is not None else 0
    gap = int(max(abs(c[0]) for c in cells) + 0.999) if cells else 0
    cheap_slots = " · ".join(f"{k} {fh(h)}" for v, k, h in cells[:3]) if cells else "not enough data"
    dear_slot = f"{cells[-1][1]} {fh(cells[-1][2])}" if cells else "—"
    os.makedirs(out_dir, exist_ok=True)

    # ---------- 1: fare heatmap ----------
    cols = heatmap_cols(d)
    rows = []
    for dep in sorted(d["depart"].unique()):
        s = d[d["depart"] == dep]
        r = []
        for cday in cols:
            w = s[(s["cd"] <= cday.isoformat()) & (s["cd"] >= (cday - dt.timedelta(days=2)).isoformat())]
            r.append(None if w.empty else int(round(w["price_per_person_sgd"].iloc[-1])))
        rows.append([dep, r])
    vals = [v for _, r in rows for v in r if v]
    lo, hi = min(vals), max(vals)
    D = {"cols": [c.strftime("%-d") for c in cols], "mons": [c.strftime("%b").upper() for c in cols], "rows": rows}
    h = open(os.path.join(KIT, "heatmap_template.html")).read()
    h = h.replace("grid-template-columns:178px repeat(8,1fr)", f"grid-template-columns:178px repeat({len(cols)},1fr)")
    h = re.sub(r"const D=\{.*?\};", lambda _: "const D=" + json.dumps(D) + ";", h, flags=re.S)
    h = re.sub(r"const M=\{.*?\};", lambda _: "const M=" + json.dumps(M) + ";", h, flags=re.S)
    h = h.replace("(v-781)/(1120-781)", f"(v-{lo - 1})/({hi + 1}-{lo - 1})")
    h = h.replace("dep==='2027-06-01'", f"dep==='{plan_dep}'")
    h = h.replace('D.cols.map(c=>`<div class="h">${c}<br>NOV</div>`)',
                  'D.cols.map((c,i)=>`<div class="h">${c}<br>${D.mons[i]}</div>`)')
    h = re.sub(r"Cheapest: <b>.*?</b>", f"Cheapest: <b>{cheap_slots}</b>", h)
    h = re.sub(r"Priciest: <b>.*?</b>", f"Priciest: <b>{dear_slot}</b>", h)
    h = re.sub(r"Early signal:.*?</div>",
               f"{(c1 - c0).days + 1} days of data; gaps under S${gap} per person.</div>", h)
    h = h.replace("so far · vs each flight's usual price", "so far · vs each flight's price that week")
    plan_txt = f"Planned {long(plan_dep)} departure"
    cards = [(money(mn), "Cheapest: " + " & ".join(long(x) for x in best[:2])),
             (money(plan) if plan is not None else "—", plan_txt),
             (money(save), f"Saved for {pax} by flying {short(best[0])}")]
    h = re.sub(r'<div class="cards">.*?</div>\n<div class="foot">',
               '<div class="cards">\n' + "".join(f' <div class="card"><b>{a}</b><span>{b}</span></div>\n'
                                                 for a, b in cards) + '</div>\n<div class="foot">', h, flags=re.S)
    h = re.sub(r"Data: Google Flights.*?Not financial advice", note, h, flags=re.S)
    pages = {"1_jeju_fare_heatmap": h}

    # ---------- 2: cheapest dates ----------
    c = open(os.path.join(KIT, "cheapest_dates_template.html")).read()
    lo2, hi2 = t["wlo"].min(), t["whi"].max()
    pos = lambda v: 0 if hi2 == lo2 else (v - lo2) / (hi2 - lo2) * 100
    R = ""
    for i, (dep, r) in enumerate(t.iterrows(), 1):
        cls = "r" + (" top" if i <= 2 else "") + (" plan" if dep == plan_dep else "")
        if abs(r["chg"]) < 10:
            ch = '<span class="flat">● flat</span>'
        elif r["chg"] < 0:
            ch = f'<span class="dn">▼ S${-r["chg"]:.0f}</span>'
        else:
            ch = f'<span class="up">▲ S${r["chg"]:.0f}</span>'
        R += (f'<div class="{cls}"><div class="k">{i}</div><div class="dd">{short(dep)}'
              f'<small>{fd(dep).strftime("%a")}</small></div>\n'
              f'<div class="p">{money(r["now"])}<small>{money(r["now"] * pax)} for {pax}</small></div>'
              f'<div class="ch">{ch}</div><div class="rb"><i style="left:{pos(r["wlo"]):.1f}%;'
              f'width:{max(1.5, pos(r["whi"]) - pos(r["wlo"])):.1f}%"></i><b style="left:{pos(r["now"]):.1f}%"></b></div></div>')
    c = re.sub(r'(<div class="hd">.*?</div></div>\n).*?(\n<div class="leg">)',
               lambda m_: m_.group(1) + R + m_.group(2), c, flags=re.S)
    c = c.replace("<div>SINCE 18 NOV</div>", f"<div>SINCE {c0.strftime('%-d %b').upper()}</div>")
    c = c.replace("ranked by today's fare", f"ranked by latest fare ({c1.strftime('%-d %b')})")
    c = c.replace("planned 1 Jun", f"planned {short(plan_dep)}")
    c = re.sub(r"Data: Google Flights.*?Not financial advice", note, c, flags=re.S)
    pages["2_cheapest_dates"] = c

    # ---------- 3: key takeaways ----------
    drops = t[t["chg"] <= -10].sort_values("chg")
    rises = t[t["chg"] >= 10].sort_values("chg", ascending=False)
    dear = t.sort_values("now", ascending=False).head(2)
    wk = t.loc[best[0], "week_ago"]
    new_low = t.loc[best[0], "now"] <= t.loc[best[0], "lo"] + 0.5 and (pd.isna(wk) or mn < wk - 5)
    cards = [
        (money(mn), "New cheapest" if new_low else "Still cheapest",
         f"{' & '.join(long(x) for x in best[:2])}, about {money(mn * pax)} for {pax}"),
    ]
    if plan is not None:
        pw = t.loc[plan_dep, "week_ago"]
        move = ("" if pd.isna(pw) or abs(plan - pw) < 5 else
                f"{'Down' if plan < pw else 'Up'} {money(abs(plan - pw))} this week. ")
        cards.append((money(plan), f"Your plan: {long(plan_dep)}",
                      f"{move}Flying {short(best[0])} instead saves ~{money(save)} for {pax}"))
    if len(drops):
        cards.append((f"▼ {money(-drops['chg'].iloc[0])}", "Got cheaper",
                      " · ".join(f"{short(i)} −{money(-r['chg'])}" for i, r in drops.head(4).iterrows())))
    else:
        cards.append(("—", "Got cheaper", "No departure dropped S$10 or more yet"))
    if len(rises):
        cards.append((f"▲ {money(rises['chg'].iloc[0])}", "Got pricier",
                      " · ".join(f"{short(i)} +{money(r['chg'])}" for i, r in rises.head(4).iterrows()), "warn"))
    else:
        cards.append(("—", "Got pricier", "No departure rose S$10 or more"))
    cards.append((money(dear["now"].iloc[0]), "Priciest departures",
                  " and ".join(long(i) for i in dear.index) + " cost the most"))
    cards.append((cells[0][1] + " " + fh(cells[0][2]) if cells else "—", "Best time to buy (so far)",
                  f"Cheapest slots {cheap_slots} · priciest {dear_slot}. Gaps under S${gap}, so timing matters little"))
    grid = '<div class="grid">' + "".join(
        f'<div class="cd{" warn" if len(x) > 3 else ""}"><b>{html.escape(x[0])}</b><h3>{html.escape(x[1])}</h3>'
        f'<p>{html.escape(x[2])}</p></div>' for x in cards) + "</div>"
    extra = (f" Your {short(plan_dep)} is {money(plan - mn)} more per person ({money(save)} for {pax})."
             if plan is not None and plan - mn >= 5 else "")
    bottom = (f'Bottom line: <em>{" & ".join(short(x) for x in best[:2])} is the cheapest week</em> '
              f"at {money(mn)} per person.{html.escape(extra)}")
    k = open(os.path.join(KIT, "key_takeaways_template.html")).read()
    k = re.sub(r'<div class="grid">.*?</div></div>(?=\n<div class="big">)', grid, k, flags=re.S)
    k = re.sub(r'<div class="big">.*?</div>', f'<div class="big">{bottom}</div>', k, flags=re.S)
    k = re.sub(r"Data: Google Flights.*?Not financial advice", note, k, flags=re.S)
    k = k.replace("4 adults + 3 kids", f"{cfg['adults']} adults + {cfg['children']} kids")
    pages["3_key_takeaways"] = k

    asyncio.run(render(pages, out_dir))
    return [os.path.join(out_dir, n + ".png") for n in pages], dict(mn=mn, best=best, plan=plan, save=save, rng=rng)


async def render(pages, out_dir):
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={"width": 1080, "height": 1920})
        for name, page in pages.items():
            tmp = os.path.join(out_dir, name + ".html")
            open(tmp, "w").write(page)
            await pg.goto("file://" + os.path.abspath(tmp))
            await pg.wait_for_timeout(400)
            await pg.screenshot(path=os.path.join(out_dir, name + ".png"))
            os.remove(tmp)
        await b.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "reports",
                                                 dt.datetime.now(SGT).date().isoformat()))
    a = ap.parse_args()
    paths, info = build(a.out)
    print("\n".join(paths))
    print(info)
