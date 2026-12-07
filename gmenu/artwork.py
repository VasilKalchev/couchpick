"""Cover art from the internet, no API keys: Steam's store first, then Wikipedia.

Lookups run in a worker thread of the menu and only for games that lack a
cover of the shape the view needs. Results (hits and misses) are cached in
online.json; images are cached by URL hash next to it.
"""

import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from .config import ART_CACHE, read_json, write_json

INDEX_FILE = ART_CACHE / "online.json"
STEAM_ASSETS = "https://shared.akamai.steamstatic.com/store_item_assets/"
USER_AGENT = "gamepad-menu/1.0 (local game launcher)"
RETRY_MISSES_AFTER = 7 * 86400
# store entries that are not the game itself
NOISE = {"soundtrack", "ost", "dlc", "artbook", "demo", "upgrade", "pack", "bundle",
         "playtest", "server", "season", "pass", "expansion", "costume", "skin"}
STOPWORDS = {"the", "of", "a", "an", "and", "in", "on", "to", "for", "edition", "definitive"}


def is_url(text):
    return text.startswith(("http://", "https://"))


def _open(url, timeout):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout)


def _get_json(url):
    with _open(url, 15) as r:
        return json.load(r)


def cached_path(url):
    return ART_CACHE / hashlib.sha256(url.encode()).hexdigest()


def download(url):
    dest = cached_path(url)
    if dest.is_file():
        return str(dest)
    ART_CACHE.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    with _open(url, 20) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    tmp.rename(dest)
    return str(dest)


# ---- title matching ----

def _words(text):
    text = text.lower()
    text = re.sub(r"[™®©]", "", text)
    text = re.sub(r"\bgta\b", "grand theft auto", text)
    return re.sub(r"[^a-z0-9]+", " ", text).split()


def _strip_parens(title):
    return re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", title).strip()


def _variants(title):
    """Search strings from most to least specific."""
    base = _strip_parens(title)
    words = _words(base)
    out = [title, base, " ".join(words)]
    out += [" ".join(words[:n]) for n in range(len(words) - 1, 1, -1)]
    unique = {}  # lower case -> first spelling
    for v in out:
        if v:
            unique.setdefault(v.lower(), v)
    return list(unique.values())


def _best_match(query_words, variant, names):
    """Index of the name that contains every word of the variant and shares most with the query."""
    vw = set(_words(variant))
    q = set(query_words) - STOPWORDS
    if len(vw - STOPWORDS) < min(2, len(q)):
        return None  # "the legend of" matches far too much
    best, best_score = None, 0.45
    for i, name in enumerate(names):
        nw = set(_words(name))
        if not vw <= nw:
            continue
        if (nw & NOISE) - q:
            continue
        score = len(q & nw) / len(q) - 0.01 * len(nw - q - STOPWORDS)
        if score > best_score:
            best, best_score = i, score
    return best


# ---- Steam ----

def steam_appid(title):
    """App id of the store entry that matches the title best, or None."""
    if title.startswith(("wikipedia:", "http://", "https://", "{")):
        return None
    query = _words(_strip_parens(title))
    if not query:
        return None
    for variant in _variants(title):
        q = urllib.parse.urlencode({"term": variant, "cc": "us", "l": "en"})
        items = _get_json(f"https://store.steampowered.com/api/storesearch/?{q}").get("items") or []
        i = _best_match(query, variant, [it.get("name", "") for it in items])
        if i is not None:
            return items[i]["id"]
    return None


def steam_item(appid, screenshots=False):
    """The store's asset table (and screenshots) for one app."""
    data = {"include_assets": True, **({"include_screenshots": True} if screenshots else {})}
    req = {"ids": [{"appid": appid}], "context": {"language": "english", "country_code": "US"},
           "data_request": data}
    url = ("https://api.steampowered.com/IStoreBrowseService/GetItems/v1?"
           + urllib.parse.urlencode({"input_json": json.dumps(req)}))
    return (_get_json(url).get("response", {}).get("store_items") or [{}])[0]


