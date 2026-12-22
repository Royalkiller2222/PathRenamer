"""Turn claims (a file name and what I believe it is) into checked cases.

Each claim is looked up in the real databases: the show or movie must exist
under that name and year, the episode must exist, and its title must be the
one claimed. PathRenamer's own matching is not used. Claims that can't be
confirmed are listed and left out.

    python benchmark/verify.py claims.txt
    python benchmark/verify.py --add claims.txt   # more practice cases; the held-out set stays as it is"""
import hashlib, json, re, sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rapidfuzz import fuzz                    # noqa: E402
from replay import Store                      # noqa: E402

TVMAZE, CINEMETA = "https://api.tvmaze.com", "https://v3-cinemeta.strem.io"
CLAIM = re.compile(r'^(tv|movie) (.+?) \(([\d|]+)\)(?: (#\d+|\d{4}-\d\d-\d\d|S\d+E[\dSE|]+))?(?: "(.+)")?$')


def plain(text):
    import unicodedata
    text = unicodedata.normalize("NFKD", str(text or "").lower().replace("&", " and "))
    return re.sub(r"[^\w]|_", "", "".join(c for c in text if not unicodedata.combining(c)))


def tv(store, names, years, where, title):
    seen = []
    for name in names:
        for hit in store.get(f"{TVMAZE}/search/shows", {"q": name}).json() or []:
            s = hit["show"]
            seen.append(f"{s['name']} ({(s.get('premiered') or '')[:4]})")
            if plain(s["name"]) == plain(name) and (s.get("premiered") or "")[:4] in years:
                break
        else:
            continue
        break
    else:
        return None, "no such show; the database has " + ", ".join(dict.fromkeys(seen))
    eps = store.get(f"{TVMAZE}/shows/{s['id']}/episodes").json() or []
    year = s["premiered"][:4]
    out = {"kind": "tv", "titles": [s["name"]], "years": [year],
           "ids": {"tvmaze": s["id"], **{k: v for k, v in (s.get("externals") or {}).items() if v}}}
    label = f"{s['name']} ({year})"
    if re.match(r"\d{4}-", where):
        on = [e for e in eps if e.get("airdate") == where]
        return ({**out, "date": where, "says": f"{label} {where}"}, "") if on else (None, f"{label}: nothing aired {where}")
    numbers = {(e["season"], e["number"]): e for e in eps if e.get("number")}
    if where[0] == "#":
        n = int(where[1:])
        regular = sorted(numbers)
        if n > len(regular):
            return None, f"{label}: only {len(regular)} episodes"
        options = [[regular[n - 1]]]
    else:
        options = []
        for text in where.split("|"):
            m = re.match(r"S(\d+)((?:E\d+)+)$", text)
            options.append([(int(m[1]), int(x)) for x in re.findall(r"E(\d+)", m[2])])
    found = [o for o in options if all(x in numbers for x in o)]
    if not found:
        return None, f"{label}: {where} does not exist (seasons {sorted({s for s, _ in numbers})}, {len(numbers)} episodes)"
    if title or len(found) > 1:
        def score(o):
            return max(fuzz.ratio(plain(title), plain(numbers[x]["name"])) for x in o)
        if not title:
            return None, f"{label}: {where} needs a title to choose by"
        best = max(found, key=score)
        if score(best) < 80:
            close = max(numbers, key=lambda x: fuzz.ratio(plain(title), plain(numbers[x]["name"])))
            return None, (f"{label}: {best} is called {numbers[best[0]]['name']!r}, not {title!r} "
                          f"(closest: {close} {numbers[close]['name']!r})")
        found = [best]
    o = found[0]
    return {**out, "season": o[0][0], "episodes": [e for _, e in o],
            "episode_title": numbers[o[0]]["name"],
            "says": f"{label} S{o[0][0]:02d}" + "".join(f"E{e:02d}" for _, e in o)}, ""


