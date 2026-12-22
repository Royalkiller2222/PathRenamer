"""Score PathRenamer's matching on real release names, offline.

    python benchmark/run.py             both sets
    python benchmark/run.py --details   also list what went wrong (practice set only)
    python benchmark/run.py --save X    keep the scores in results/X.json

The held-out set is for checking only: its scores are shown as totals and
this program has no option to show which of its files went wrong."""
import argparse, json, logging, os, sys, tempfile, unicodedata, re
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ["APPDATA"] = os.environ["PATHRENAMER_CONFIG_DIR"] = tempfile.mkdtemp(prefix="pathrenamer-benchmark-")
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]
import core                                              # noqa: E402
from replay import Recorder, Store                       # noqa: E402

logging.disable(logging.CRITICAL)
SURE = 0.85                    # the app shows "Ready" from here, and the command line renames without asking


def plain(text):
    text = unicodedata.normalize("NFKD", str(text or "").lower().replace("&", " and "))
    return re.sub(r"[^\w]|_", "", "".join(c for c in text if not unicodedata.combining(c)))


def load(name):
    return [json.loads(line) for line in (HERE / "cases" / f"{name}.jsonl").read_text("utf-8").splitlines() if line]


def engine(store, cfg=None):
    """The engine as a new user has it: default settings, no keys of their own."""
    e = core.make_engine({**core.DEFAULTS, **(cfg or {})})
    for client in (e.tvmaze, e.cinemeta, e.tmdb, e.tvdb, *getattr(e, "sources", [])):
        if client is not None and hasattr(client, "s"):
            params = getattr(client.s, "params", {})
            client.s = Recorder(store)
            client.s.params = dict(params or {})
    titles = HERE / "responses" / "anidb-titles.xml.gz"
    if titles.exists():                                  # AniDB's list of titles is one file
        core.TITLES_CACHE.parent.mkdir(parents=True, exist_ok=True)
        core.TITLES_CACHE.write_bytes(titles.read_bytes())
    core.requests = _Requests(store)                     # AniDB's client asks without a session
    return e


class _Requests:
    def __init__(self, store): self._r = Recorder(store)
    def get(self, url, **k): return self._r.get(url, **k)
    def Session(self): return self._r


def is_right(c, answers):
    for a in answers:
        if (c.media_type == "movie") != (a["kind"] == "movie") or plain(c.title) not in map(plain, a["titles"]):
            continue
        if str(c.year or "") not in [str(y) for y in a["years"]]:
            continue
        if a["kind"] == "movie":
            return True
        if a.get("date"):
            if a["date"] in c.dest_rel:
                return True
        elif c.season == a["season"] and list(c.episodes) == a["episodes"]:
            return True
    return False


def run(cases, store, chosen="auto", cfg=None):
    """[(case, 'right' | 'wrong' | 'asked', candidate)]"""
    e, packs, out = engine(store, cfg), defaultdict(list), []
    for c in cases:
        packs[c["pack"]].append(c)
    with tempfile.TemporaryDirectory(prefix="pathrenamer-files-") as tmp:
        for i, group in enumerate(packs.values()):
            # (the number is kept three folders up, where the app doesn't look for clues)
            root, paths = Path(tmp) / str(i) / "Downloads" / "Incoming", {}
            for c in group:
                p = root / c["path"]
                p.parent.mkdir(parents=True, exist_ok=True)
                p.touch()
                paths[p] = c
            kinds = defaultdict(list)
            for p in paths:
                kinds[core.detect_media_type(p, chosen)].append(p)
            for kind, files in kinds.items():
                for cand in core.match_files(files, e, kind, str(Path(tmp) / "library")):
                    case = paths[cand.source]
                    if cand.error or cand.confidence < SURE:
                        verdict = "asked"
                    else:
                        verdict = "right" if is_right(cand, case["answers"]) else "wrong"
                    out.append((case, verdict, cand))
    assert len(out) == len(cases), (len(out), len(cases))
    return out


def totals(results):
    known = [v for c, v, _ in results if c["answers"]]
    trap = [v for c, v, _ in results if not c["answers"]]
    n = Counter(known)
    wrong = n["wrong"] + Counter(trap)["wrong"]
    return {"files": len(results), "matchable": len(known), "correct": n["right"], "wrong": n["wrong"],
            "review": n["asked"], "traps": len(trap), "traps_asked": trap.count("asked"),
            "traps_wrong": trap.count("wrong"), "wrong_confident": wrong,
            "wrong_pct": round(100 * wrong / max(1, len(results)), 1),
            "correct_pct": round(100 * n["right"] / max(1, len(known)), 1)}


def show(name, t):
    print(f"\n{name}: {t['files']} files")
    print(f"  Files with a right answer ({t['matchable']}): {t['correct']} correct ({t['correct_pct']}%), "
          f"{t['wrong']} wrong but confident, {t['review']} sent to review")
    print(f"  Files it should ask about ({t['traps']}): {t['traps_asked']} asked, {t['traps_wrong']} wrong but confident")
    print(f"  Wrong but confident overall: {t['wrong_confident']} of {t['files']} ({t['wrong_pct']}%)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--details", action="store_true", help="list the practice set's problems")
    ap.add_argument("--type", action="store_true", help="tell it the right type instead of Auto")
    ap.add_argument("--save", metavar="NAME")
    ap.add_argument("--record", action="store_true", help="ask the real sites for answers that aren't saved yet")
    a = ap.parse_args()
    store = Store("record" if a.record else "replay")
    scores = {}
    for name, label in (("practice", "Practice set"), ("heldout", "Held-out set (totals only)")):
        store.misses.clear()
        results = run(load(name), store)
        scores[name] = t = totals(results)
        show(label, t)
        if store.misses:
            print(f"  NOT VALID: {len(store.misses)} question(s) have no saved answer; run with --record")
            if name == "practice":
                print("   ", *sorted(set(store.misses))[:10], sep="\n    ")
        if name != "practice":
            continue
        by = defaultdict(Counter)
        for c, v, _ in results:
            by[c["category"]][v if c["answers"] or v != "asked" else "right"] += 1
        t["categories"] = {k: dict(v) for k, v in by.items()}
        print(f"\n  {'Practice set by kind':<22}{'good':>6}{'wrong':>7}{'review':>8}")
        for k, v in by.items():
            print(f"  {k:<22}{v['right']:>6}{v['wrong']:>7}{v['asked']:>8}")
        if a.details:
            for want in ("wrong", "asked"):
                print(f"\n  -- {want} --")
                for c, v, cand in results:
                    if v == want and (c["answers"] or v == "wrong"):
                        good = " / ".join(x["says"] for x in c["answers"]) or "ask"
                        print(f"  [{c['category']}] {c['path']}\n      got  {cand.error or cand.dest_rel} "
                              f"({cand.confidence:.0%})\n      want {good}")
    if a.record:
        store.save()
        print(f"\nSaved {store.asked} new answer(s).")
    if a.save:
        (HERE / "results").mkdir(exist_ok=True)
        (HERE / "results" / f"{a.save}.json").write_text(json.dumps(scores, indent=1) + "\n")


if __name__ == "__main__":
    main()
