#!/usr/bin/env python3
"""Rebuild data.js for the run companion.

Reads the public data files of midwaystats.com (rolling 5 days, refreshed
daily) for the heroes in HEROES, adds the hand-read numbers in analyst.json,
and writes data.js beside this script. Run it, then republish the page.

    python3 build_data.py
"""
import json
import os
import statistics
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://midwaystats.com/data/"
HEROES = ["Windranger", "Legion Commander", "Snapfire", "Marci", "Kunkka"]
HIGH = [4, 5, 6]  # Harlequin, Puppet King, Insanity


def get(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "run-companion-build"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


CACHE = os.path.join(HERE, ".cache")
MAX_RUNS = 80  # winning runs read per hero for the build order


def purchases_of(hid):
    """Purchase timelines of this hero's latest winning runs: [[name, item_id, cost, time], ...] per run.

    Read from the site's per-run files and kept in .cache so a rebuild only fetches new runs."""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"purchases_{hid}.json")
    cache = json.load(open(path)) if os.path.exists(path) else {}
    wins = [m for m in get(f"matches/{hid}.json")["matches"] if m.get("won")][:MAX_RUNS]
    for m in wins:
        key = str(m["match_id"])
        if key in cache:
            continue
        try:
            game = get(f"games/{key}.json")
        except Exception:
            continue
        me = [p for p in game["players"] if p.get("hero_id") == hid and p.get("player_slot") == m.get("player_slot")]
        if not me:
            continue
        cache[key] = sorted(([b["name"], b.get("item_id"), b.get("cost"), b["time"]] for b in me[0]["purchases"]), key=lambda b: b[3])
        time.sleep(0.1)
    json.dump(cache, open(path, "w"))
    return [cache[str(m["match_id"])] for m in wins if str(m["match_id"]) in cache]


def build_order(hid, recipes):
    """The items winning runs build, in the order they finish them, each with its parts."""
    runs = purchases_of(hid)
    n = len(runs)
    first = {}  # item_id -> first purchase time in each run that bought it
    for run in runs:
        seen = set()
        for name, iid, cost, t in run:
            if iid is None or iid in seen:
                continue
            seen.add(iid)
            first.setdefault(iid, []).append(t)
    share = {i: len(ts) / n for i, ts in first.items()}
    when = {i: statistics.median(ts) for i, ts in first.items()}

    def way_of(iid):
        """The recipe this hero uses: the one whose parts were bought most."""
        ways = recipes.get(str(iid), {}).get("ways") or []
        if not ways:
            return []
        return max(ways, key=lambda w: sum(share.get(c.get("item_id"), 0) for c in w))

    def is_built(iid):
        return bool(recipes.get(str(iid), {}).get("ways"))

    def stands_alone(iid):
        r = recipes.get(str(iid), {})
        return not r.get("ways") and not r.get("into") and (r.get("cost") or 0) >= 1000

    cands = [i for i in first if (is_built(i) or stands_alone(i)) and share[i] >= 0.2]
    parts_of = {i: [c.get("item_id") for c in way_of(i) if c.get("item_id")] for i in cands}

    # one pair of boots: keep the most bought, drop the others and what is built from them
    boots = [i for i in cands if any(recipes.get(str(p), {}).get("name") == "Boots of Speed" for p in parts_of[i])]
    if len(boots) > 1:
        keep = max(boots, key=lambda i: share[i])
        gone = {i for i in boots if i != keep}
        gone |= {i for i in cands if gone & set(parts_of[i])}
        cands = [i for i in cands if i not in gone]

    inside = {i: [j for j in cands if i in parts_of[j]] for i in cands}  # what each one is later built into

    def ancestors(iid, seen=None):
        """Everything this item can end up inside, at any depth."""
        seen = set() if seen is None else seen
        for j in recipes.get(str(iid), {}).get("into") or []:
            if j not in seen:
                seen.add(j)
                ancestors(j, seen)
        return seen

    def choose(nf):
        finals = sorted((i for i in cands if not inside[i]), key=lambda i: -share[i])[:nf]
        chosen = set(finals)
        # an in-between item most winners buy gets its own step when another item is finished
        # before it is upgraded, or when its upgrade is not part of this build at all
        for i in cands:
            if i in chosen or share[i] < 0.5:
                continue
            ups = [j for j in inside[i] if j in chosen]
            if ups:
                if any(when[i] < when[g] < min(when[u] for u in ups) for g in finals if g not in ups):
                    chosen.add(i)
            elif (recipes[str(i)].get("cost") or 0) >= 1400 and not (ancestors(i) & set(finals)):
                chosen.add(i)
        return chosen

    # six inventory slots: count what is still held at the end (the Shard is eaten, not held)
    for nf in range(6, 0, -1):
        chosen = choose(nf)
        held = [i for i in chosen if not any(j in chosen for j in inside[i]) and recipes[str(i)]["name"] != "Aghanim's Shard"]
        if len(held) <= 6:
            break
    order = sorted(chosen, key=lambda i: when[i])

    used = set()   # an earlier item goes into only one later item
    into = {}
    steps = []
    for i in order:
        r = recipes[str(i)]
        ps = []
        for c in way_of(i):
            iid = c.get("item_id")
            p = {"n": c["name"], "c": c.get("cost")}
            if iid in chosen and iid not in used and when[iid] <= when[i]:
                p["own"] = 1  # an earlier step of the build
                used.add(iid)
                into[iid] = r["name"]
            elif iid and is_built(iid):
                p["sub"] = [{"n": x["name"], "c": x.get("cost")} for x in way_of(iid)]
            ps.append((p, when.get(iid, 1e9)))
        ps.sort(key=lambda x: x[1])
        steps.append({"id": i, "n": r["name"], "c": r.get("cost"), "share": round(share[i] * 100), "t": round(when[i]),
                      "parts": [p for p, _ in ps]})
    for st in steps:
        st["into"] = into.get(st.pop("id"))
    later = sorted((i for i in cands if not inside[i] and i not in chosen), key=lambda i: -share[i])[:4]
    extras = [{"n": recipes[str(i)]["name"], "c": recipes[str(i)].get("cost"), "share": round(share[i] * 100)} for i in later]
    return {"runs": n, "steps": steps, "extras": extras}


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
    recipes = get("recipes.json")["items"]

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
            "build": build_order(hid, recipes),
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