def _asset_urls(assets, *names):
    fmt = assets.get("asset_url_format")
    if not fmt:
        return []
    return list(dict.fromkeys(STEAM_ASSETS + fmt.replace("${FILENAME}", assets[n]) for n in names if assets.get(n)))


def steam_lookup(title):
    appid = steam_appid(title)
    if appid is None:
        return None
    assets = steam_item(appid).get("assets") or {}
    if not assets.get("asset_url_format"):
        return None
    tall = _asset_urls(assets, "library_capsule_2x", "library_capsule")
    wide = _asset_urls(assets, "main_capsule", "header")
    return {"tall": next(iter(tall), None), "wide": next(iter(wide), None), "src": f"steam:{appid}"}


def steam_images(title):
    """Every picture the store has for the game: posters, capsules, hero banner, screenshots."""
    appid = steam_appid(title)
    if appid is None:
        return []
    item = steam_item(appid, screenshots=True)
    assets = item.get("assets") or {}
    urls = []
    # the 2x and 1x files are the same picture: keep the bigger one
    for names in (("library_capsule_2x", "library_capsule"), ("main_capsule",), ("header_2x", "header"),
                  ("library_hero_2x", "library_hero")):
        urls += _asset_urls(assets, *names)[:1]
    shots = (item.get("screenshots") or {}).get("all_ages_screenshots") or []
    for shot in sorted(shots, key=lambda s: s.get("ordinal", 0)):
        if shot.get("filename"):
            urls.append(STEAM_ASSETS + shot["filename"])
    return urls


# ---- Wikipedia (games that are not on Steam) ----

def _classify(url, width, height):
    """Which shapes an image can serve: tall, wide, or both when it is near square."""
    ratio = (width or 1) / (height or 1)
    return {"tall": url if ratio < 1.2 else None, "wide": url if ratio > 0.85 else None}


def wikipedia_page(page_title):
    """Infobox image of one article, if the article is about a video game."""
    page = urllib.parse.quote(page_title.replace(" ", "_"), safe="")
    summary = _get_json(f"https://en.wikipedia.org/api/rest_v1/page/summary/{page}")
    if "video game" not in (summary.get("description") or "").lower():
        return None
    img = summary.get("originalimage") or {}
    if not img.get("source"):
        return None
    return {**_classify(img["source"], img.get("width"), img.get("height")), "src": f"wikipedia:{page_title}"}


def wikipedia_lookup(title):
    if title.startswith("wikipedia:"):
        return wikipedia_page(title[len("wikipedia:"):])
    base = _strip_parens(title)
    q = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": f"{base} video game",
                                "srlimit": 5, "format": "json"})
    results = _get_json(f"https://en.wikipedia.org/w/api.php?{q}").get("query", {}).get("search", [])
    query = _words(base)
    titles = [r["title"] for r in results]
    best = _best_match(query, base, titles)
    for idx in ([] if best is None else [best]) + list(range(len(titles))):
        res = wikipedia_page(titles[idx])
        if res:
            return res
    return None


# ---- cache ----

def load_index():
    return read_json(INDEX_FILE)


def save_index(index):
    try:
        write_json(INDEX_FILE, index, indent=1)
    except OSError:
        pass


def search_term(game, cfg):
    """What to look up: the title, or its art_names override. An override can be a search
    name, "wikipedia:<article>", an image URL, or a table {tall = "<url>", wide = "<url>"}."""
    override = cfg["art_names"].get(game.title, game.title)
    if isinstance(override, dict):
        return json.dumps({k: override[k] for k in ("tall", "wide") if k in override}, sort_keys=True)
    return override


def apply_cached(games, cfg):
    """Use covers found online on earlier runs."""
    index = load_index()
    for g in games:
        entry = index.get(search_term(g, cfg)) or {}
        for kind in ("tall", "wide"):
            url = entry.get(kind)
            if url and cached_path(url).is_file():
                setattr(g, f"art_{kind}", str(cached_path(url)))
                if kind == "tall":
                    g.tall_fits = True


