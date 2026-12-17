#!/usr/bin/env python3
"""
ig_ad_checker.py - find out whether Instagram posts / collaborations were run as ads.

Modes
  links   Check specific post or reel links (given on the command line or in a .txt/.csv file).
  brand   Find a brand's collaborations (Collab posts, "Paid partnership" posts and, optionally,
          creators' posts that tag the brand) and check each one.

Free data sources
  * Instagram post data through Instaloader: owner, Collab co-authors, "Paid partnership"
    label, caption and date.
  * Meta Ad Library API (ads_archive): ads delivered in the EU (kept for about a year) and
    political / issue ads worldwide. Commercial ads that ran only outside the EU are NOT in
    the API, so every row also gets Ad Library website links for checking active ads by hand.

See README.md for setup.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import random
import re
import sys
import time
import unicodedata
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import quote_plus

try:
    import requests
    import instaloader
except ImportError:  # pragma: no cover
    sys.exit("Missing dependencies. Run:  pip install -r requirements.txt")

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_API_VERSION = "v24.0"

# EU member states. The Ad Library API returns commercial ads only if they reached one of these.
EU_COUNTRIES = [
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE",
    "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
]

URL_RE = re.compile(r"(?:https?://)?(?:www\.)?instagram\.com/[^\s,;\"'<>]+", re.I)
SHORTCODE_IN_URL_RE = re.compile(
    r"instagram\.com/(?:[A-Za-z0-9_.]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]+)", re.I
)
BARE_SHORTCODE_RE = re.compile(r"^[A-Za-z0-9_-]{8,20}$")

STATUS_FOUND = "AD FOUND"
STATUS_POSSIBLE = "POSSIBLE AD - verify"
STATUS_NONE = "NO AD IN EU ARCHIVE"
STATUS_UNCHECKED = "NOT CHECKED (no Meta token)"
STATUS_ERROR = "ERROR"


# --------------------------------------------------------------------------- helpers

def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def load_dotenv(path: Path) -> None:
    """Minimal .env reader (KEY=value lines). Existing environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def normalize(text: str | None) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[^\w\s]", " ", text).replace("_", " ")
    return re.sub(r"\s+", " ", text).strip()


def words(text: str | None) -> list[str]:
    return [w for w in normalize(text).split() if len(w) > 2]


def text_similarity(a: str | None, b: str | None) -> float:
    """0..1 similarity between a post caption and an ad's text."""
    a_n, b_n = normalize(a)[:800], normalize(b)[:800]
    if not a_n or not b_n:
        return 0.0
    seq = SequenceMatcher(None, a_n, b_n).ratio()
    wa, wb = set(words(a)), set(words(b))
    contain = 0.0
    if min(len(wa), len(wb)) >= 4:  # ad text is often a trimmed version of the caption
        contain = len(wa & wb) / min(len(wa), len(wb)) * 0.95
    return round(max(seq, contain), 3)


