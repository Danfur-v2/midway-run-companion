#!/usr/bin/env python3
"""Rebuild data.js for the run companion.

Reads the public data files of midwaystats.com (rolling 5 days, refreshed
daily) for the heroes in HEROES, adds the hand-read numbers in analyst.json,
and writes data.js beside this script. Run it, then republish the page.

    python3 build_data.py
"""
import json
import os
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://midwaystats.com/data/"
HEROES = ["Windranger", "Legion Commander", "Snapfire", "Marci", "Kunkka"]
HIGH = [4, 5, 6]  # Harlequin, Puppet King, Insanity


def get(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "run-companion-build"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def pct(x):
    return round(x * 100, 1)


def merge_rows(lists, key):
    """Sum runs and wins of rows that share a key across several files."""
    out = {}
    for rows in lists:
        for r in rows:
            k = r[key]
            o = out.setdefault(k, {"name": r["name"], "cost": r.get("cost"), "runs": 0, "wins": 0.0})
            o["runs"] += r["runs"]
            o["wins"] += r["runs"] * r["win_rate"]
    return out


def table(merged, base_runs, base_win, min_runs, limit, sort="r"):
    rows = []
    for o in merged.values():
        if o["runs"] < min_runs or not base_runs:
            continue
        win = o["wins"] / o["runs"]
        rows.append({
            "n": o["name"], "c": o["cost"], "r": o["runs"],
            "p": pct(o["runs"] / base_runs), "d": round((win - base_win) * 100, 1),
        })
    rows.sort(key=lambda x: -x[sort])
    return rows[:limit]


def section(files):
    """files: one hero file per difficulty level to merge (or just the all-levels one)."""
    it_runs = sum(f["items"]["runs"] for f in files)
    it_win = sum(f["items"]["runs"] * f["items"]["win_rate"] for f in files) / it_runs if it_runs else 0
    sv_runs = sum(f["souvenirs"]["runs"] for f in files)
    sv_win = sum(f["souvenirs"]["runs"] * f["souvenirs"]["win_rate"] for f in files) / sv_runs if sv_runs else 0
    lt_runs = sum(f["souvenirs"].get("later_runs") or 0 for f in files)
    lt_win = (sum((f["souvenirs"].get("later_runs") or 0) * (f["souvenirs"].get("later_win_rate") or 0) for f in files) / lt_runs) if lt_runs else 0
    au_runs = sum(f["augments"]["runs"] for f in files)
    au_win = sum(f["augments"]["runs"] * f["augments"]["win_rate"] for f in files) / au_runs if au_runs else 0
    runs = sum(f["runs"] for f in files)
    wins = sum(f["runs"] * f["win_rate"] for f in files)
    return {
        "runs": runs, "win": pct(wins / runs) if runs else None,
        "sample": it_runs, "sampleWin": pct(it_win),
        "items": table(merge_rows([f["items"]["final"] for f in files], "item_id"), it_runs, it_win, 40, 18),
        "antiques": table(merge_rows([f["items"]["artifacts"] for f in files], "item_id"), it_runs, it_win, 40, 10),
        "start": table(merge_rows([f["souvenirs"]["starting"] for f in files], "key"), sv_runs, sv_win, 40, 14),
        "later": table(merge_rows([f["souvenirs"]["later"] for f in files], "key"), lt_runs, lt_win, 60, 12),
        "augs": table(merge_rows([f["augments"]["rows"] for f in files], "key"), au_runs, au_win, 120, 16),
    }


def skill_order(f):
    names = {str(a["ability_id"]): a["name"] for a in f["skills"]["abilities"]}
    order = []
    for point in f["skills"]["points"]:
        best = max(point.items(), key=lambda kv: kv[1])
        order.append(names.get(best[0], best[0]))
    return order


def main():
    index = get("heroes.json")
    ids = {h["name"]: h["hero_id"] for h in index["heroes"]}
    names = {h["hero_id"]: h["name"] for h in index["heroes"]}
    overall = {h["name"]: h for h in index["heroes"]}
    analyst = json.load(open(os.path.join(HERE, "analyst.json")))
    teams = get("teams.json")["teams"]

    heroes = {}
    for name in HEROES:
        hid = ids[name]
        allf = get(f"heroes/{hid}.json")
        high = []
        for lvl in HIGH:
            try:
                high.append(get(f"levels/{lvl}/heroes/{hid}.json"))
            except Exception:
                pass
        # allies: win rate of this hero's teams with and without each other hero
        with_ally = {}
        tot_r = tot_w = 0
        for t, r, w in teams:
            if hid not in t:
                continue
            tot_r += r
            tot_w += w
            for other in t:
                if other != hid:
                    a = with_ally.setdefault(other, [0, 0])
                    a[0] += r
                    a[1] += w
        base = tot_w / tot_r
        allies = [
            {"n": names.get(o, str(o)), "r": v[0], "d": round((v[1] / v[0] - base) * 100, 1)}
            for o, v in with_ally.items() if v[0] >= 5000 and o in names
        ]
        allies.sort(key=lambda x: -x["d"])
        heroes[name] = {
            "id": hid,
            "win": pct(overall[name]["win_rate"]), "pick": pct(overall[name]["pick_rate"]),
            "runs": overall[name]["runs"],
            "skills": skill_order(allf),
            "shard": allf.get("shard") or [], "scepter": allf.get("scepter") or [],
            "all": section([allf]),
            "high": section(high) if high else None,
            "allies": allies,
            "analyst": analyst.get(name),
        }

    mine = {ids[n] for n in HEROES}
    squads = []
    for t, r, w in teams:
        if set(t) <= mine and r >= 200:
            squads.append({"t": [names[i] for i in t], "r": r, "w": pct(w / r)})
    squads.sort(key=lambda x: -x["w"])

    data = {
        "updated": index["updated"][:10], "since": index["since"][:10],
        "totalRuns": index["runs"], "heroes": heroes, "squads": squads,
    }
    out = os.path.join(HERE, "data.js")
    with open(out, "w") as f:
        f.write("// Built by build_data.py. Do not edit by hand.\n")
        f.write("window.MOM_DATA = ")
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    print("wrote", out, os.path.getsize(out), "bytes")


if __name__ == "__main__":
    main()
