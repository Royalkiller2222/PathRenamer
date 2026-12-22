"""Saved answers from the real databases, so the benchmark runs offline.

Recorder stands in for requests.Session. In "replay" mode it only reads the
saved answers and counts every question it has no answer for (a score with
misses is not valid). In "record" mode it asks the real site once and saves
the answer. API keys are never saved."""
import gzip, json, threading, time
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
SAVED = HERE / "responses"
SECRET_PARAMS = {"api_key", "apikey", "pin", "token"}
# Long texts and pictures that no matching uses: left out to keep the files small
BULK = {"summary", "image", "schedule", "_links", "poster", "background", "logo", "description", "overview",
        "trailers", "trailerStreams", "links", "behaviorHints", "cast", "director", "writer",
        "backdrop_path", "poster_path", "still_path", "crew", "guest_stars", "slug", "app_extras", "thumbnail",
        "rating", "dvdRelease", "firstAired"}
KEEP_LINKS = ("alternateepisodes",)      # here the links say which episode is meant
UNREACHABLE = {"api.anidb.net:9001"}      # not reachable from where the answers were recorded: tested as "down"
PAUSE = {"api.tvmaze.com": 0.52}         # TVMaze allows 20 questions per 10 seconds


def slim(data, keep_links=False):
    if isinstance(data, list):
        return [slim(x, keep_links) for x in data]
    if isinstance(data, dict):
        return {k: slim(v, keep_links) for k, v in data.items()
                if k not in BULK or (keep_links and k == "_links")}
    return data


def key_of(url, params):
    params = {k: str(v) for k, v in (params or {}).items() if k.lower() not in SECRET_PARAMS and v is not None}
    return url + ("?" + "&".join(f"{k}={params[k]}" for k in sorted(params)) if params else "")


class Miss(Exception):
    """No saved answer for this question."""


class Answer:
    def __init__(self, status, data):
        self.status_code, self._data = status, data
        self.ok = status < 400
    def json(self):
        return self._data
    @property
    def text(self):
        return self._data if isinstance(self._data, str) else json.dumps(self._data)
    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class Store:
    def __init__(self, mode="replay"):
        self.mode, self.data, self.changed, self.misses = mode, {}, set(), []
        self.last, self.lock, self.asked = {}, threading.Lock(), 0
        for f in SAVED.glob("*.json.gz"):
            self.data[f.name[:-8]] = json.loads(gzip.decompress(f.read_bytes()))

    def get(self, url, params=None, headers=None, timeout=20, real=None):
        host, key = urlsplit(url).netloc, key_of(url, params)
        if host in UNREACHABLE:
            return Answer(503, "")
        saved = self.data.setdefault(host, {}).get(key)
        if saved is None:
            if self.mode != "record":
                self.misses.append(key)
                raise Miss(key)
            saved = self._ask(host, url, params, headers, timeout)
            with self.lock:
                self.data[host][key] = saved
                self.changed.add(host)
                if self.asked % 200 == 0:             # a long recording that is stopped keeps what it has
                    self.save()
        return Answer(*saved)

    def _ask(self, host, url, params, headers, timeout):
        import requests
        for attempt in range(6):
            with self.lock:
                wait = self.last.get(host, 0) + PAUSE.get(host, 0.05) - time.time()
                self.last[host] = max(time.time(), time.time() + wait)
            if wait > 0:
                time.sleep(wait)
            try:
                r = requests.get(url, params=params, headers=headers, timeout=timeout)
            except requests.RequestException:
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(3 * (attempt + 1))
                continue
            self.asked += 1
            try:
                body = slim(r.json(), any(w in url for w in KEEP_LINKS))
            except ValueError:
                body = r.text[:2000]
            return [r.status_code, body]
        raise RuntimeError(f"{host} kept refusing: {url}")

    def save(self):
        SAVED.mkdir(exist_ok=True)
        for host in self.changed:
            raw = json.dumps(self.data[host], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            (SAVED / f"{host}.json.gz").write_bytes(gzip.compress(raw, 9, mtime=0))
        self.changed.clear()


class Recorder:
    """What a client uses in place of requests.Session()."""
    def __init__(self, store):
        self.store, self.params, self.headers = store, {}, {}
    def get(self, url, params=None, headers=None, timeout=20, **_):
        return self.store.get(url, {**self.params, **(params or {})}, {**self.headers, **(headers or {})}, timeout)
    def post(self, url, **_):
        self.store.misses.append("POST " + url)
        raise Miss(url)