def compact(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", normalize(text))


def name_matches(page_name: str | None, names: list[str]) -> bool:
    p = compact(page_name)
    if len(p) < 3:
        return False
    for n in names:
        c = compact(n)
        if len(c) >= 3 and (c in p or p in c):
            return True
    return False


def caption_snippet(caption: str | None, n_words: int = 6) -> str:
    """A few distinctive caption words (no hashtags/mentions) to search the Ad Library with."""
    if not caption:
        return ""
    clean = re.sub(r"[#@][\w.]+", " ", caption)
    ws = [w for w in words(clean) if not w.isdigit()]
    return " ".join(ws[:n_words])[:100]


def ad_library_web_url(query: str) -> str:
    """Public Ad Library website search (active ads, all countries) - works for US ads too."""
    return (
        "https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=ALL"
        f"&q={quote_plus(query)}&search_type=keyword_unordered&media_type=all"
    )


def parse_day(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value[:10]).date()
    except ValueError:
        return None


def unique(items) -> list:
    seen, out = set(), []
    for item in items:
        key = item.lower() if isinstance(item, str) else item
        if item and key not in seen:
            seen.add(key)
            out.append(item)
    return out


def shortcode_from(text: str) -> str | None:
    m = SHORTCODE_IN_URL_RE.search(text)
    if m:
        return m.group(1)
    if BARE_SHORTCODE_RE.match(text.strip()):
        return text.strip()
    return None


def read_link_inputs(items: list[str]) -> list[tuple[str, str]]:
    """Return [(original_input, shortcode)] from URLs, shortcodes or .txt/.csv files of links."""
    found: list[tuple[str, str]] = []
    for item in items:
        path = Path(item).expanduser()
        if path.is_file():
            lines = path.read_text(encoding="utf-8-sig").splitlines()
            text = "\n".join(ln for ln in lines if not ln.lstrip().startswith("#"))
            for m in URL_RE.finditer(text):
                code = shortcode_from(m.group(0))
                if code:
                    found.append((m.group(0), code))
                else:
                    log(f"  skipping (not a post/reel link): {m.group(0)}")
        else:
            code = shortcode_from(item)
            if code:
                found.append((item, code))
            else:
                log(f"  skipping (not a post/reel link or shortcode): {item}")
    seen, out = set(), []
    for original, code in found:
        if code not in seen:
            seen.add(code)
            out.append((original, code))
    return out


# --------------------------------------------------------------------------- Ad Library API

class AdLibraryError(Exception):
    def __init__(self, message: str, fatal: bool = False):
        super().__init__(message)
        self.fatal = fatal


class AdLibrary:
    FULL_FIELDS = [
        "id", "page_id", "page_name", "ad_creative_bodies", "ad_creative_link_titles",
        "ad_delivery_start_time", "ad_delivery_stop_time", "publisher_platforms",
        "eu_total_reach", "beneficiary_payers",
    ]
    BASIC_FIELDS = [
        "id", "page_id", "page_name", "ad_creative_bodies",
        "ad_delivery_start_time", "ad_delivery_stop_time", "publisher_platforms",
    ]

    def __init__(self, token: str, countries: list[str], api_version: str = DEFAULT_API_VERSION,
                 instagram_only: bool = True, max_pages: int = 3):
        self.token = token
        self.countries = countries
        self.endpoint = f"https://graph.facebook.com/{api_version}/ads_archive"
        self.instagram_only = instagram_only
        self.max_pages = max_pages
        self.fields = list(self.FULL_FIELDS)
        self.cache: dict[str, list[dict]] = {}
        self.http = requests.Session()

    def _scrub(self, text: str) -> str:
        return text.replace(self.token, "***") if self.token else text

    def _get(self, url: str, params: dict | None) -> dict:
        for attempt in range(4):
            try:
                resp = self.http.get(url, params=params, timeout=40)
            except requests.RequestException as exc:
                if attempt == 3:
                    raise AdLibraryError(self._scrub(f"network error: {exc}"))
                time.sleep(5 * (attempt + 1))
                continue
            try:
                data = resp.json()
            except ValueError:
                raise AdLibraryError(f"HTTP {resp.status_code}: response was not JSON")
            err = data.get("error")
            if not err:
                return data
            code = err.get("code")
            message = self._scrub(str(err.get("message", "")))
            if code in (4, 17, 32, 613):
                wait = 60 * (attempt + 1)
                log(f"  Ad Library rate limit hit, waiting {wait}s ...")
                time.sleep(wait)
                continue
            if code == 190:
                raise AdLibraryError(
                    "Meta token is invalid or expired - generate a new one (README, step 3).", fatal=True)
            if code in (10, 200) or "permission" in message.lower() or "identity" in message.lower():
                raise AdLibraryError(
                    f"Meta refused access: {message}. Make sure you confirmed your identity at "
                    "facebook.com/ID and accepted the Ad Library API terms (README, step 3).", fatal=True)
            raise AdLibraryError(f"{message} (code {code})")
        raise AdLibraryError("still rate limited after several retries")

    def search(self, terms: str) -> list[dict]:
        terms = re.sub(r"\s+", " ", terms or "").strip()[:100]
        if not terms:
            return []
        if terms in self.cache:
            return self.cache[terms]
        params = {
            "access_token": self.token,
            "search_terms": terms,
            "search_type": "KEYWORD_UNORDERED",
            "ad_type": "ALL",
            "ad_active_status": "ALL",
            "ad_reached_countries": json.dumps(self.countries),
            "fields": ",".join(self.fields),
            "limit": 100,
        }
        if self.instagram_only:
            params["publisher_platforms"] = json.dumps(["INSTAGRAM"])
        try:
            data = self._get(self.endpoint, params)
        except AdLibraryError as exc:
            # Some optional fields aren't available on every API version - retry with the basics.
            if not exc.fatal and self.fields != self.BASIC_FIELDS and "field" in str(exc).lower():
                self.fields = list(self.BASIC_FIELDS)
                params["fields"] = ",".join(self.fields)
                data = self._get(self.endpoint, params)
            else:
                raise
        ads = list(data.get("data", []))
        pages, next_url = 1, (data.get("paging") or {}).get("next")
        while next_url and pages < self.max_pages:
            time.sleep(0.3)
            data = self._get(next_url, None)
            ads.extend(data.get("data", []))
            pages += 1
            next_url = (data.get("paging") or {}).get("next")
        self.cache[terms] = ads
        return ads


# --------------------------------------------------------------------------- results

@dataclass
class Row:
    input: str = ""
    post_url: str = ""
    relation: str = ""
    owner: str = ""
    collaborators: str = ""
    paid_partnership_with: str = ""
    post_date: str = ""
    caption_preview: str = ""
    ad_status: str = ""
    match_score: str = ""
    ad_page: str = ""
    ad_start: str = ""
    ad_stop: str = ""
    ad_platforms: str = ""
    ad_eu_reach: str = ""
    ad_paid_by: str = ""
    ad_library_link: str = ""
    check_active_ads: str = ""
    notes: str = ""
    # not written to the CSV
    manual_links: list = field(default_factory=list, repr=False)


CSV_FIELDS = [f.name for f in fields(Row) if f.name != "manual_links"]


@dataclass
class PostInfo:
    shortcode: str
    owner: str
    owner_full_name: str
    coauthors: list[str]
    sponsors: list[str]
    is_paid_partnership: bool
    caption: str
    posted: datetime | None


def _safe(fn, default):
    try:
        value = fn()
        return default if value is None else value
    except Exception:
        return default


def extract_post_info(post) -> PostInfo:
    owner = _safe(lambda: post.owner_username, "")
    coauthors = _safe(lambda: [p.username for p in post.coauthor_producers], None)
    if coauthors is None:  # Instaloader has no property for Collab co-authors: read the raw metadata
        nodes = _safe(lambda: post._field("coauthor_producers") or [], [])
        coauthors = [n.get("username") for n in nodes if isinstance(n, dict) and n.get("username")]
    coauthors = [c for c in unique(coauthors) if c.lower() != owner.lower()]
    sponsors = unique(_safe(lambda: [p.username for p in post.sponsor_users], []))
    return PostInfo(
        shortcode=post.shortcode,
        owner=owner,
        owner_full_name=_safe(lambda: (post._node.get("owner") or {}).get("full_name") or "", ""),
        coauthors=coauthors,
        sponsors=sponsors,
        is_paid_partnership=bool(_safe(lambda: post.is_sponsored, False)) or bool(sponsors),
        caption=_safe(lambda: post.caption or "", ""),
        posted=_safe(lambda: post.date_utc, None),
    )


def best_ad_match(info: PostInfo, ads: list[dict], names: list[str]) -> tuple[float, dict | None]:
    post_day = info.posted.date() if info.posted else None
    best_score, best_ad = 0.0, None
    for ad in ads:
        start = parse_day(ad.get("ad_delivery_start_time"))
        if post_day and start and start < post_day - timedelta(days=1):
            continue  # an ad can't boost a post before the post existed
        texts = (ad.get("ad_creative_bodies") or []) + (ad.get("ad_creative_link_titles") or [])
        score = max((text_similarity(info.caption, t) for t in texts), default=0.0)
        if name_matches(ad.get("page_name"), names):
            score = min(1.0, score + 0.1)
        if score > best_score:
            best_score, best_ad = score, ad
    return round(best_score, 3), best_ad


def format_payers(value) -> str:
    if not value:
        return ""
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, dict):
                payer, benef = item.get("payer"), item.get("beneficiary")
                parts.append(f"{payer} (for {benef})" if benef and benef != payer else str(payer or benef))
            else:
                parts.append(str(item))
        return "; ".join(p for p in parts if p and p != "None")
    return str(value)


