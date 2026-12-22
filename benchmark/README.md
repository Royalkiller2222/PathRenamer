# Matching benchmark

Measures how often PathRenamer names a file correctly, using real release names and saved answers from the real databases. It runs offline.

```
python benchmark/run.py              # scores for both sets
python benchmark/run.py --details    # also lists the practice set's mistakes
```

Each file ends up in one of three groups:

- **Correct**: named right, and PathRenamer was sure.
- **Wrong but confident**: named wrong without asking. The worst result.
- **Sent to review**: not sure, or an error, so nothing is renamed without a person.

Some files have no right answer (home videos, made-up shows, episodes that don't exist). There, asking is the only right result.

## The two sets

`cases/practice.jsonl` is for finding and fixing problems. `cases/heldout.jsonl` (about 30%) is only for checking that a fix works on names nobody tuned for. `run.py` shows its totals and has no option to show its mistakes. Don't look for them another way: once someone tunes to that set, its score means nothing. All files of one show are in the same set.

## Where the answers come from

- File names: real releases from the test suites of guessit, PTT, parse-torrent-name, go-ptn, scene-release-parser (MIT) and anitomy (MPL-2.0), plus hand-written ones for remakes, same-name shows, foreign titles, folders and home videos.
- Right answers: `verify.py` checks each one against TVMaze (episodes) or Cinemeta (movies): the title and year must exist, the episode must exist, and its title must match when the claim gives one. It never uses PathRenamer's own matching.
- `responses/`: the databases' real answers. Descriptions, pictures and cast lists are left out to save space. API keys are never saved. `anime-seasons.xml.gz` is the ids and season numbers from [Anime-Lists](https://github.com/Anime-Lists/anime-lists): which show and season each AniDB title is.

More practice files: write claims like the ones `verify.py` reads (`Name.S01E02.mkv => tv Name (2010) S01E02`, or `=> review` for a file with no right answer) and run `python benchmark/verify.py --add claims.txt`. Shows that belong to the held-out set are skipped, so that set never changes.

When matching asks a database something new, `run.py` says "NOT VALID". Run it once with `--record` (needs internet).