def lookup(term, kinds):
    """Find covers for `kinds` ("tall"/"wide"). Steam first; Wikipedia for what is still missing."""
    if is_url(term):  # art_names pointing straight at an image
        return {k: term for k in kinds}
    if term.startswith("{"):  # art_names with one URL per shape
        urls = json.loads(term)
        return {k: urls.get(k) for k in kinds}
    found = {k: None for k in kinds}
    for source in (steam_lookup, wikipedia_lookup):
        if all(found.values()):
            break
        try:
            res = source(term)
        except Exception as e:
            print(f"gamepad-menu: {source.__name__}({term!r}) failed: {e}", file=sys.stderr)
            continue
        for k in kinds:
            found[k] = found[k] or (res or {}).get(k) or None
    return found


def fetch_missing(wanted, on_found):
    """wanted: [(game key, search term, [kinds])]; calls on_found(key, kind, path). Worker thread."""
    index = load_index()
    for key, term, kinds in wanted:
        entry = index.get(term, {})
        stale = time.time() - entry.get("t", 0) > RETRY_MISSES_AFTER
        todo = [k for k in kinds if k not in entry or (entry[k] is None and stale)]
        if todo:
            entry.update(lookup(term, todo))
            entry["t"] = time.time()
            index[term] = entry
            save_index(index)
        for k in kinds:
            if entry.get(k):
                try:
                    on_found(key, k, download(entry[k]))
                except Exception as e:
                    print(f"gamepad-menu: download failed for {term!r}: {e}", file=sys.stderr)


# ---- images chosen by hand (game settings) ----

def local_path(ref):
    """A chosen image is a URL (kept in the cache) or a local file."""
    return str(cached_path(ref)) if is_url(ref) else ref


def apply_picks(games, cfg):
    """Set pick_tall / pick_wide from settings. Returns [(key, kind, url)] still to download."""
    missing = []
    for g in games:
        for kind, ref in (cfg["art_pick"].get(g.key) or {}).items():
            if kind not in ("tall", "wide") or not ref:
                continue
            path = local_path(ref)
            if os.path.isfile(path):
                setattr(g, f"pick_{kind}", path)
            elif is_url(ref):
                missing.append((g.key, kind, ref))
    return missing


def online_images(term):
    """Image URLs from Steam and Wikipedia, cached in online.json like the covers."""
    index = load_index()
    entry = index.get(term, {})
    if "all" in entry and (entry["all"] or time.time() - entry.get("all_t", 0) < RETRY_MISSES_AFTER):
        return entry["all"]
    urls = []
    for source in (steam_images, wikipedia_lookup):
        try:
            res = source(term)
        except Exception as e:
            print(f"gamepad-menu: {source.__name__}({term!r}) failed: {e}", file=sys.stderr)
            continue
        if isinstance(res, dict):
            res = [res.get("tall"), res.get("wide")]
        urls += [u for u in res or [] if u and u not in urls]
    index = load_index()  # the cover worker may have written meanwhile
    index.setdefault(term, {}).update({"all": urls, "all_t": time.time()})
    save_index(index)
    return urls


def candidates(game, cfg, on_found):
    """Every image there is for one game; calls on_found(ref, local path) as each one is ready.
    ref is what goes into settings: a URL or a local file. Worker thread."""
    seen = set()

    def offer(ref, path):
        name = os.path.basename(path)
        if name not in seen and os.path.isfile(path):
            seen.add(name)
            on_found(ref, path)

    refs = (cfg["art_pick"].get(game.key) or {}).values()
    for path in [game.art_tall, game.art_wide] + [local_path(r) for r in refs if r]:
        if path:
            offer(next((r for r in refs if r and local_path(r) == path), path), path)
    urls = list(game.art_urls)
    term = search_term(game, cfg)
    if cfg["online_art"]:
        if is_url(term):
            urls.append(term)
        elif term.startswith("{"):
            urls += [u for u in json.loads(term).values() if u]
        else:
            urls += online_images(term)
    todo = [url for url in dict.fromkeys(urls) if cached_path(url).name not in seen]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(download, url): url for url in todo}
        for fut in as_completed(futures):
            try:
                offer(futures[fut], fut.result())
            except Exception as e:
                print(f"gamepad-menu: download failed: {futures[fut]}: {e}", file=sys.stderr)