def format_reach(value) -> str:
    if value in (None, ""):
        return ""
    return str(value)


class Checker:
    def __init__(self, loader, adlib: AdLibrary | None, threshold: float, delay: float):
        self.L = loader
        self.adlib = adlib
        self.threshold = threshold
        self.delay = delay

    def pause(self) -> None:
        if self.delay > 0:
            time.sleep(self.delay + random.uniform(0, self.delay / 2))

    def fetch_post(self, shortcode: str):
        return instaloader.Post.from_shortcode(self.L.context, shortcode)

    def check(self, post, original_input: str, relation: str = "", extra_names: list[str] | None = None) -> Row:
        info = extract_post_info(post)
        row = Row(
            input=original_input,
            post_url=f"https://www.instagram.com/p/{info.shortcode}/",
            relation=relation,
            owner=info.owner,
            collaborators=", ".join(info.coauthors),
            paid_partnership_with=", ".join(info.sponsors) or ("yes" if info.is_paid_partnership else ""),
            post_date=info.posted.strftime("%Y-%m-%d") if info.posted else "",
            caption_preview=re.sub(r"\s+", " ", info.caption)[:120],
        )
        accounts = unique([info.owner, *info.coauthors, *info.sponsors, *(extra_names or [])])
        names = unique([*accounts, info.owner_full_name])

        snippet = caption_snippet(info.caption)
        row.manual_links = ([("caption", ad_library_web_url(snippet))] if snippet else []) + [
            (a, ad_library_web_url(a)) for a in accounts
        ]
        row.check_active_ads = " | ".join(url for _, url in row.manual_links)

        if not self.adlib:
            row.ad_status = STATUS_UNCHECKED
            row.notes = "Add a Meta token to search the EU ad archive; use the links to check active ads."
            return row

        terms = [snippet] if snippet else []
        for n in names:
            terms.append(n)
            if re.search(r"[._]", n):
                terms.append(re.sub(r"[._]+", " ", n).strip())
        ads, seen = [], set()
        try:
            for term in unique(terms)[:8]:
                for ad in self.adlib.search(term):
                    if ad.get("id") not in seen:
                        seen.add(ad.get("id"))
                        ads.append(ad)
        except AdLibraryError as exc:
            if exc.fatal:
                raise
            row.ad_status = STATUS_ERROR
            row.notes = f"Ad Library search failed: {exc}"
            return row

        score, ad = best_ad_match(info, ads, names)
        row.match_score = f"{score:.2f}" if ads else ""
        if ad and score >= self.threshold:
            row.ad_status = STATUS_FOUND
        elif ad and score >= self.threshold - 0.2:
            row.ad_status = STATUS_POSSIBLE
        else:
            row.ad_status = STATUS_NONE
            ad = None
        if ad:
            row.ad_page = ad.get("page_name", "")
            row.ad_start = ad.get("ad_delivery_start_time", "")[:10]
            row.ad_stop = (ad.get("ad_delivery_stop_time") or "")[:10] or "still running"
            row.ad_platforms = ", ".join(ad.get("publisher_platforms") or [])
            row.ad_eu_reach = format_reach(ad.get("eu_total_reach"))
            row.ad_paid_by = format_payers(ad.get("beneficiary_payers"))
            row.ad_library_link = f"https://www.facebook.com/ads/library/?id={ad.get('id')}"
        notes = []
        if not info.caption:
            notes.append("Post has no caption, so it can't be matched by text.")
        if row.ad_status == STATUS_NONE:
            notes.append("Not in Meta's EU archive. Ads shown only outside the EU can't be seen "
                         "here - open the check_active_ads links to look for active ads.")
        row.notes = " ".join(notes)
        return row