def also_cinemeta(store, answer, eps):
    """Cinemeta's English name for the show, and its number for the same
    episode (by air date), when TVMaze numbers the seasons by year."""
    imdb = answer["ids"].get("imdb")
    meta = (store.get(f"{CINEMETA}/meta/series/{imdb}.json").json() or {}).get("meta") if imdb else None
    if not meta:
        return []
    if meta.get("name") and meta["name"] not in answer["titles"]:
        answer["titles"].append(meta["name"])
    year = str(meta.get("releaseInfo") or "")[:4]
    if year and year not in answer["years"]:
        answer["years"].append(year)
    if answer.get("season", 0) < 1900 or len(answer["episodes"]) != 1:
        return []
    aired = next(e.get("airdate") for e in eps if (e["season"], e["number"]) == (answer["season"], answer["episodes"][0]))
    same = [v for v in meta.get("videos") or [] if str(v.get("released") or "")[:10] == aired and v.get("season")]
    if len(same) != 1:
        return []
    s, e = same[0]["season"], same[0].get("episode") or same[0].get("number")
    return [{**answer, "season": s, "episodes": [e], "says": f"{answer['titles'][0]} S{s:02d}E{e:02d}"}]


def movie(store, names, years):
    seen = []
    for name in names:
        for m in (store.get(f"{CINEMETA}/catalog/movie/top/search={quote(name.replace("/", " "))}.json").json() or {}).get("metas") or []:
            year = str(m.get("releaseInfo") or "")[:4]
            seen.append(f"{m.get('name')} ({year})")
            if plain(m.get("name")) == plain(name) and year in years:
                return {"kind": "movie", "titles": [m["name"]], "years": [year], "ids": {"imdb": m["id"]},
                        "says": f"{m['name']} ({year})"}, ""
    return None, "no such movie; the database has " + ", ".join(dict.fromkeys(seen))


def split_of(group):
    """About 30% held out. Every file of one show or movie lands on the same
    side, so nothing learned on the practice set can carry over."""
    return "heldout" if int(hashlib.sha256(("pathrenamer|" + group).encode()).hexdigest(), 16) % 100 < 30 else "practice"


def main(files):
    add = "--add" in files
    files = [f for f in files if f != "--add"]
    store, cases, bad, category = Store("record"), [], [], ""
    try:
        for f in files:
            for line in Path(f).read_text("utf-8").splitlines():
                if line.startswith("# "):
                    category = line[2:].strip()
                if " => " not in line:
                    continue
                path, claim = line.rsplit(" => ", 1)
                if claim == "skip":
                    continue
                answers = []
                for one in claim.split(" || ") if claim != "review" else []:
                    m = CLAIM.match(one)
                    if not m:
                        bad.append((line, "can't read this claim")); continue
                    kind, names, years, where, title = m.groups()
                    names, years = names.split("|"), years.split("|")
                    a, why = tv(store, names, years, where or "", title) if kind == "tv" else movie(store, names, years)
                    if a:
                        answers.append(a)
                        if kind == "tv":
                            answers += also_cinemeta(store, a, store.get(
                                f"{TVMAZE}/shows/{a['ids']['tvmaze']}/episodes").json())
                    else:
                        bad.append((line, why))
                if not answers and claim != "review":
                    continue
                parts = Path(path).parts
                group = plain(answers[0]["titles"][0]) if answers else plain(path if len(parts) == 1 else parts[0])
                cases.append({"path": path, "category": category, "answers": answers, "group": group,
                              "pack": f"{category}/{parts[0]}" if len(parts) > 1 else path})
    finally:
        store.save()
    # One pack is matched together, so it can't be on both sides
    side = {}
    for c in cases:
        c["split"] = side.setdefault(c["pack"], split_of(c["group"]))
    (HERE / "cases").mkdir(exist_ok=True)
    counts = defaultdict(int)
    known = {json.loads(x)["path"] for x in (HERE / "cases" / "practice.jsonl").read_text("utf-8").splitlines()} if add else set()
    for name in ("practice",) if add else ("practice", "heldout"):
        rows = [{k: v for k, v in c.items() if k not in ("split", "group")} for c in cases if c["split"] == name
                and c["path"] not in known]
        counts[name] = len(rows)
        with open(HERE / "cases" / f"{name}.jsonl", "a" if add else "w", encoding="utf-8") as out:
            out.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    for line, why in bad:
        print(f"NOT CONFIRMED {line}\n    {why[:420]}")
    print(f"\n{len(cases)} checked cases ({counts['practice']} practice, {counts['heldout']} held out), "
          f"{len(bad)} claims not confirmed. {store.asked} questions asked.")


if __name__ == "__main__":
    main(sys.argv[1:])