# --------------------------------------------------------------------------- Instagram

def make_loader(ig_user: str | None):
    L = instaloader.Instaloader(
        quiet=True, download_pictures=False, download_videos=False,
        download_video_thumbnails=False, download_geotags=False, download_comments=False,
        save_metadata=False, compress_json=False, max_connection_attempts=3,
    )
    if ig_user:
        try:
            L.load_session_from_file(ig_user)
            log(f"Using saved Instagram session for @{ig_user}")
        except FileNotFoundError:
            sys.exit(f"No saved Instagram session for @{ig_user}. Create one first:\n"
                     f"    instaloader --login {ig_user}\n(see README, step 2)")
    else:
        log("No --ig-user given: using Instagram without logging in. "
            "This often gets blocked; see README, step 2.")
    return L


def instagram_error_row(original: str, shortcode: str, exc: Exception, relation: str = "") -> Row:
    message = str(exc) or exc.__class__.__name__
    hint = ""
    low = message.lower()
    if "login" in low or "401" in low or "please wait" in low or "403" in low:
        hint = " Instagram blocked the request: log in with --ig-user, slow down with --delay, or wait a while."
    elif "not found" in low or "404" in low:
        hint = " Post not found: it may be deleted, private or the link may be wrong."
    return Row(input=original, post_url=f"https://www.instagram.com/p/{shortcode}/" if shortcode else "",
               relation=relation, ad_status=STATUS_ERROR, notes=(message + hint)[:400])


# --------------------------------------------------------------------------- output

def write_csv(rows: list[Row], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:  # utf-8-sig opens cleanly in Excel
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for r in rows:
            d = asdict(r)
            d.pop("manual_links", None)
            writer.writerow(d)


STATUS_COLORS = {
    STATUS_FOUND: "#d1fadf", STATUS_POSSIBLE: "#fef0c7", STATUS_NONE: "#f2f4f7",
    STATUS_UNCHECKED: "#f2f4f7", STATUS_ERROR: "#fee4e2",
}


def write_html(rows: list[Row], path: Path, title: str) -> None:
    e = html.escape

    def link(url: str, label: str) -> str:
        return f'<a href="{e(url)}" target="_blank" rel="noopener">{e(label)}</a>' if url else ""

    body = []
    for r in rows:
        manual = "<br>".join(link(u, f"Active ads: {lbl}") for lbl, u in r.manual_links)
        ad_bits = ""
        if r.ad_page:
            ad_bits = (f"{e(r.ad_page)}<br>{e(r.ad_start)} → {e(r.ad_stop)}"
                       f"{'<br>Paid by: ' + e(r.ad_paid_by) if r.ad_paid_by else ''}"
                       f"{'<br>EU reach: ' + e(r.ad_eu_reach) if r.ad_eu_reach else ''}"
                       f"<br>{link(r.ad_library_link, 'Open ad')}")
        body.append(
            f'<tr><td>{link(r.post_url, r.post_url.rstrip("/").split("/")[-1] or r.input)}'
            f'<br><small>{e(r.post_date)}</small></td>'
            f"<td>{e(r.relation)}</td>"
            f"<td>@{e(r.owner)}{'<br>with ' + e(r.collaborators) if r.collaborators else ''}"
            f"{'<br>Paid partnership: ' + e(r.paid_partnership_with) if r.paid_partnership_with else ''}</td>"
            f'<td style="background:{STATUS_COLORS.get(r.ad_status, "#fff")}"><b>{e(r.ad_status)}</b>'
            f"{'<br><small>score ' + e(r.match_score) + '</small>' if r.match_score else ''}</td>"
            f"<td>{ad_bits}</td><td>{manual}</td>"
            f"<td><small>{e(r.caption_preview)}</small></td><td><small>{e(r.notes)}</small></td></tr>"
        )
    doc = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{e(title)}</title>
<style>body{{font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;margin:24px;color:#101828}}
table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{border:1px solid #e4e7ec;padding:8px;vertical-align:top;text-align:left}}
th{{background:#f9fafb}}a{{color:#155eef}}small{{color:#475467}}</style></head><body>
<h2>{e(title)}</h2>
<p><small>Generated {datetime.now().strftime("%Y-%m-%d %H:%M")}. "No ad in EU archive" only covers ads shown in the EU
(past ~year) and political ads. For other ads, use the "Active ads" links - they show ads running right now, worldwide.</small></p>
<table><tr><th>Post</th><th>Relation</th><th>Accounts</th><th>Ad status</th><th>Matched ad</th>
<th>Check by hand</th><th>Caption</th><th>Notes</th></tr>
{''.join(body)}</table></body></html>"""
    path.write_text(doc, encoding="utf-8")


def print_summary(rows: list[Row], csv_path: Path, html_path: Path) -> None:
    counts: dict[str, int] = {}
    for r in rows:
        counts[r.ad_status] = counts.get(r.ad_status, 0) + 1
    print(f"\nChecked {len(rows)} post(s):")
    for status, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {status:<28} {n}")
    hits = [r for r in rows if r.ad_status in (STATUS_FOUND, STATUS_POSSIBLE)]
    for r in hits:
        print(f"  -> {r.post_url}  {r.ad_status}  ({r.ad_page}, {r.ad_start} to {r.ad_stop})")
    print(f"\nResults: {csv_path}\nReport:  {html_path}  (open in a browser for clickable links)")


# --------------------------------------------------------------------------- modes

def run_links(args, checker: Checker, rows: list[Row]) -> list[Row]:
    inputs = read_link_inputs(args.inputs)
    if not inputs:
        sys.exit("No Instagram post or reel links found in the input.")
    log(f"Checking {len(inputs)} post(s) ...")
    for i, (original, code) in enumerate(inputs, 1):
        log(f"[{i}/{len(inputs)}] {code}")
        try:
            post = checker.fetch_post(code)
        except Exception as exc:
            rows.append(instagram_error_row(original, code, exc))
        else:
            rows.append(checker.check(post, original))
        if i < len(inputs):
            checker.pause()
    return rows


def describe_brand_relation(info: PostInfo, brand: str, own: bool) -> str:
    b = brand.lower()
    if own:
        parts = []
        if info.coauthors:
            parts.append("Collab with " + ", ".join("@" + c for c in info.coauthors))
        if info.is_paid_partnership:
            parts.append("Paid partnership" + (" with " + ", ".join("@" + s for s in info.sponsors)
                                                if info.sponsors else ""))
        return " + ".join(parts) or "brand post"
    if b in (s.lower() for s in info.sponsors):
        return f"Creator post, paid partnership with @{brand}"
    if b in (c.lower() for c in info.coauthors):
        return f"Collab owned by @{info.owner}"
    return f"Creator post tagging @{brand}"


def run_brand(args, checker: Checker, rows: list[Row]) -> list[Row]:
    L = checker.L
    brand = args.username.lstrip("@")
    try:
        profile = instaloader.Profile.from_username(L.context, brand)
    except Exception as exc:
        sys.exit(f"Couldn't load @{brand}: {exc}")
    brand_names = unique([brand, _safe(lambda: profile.full_name, "")])
    since = datetime.fromisoformat(args.since).replace(tzinfo=timezone.utc) if args.since else None

    def too_old(post) -> bool:
        posted = _safe(lambda: post.date_utc, None)
        if not (since and posted):
            return False
        posted = posted if posted.tzinfo else posted.replace(tzinfo=timezone.utc)
        return posted < since

    def process(post, own: bool) -> None:
        code = _safe(lambda: post.shortcode, "")
        try:
            info = extract_post_info(post)
            is_collab = bool(info.coauthors) or info.is_paid_partnership
            if own and not (is_collab or args.all_posts):
                return
            relation = describe_brand_relation(info, brand, own)
            log(f"  {code}: {relation}")
            rows.append(checker.check(post, f"https://www.instagram.com/p/{code}/", relation, brand_names))
        except AdLibraryError:
            raise
        except Exception as exc:
            rows.append(instagram_error_row(code, code, exc))

    log(f"Scanning up to {args.max_posts} posts from @{brand} ...")
    old_streak = 0
    try:
        for n, post in enumerate(profile.get_posts(), 1):
            if n > args.max_posts:
                break
            if too_old(post):
                old_streak += 1
                if old_streak >= 4:  # pinned posts can be old, so don't stop at the first one
                    break
                continue
            old_streak = 0
            process(post, own=True)
            checker.pause()
    except AdLibraryError:
        raise
    except Exception as exc:
        log(f"  Stopped reading @{brand}'s posts: {exc}")
        rows.append(instagram_error_row(f"@{brand} posts", "", exc))

    if args.tagged:
        log(f"Scanning up to {args.max_tagged} creator posts that tag @{brand} ...")
        try:
            for n, post in enumerate(profile.get_tagged_posts(), 1):
                if n > args.max_tagged:
                    break
                if too_old(post):
                    continue
                process(post, own=False)
                checker.pause()
        except AdLibraryError:
            raise
        except Exception as exc:
            log(f"  Stopped reading tagged posts: {exc}")
            rows.append(instagram_error_row(f"@{brand} tagged posts", "", exc))

    if not rows:
        log("No collaboration posts found in the scanned range (try --max-posts, --tagged or --all-posts).")
    return rows


# --------------------------------------------------------------------------- CLI

EXAMPLES = """examples:
  python ig_ad_checker.py links links.txt
  python ig_ad_checker.py links https://www.instagram.com/p/ABC123xyz/ https://www.instagram.com/reel/XYZ987abc/
  python ig_ad_checker.py brand glossier --max-posts 60 --tagged
  python ig_ad_checker.py brand glossier --since 2026-06-01 --out results/glossier.csv
"""


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--out", help="CSV output path (default: results/<mode>_<timestamp>.csv). "
                                      "An .html report is written next to it.")
    common.add_argument("--ig-user", default=os.environ.get("IG_USER") or None,
                        help="Instagram username whose saved Instaloader session to use (or IG_USER in .env)")
    common.add_argument("--token", default=os.environ.get("META_AD_LIBRARY_TOKEN") or None,
                        help="Meta Ad Library API token (or META_AD_LIBRARY_TOKEN in .env). "
                             "Without it, only post info and manual-check links are produced.")
    common.add_argument("--countries", default=",".join(EU_COUNTRIES),
                        help="comma-separated country codes to search ads in (default: all EU countries)")
    common.add_argument("--api-version", default=os.environ.get("META_API_VERSION", DEFAULT_API_VERSION),
                        help=f"Graph API version (default {DEFAULT_API_VERSION})")
    common.add_argument("--threshold", type=float, default=0.6,
                        help="caption/ad text similarity needed to call it an ad (0-1, default 0.6)")
    common.add_argument("--delay", type=float, default=4.0,
                        help="seconds to wait between Instagram posts (default 4; raise it if you get blocked)")
    common.add_argument("--all-placements", action="store_true",
                        help="also match ads that didn't run on Instagram (Facebook-only etc.)")

    parser = argparse.ArgumentParser(
        description="Check whether Instagram posts / collaborations were run as ads.",
        epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="mode", required=True)

    p_links = sub.add_parser("links", parents=[common], help="check a list of post/reel links",
                             epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter)
    p_links.add_argument("inputs", nargs="+", help="post/reel URLs, shortcodes, or .txt/.csv files with links")

    p_brand = sub.add_parser("brand", parents=[common], help="find a brand's collaborations and check them",
                             epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter)
    p_brand.add_argument("username", help="the brand's Instagram username")
    p_brand.add_argument("--max-posts", type=int, default=50, help="how many recent brand posts to scan (default 50)")
    p_brand.add_argument("--since", help="only posts on or after this date (YYYY-MM-DD)")
    p_brand.add_argument("--tagged", action="store_true",
                         help="also scan creators' posts that tag the brand (needs --ig-user)")
    p_brand.add_argument("--max-tagged", type=int, default=50, help="how many tagged posts to scan (default 50)")
    p_brand.add_argument("--all-posts", action="store_true",
                         help="check every brand post, not only Collab / Paid-partnership posts")
    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv(SCRIPT_DIR / ".env")
    args = build_parser().parse_args(argv)
    if args.mode == "brand" and args.since:
        try:
            datetime.fromisoformat(args.since)
        except ValueError:
            sys.exit("--since must look like 2026-06-01")

    countries = [c.strip().upper() for c in args.countries.split(",") if c.strip()]
    adlib = None
    if args.token:
        adlib = AdLibrary(args.token, countries, args.api_version, instagram_only=not args.all_placements)
    else:
        log("No Meta token found: skipping the Ad Library API (see README, step 3).")

    checker = Checker(make_loader(args.ig_user), adlib, args.threshold, args.delay)

    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    csv_path = Path(args.out).expanduser() if args.out else SCRIPT_DIR / "results" / f"{args.mode}_{stamp}.csv"
    html_path = csv_path.with_suffix(".html")
    title = ("Instagram ad check: " + (f"@{args.username.lstrip('@')} collaborations"
                                       if args.mode == "brand" else "post links"))

    rows: list[Row] = []
    exit_code = 0
    try:
        if args.mode == "links":
            run_links(args, checker, rows)
        else:
            run_brand(args, checker, rows)
    except AdLibraryError as exc:
        log(f"\nStopped: {exc}")
        exit_code = 2
    except KeyboardInterrupt:
        log("\nInterrupted - saving what was checked so far.")
        exit_code = 130
    finally:
        if rows:
            write_csv(rows, csv_path)
            write_html(rows, html_path, title)
    if rows:
        print_summary(rows, csv_path, html_path)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
