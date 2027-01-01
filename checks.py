"""All the checks behind the Source Checker.

Nothing here draws on the page: these functions only fetch and analyse,
and check_source() returns everything as one dictionary. app.py displays it.
"""
import calendar
import statistics
from datetime import datetime, timezone
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

import feedparser
import requests
from bs4 import BeautifulSoup

USER_AGENT = "CodaraSourceChecker/0.1"
TIMEOUT = 10  # seconds before we give up on a site
PROBE_TIMEOUT = 5  # shorter timeout for secondary requests (feed guesses, robots.txt)
STALE_DAYS = 30  # a feed with nothing newer than this is considered abandoned
COMMON_FEED_PATHS = ["/feed", "/rss", "/rss.xml", "/feed.xml", "/atom.xml", "/index.xml", "/feed/rss"]
FEED_TYPES = ["application/rss+xml", "application/atom+xml", "application/xml", "text/xml"]


# ---------- Fetching ----------

def fetch(url, timeout=TIMEOUT):
    """Download the URL. Returns (response, error_message); one of them is None."""
    try:
        response = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
        return response, None
    except requests.exceptions.Timeout:
        return None, f"The site didn't respond within {timeout} seconds."
    except requests.exceptions.ConnectionError:
        return None, "Couldn't connect. The site may not exist or may be down."
    except requests.exceptions.RequestException as e:
        return None, f"The request failed: {e}"


def check_url(url):
    """Add https:// if missing (falling back to http:// if https fails), then fetch."""
    if url.startswith(("http://", "https://")):
        return fetch(url)

    response, error = fetch("https://" + url)
    if response is None:
        response, error = fetch("http://" + url)
    return response, error


def page_language(response):
    """Read the language the page declares in <html lang="...">."""
    if "xml" in response.headers.get("Content-Type", ""):
        return None  # a feed, not a web page; its language is read from the feed instead
    soup = BeautifulSoup(response.text, "html.parser")
    html = soup.find("html")
    if html and html.get("lang"):
        return html["lang"]
    return None


# ---------- Feed ----------

def parse_feed(response):
    """Return the parsed feed if the response is a real feed with items, else None."""
    if response is None or response.status_code != 200:
        return None
    parsed = feedparser.parse(response.content)
    if parsed.version and parsed.entries:
        return parsed
    return None


def find_feed(response):
    """Find the source's feed. Returns (feed_url, parsed_feed, how_it_was_found) or (None, None, None)."""
    # 1. The URL itself is already a feed
    parsed = parse_feed(response)
    if parsed:
        return response.url, parsed, "the URL itself is a feed"

    # 2. The page announces its feed in the HTML (<link rel="alternate" type="application/rss+xml">)
    soup = BeautifulSoup(response.text, "html.parser")
    for link in soup.find_all("link", href=True):
        rel = [r.lower() for r in link.get("rel", [])]
        if "alternate" in rel and link.get("type", "").lower() in FEED_TYPES:
            feed_url = urljoin(response.url, link["href"])
            candidate, _ = fetch(feed_url, timeout=PROBE_TIMEOUT)
            parsed = parse_feed(candidate)
            if parsed:
                return candidate.url, parsed, "announced in the page's HTML"

    # 3. Try the usual feed addresses
    for path in COMMON_FEED_PATHS:
        feed_url = urljoin(response.url, path)
        candidate, _ = fetch(feed_url, timeout=PROBE_TIMEOUT)
        parsed = parse_feed(candidate)
        if parsed:
            return candidate.url, parsed, f"found at the common address {path}"

    # 4. Follow the site's "RSS" link to its RSS page, and look for feeds listed there
    #    (official bulletins like the BOE work this way: boe.es -> boe.es/rss/ -> the feeds)
    for rss_page_url in rss_links(soup, response.url)[:3]:
        page, _ = fetch(rss_page_url, timeout=PROBE_TIMEOUT)
        parsed = parse_feed(page)
        if parsed:
            return page.url, parsed, "linked from the page"
        if page is None or page.status_code != 200:
            continue
        page_soup = BeautifulSoup(page.text, "html.parser")
        for feed_url in rss_links(page_soup, page.url)[:8]:
            candidate, _ = fetch(feed_url, timeout=PROBE_TIMEOUT)
            parsed = parse_feed(candidate)
            if parsed:
                return candidate.url, parsed, f"listed on the site's RSS page ({page.url})"

    return None, None, None


def rss_links(soup, base_url):
    """Links on a page that look like they lead to feeds ("rss", "feed" or "atom" in the address or text)."""
    found = []
    for a in soup.find_all("a", href=True):
        href = a["href"].lower()
        text = a.get_text(strip=True).lower()
        if any(word in href for word in ("rss", "feed", "atom")) or text == "rss":
            full = urljoin(base_url, a["href"])
            if full.startswith("http") and full != base_url and full not in found:
                found.append(full)
    return found


def to_datetime(struct_time):
    """feedparser gives dates as UTC time tuples; turn them into datetimes."""
    return datetime.fromtimestamp(calendar.timegm(struct_time), tz=timezone.utc)


def analyse_feed(parsed):
    """Work out the numbers we report about a feed's items."""
    entries = parsed.entries
    count = len(entries)

    dates = []
    for e in entries:
        t = e.get("published_parsed") or e.get("updated_parsed")
        if t:
            dates.append(to_datetime(t))
    dates.sort()

    links = [e.get("link") for e in entries if e.get("link")]
    titles = [e.get("title") for e in entries if e.get("title")]

    # Typical time between two items, in hours
    gaps = [(b - a).total_seconds() / 3600 for a, b in zip(dates, dates[1:])]
    median_gap_hours = statistics.median(gaps) if gaps else None

    newest = dates[-1] if dates else None
    return {
        "count": count,
        "newest": newest,
        "oldest": dates[0] if dates else None,
        "age_days": (datetime.now(timezone.utc) - newest).days if newest else None,
        "median_gap_hours": median_gap_hours,
        "pct_date": 100 * len(dates) / count,
        "pct_title": 100 * len(titles) / count,
        "pct_link": 100 * len(links) / count,
        "duplicates": len(links) - len(set(links)),
    }


def describe_gap(hours):
    if hours < 1 / 60:  # most items share the same publish time (e.g. a daily bulletin like the BOE)
        return "in batches (many items published at the same time)"
    if hours < 1:
        return "several items per hour"
    if hours < 48:
        return f"about every {hours:.0f} hours"
    return f"about every {hours / 24:.0f} days"


# ---------- robots.txt ----------

def robots_allows(url):
    """Does the site's robots.txt allow collecting this URL?

    Checks the general rule (User-agent: *). Returns True, False,
    or None if robots.txt couldn't be read.
    """
    robots_url = urljoin(url, "/robots.txt")
    response, _ = fetch(robots_url, timeout=PROBE_TIMEOUT)
    if response is None:
        return None
    # The robots.txt standard (RFC 9309): a 4xx answer (404, 403...) means there are no
    # usable rules, so no restrictions. Anything else that isn't 200 (a 5xx server error,
    # 429 "too many requests") is reported as unknown, to check manually.
    if 400 <= response.status_code < 500 and response.status_code != 429:
        return True
    if response.status_code != 200:
        return None

    parser = RobotFileParser()
    parser.parse(response.text.splitlines())
    return parser.can_fetch("*", url)


# ---------- Verdict ----------

def decide_verdict(r):
    """Turn all the checks into one verdict. Returns (verdict, colour, reason)."""
    if r["error"]:
        return "Unusable", "red", f"The site can't be reached. {r['error']}"
    if r["status_code"] in (401, 403):
        return ("Blocked: needs permission or another route", "red",
                f"The site is up but refuses automated requests ({r['status_code']} {r['status_reason']}). "
                "Many sites block tools like this one: ask the site for access, or if it has a feed, "
                "paste the feed URL here.")
    if r["status_code"] != 200:
        return "Unusable", "red", f"The server answers {r['status_code']} instead of the page."

    if r["feed_url"]:
        age = r["feed"]["age_days"]
        if age is not None and age > STALE_DAYS:
            return "Unusable", "red", f"Its feed hasn't published anything in {age} days."
        if r["feed_allowed"] is False:
            return ("Blocked: needs permission or another route", "red",
                    "There is a feed, but robots.txt doesn't allow collecting it.")
        reason = "It has a working, up-to-date feed."
        if r["feed_allowed"] is None:
            reason += " robots.txt couldn't be read, so check the site's terms before collecting."
        if r["page_allowed"] is False:
            reason += " The page itself is blocked by robots.txt, so collect through the feed only."
        return "RSS-ready", "green", reason

    if r["page_allowed"] is False:
        return ("Blocked: needs permission or another route", "red",
                "No feed was found, and robots.txt doesn't allow collecting this page.")
    reason = ("No feed was found automatically, so collecting it would need a scraper. "
              "Check the site for an RSS page first: if it has one, paste the feed URL here.")
    if r["page_allowed"] is None:
        reason += " robots.txt couldn't be read, so check the site's terms too."
    return "Needs a scraper", "amber", reason


# ---------- Register ----------

def yes_no(value):
    return {True: "yes", False: "no", None: "unknown"}[value]


def register_row(r):
    """Flatten one check's results into one row of the register (and of the CSV)."""
    feed = r["feed"] or {}
    gap = feed.get("median_gap_hours")
    return {
        "Checked (UTC)": r["checked_at"].strftime("%Y-%m-%d %H:%M"),
        "URL": r["input_url"],
        "Verdict": r["verdict"],
        "Reason": r["verdict_reason"],
        "Status code": r["status_code"],
        "HTTPS": yes_no(r["https"]),
        "Response time (s)": round(r["seconds"], 2) if r["seconds"] is not None else None,
        "Language": r["feed_language"] or r["page_language"],
        "Feed URL": r["feed_url"],
        "Items in feed": feed.get("count"),
        "Newest item": feed["newest"].strftime("%Y-%m-%d") if feed.get("newest") else None,
        "Days since newest item": feed.get("age_days"),
        "Update frequency": describe_gap(gap) if gap is not None else None,
        "Duplicates": feed.get("duplicates"),
        "robots.txt: page": yes_no(r["page_allowed"]),
        "robots.txt: feed": yes_no(r["feed_allowed"]) if r["feed_url"] else None,
    }


# ---------- Everything together ----------

def check_source(url):
    """Run every check on one URL and return the results as a dictionary."""
    url = url.strip()
    r = {
        "input_url": url,
        "checked_at": datetime.now(timezone.utc),
        "error": None,
        "final_url": None,
        "status_code": None,
        "status_reason": None,
        "seconds": None,
        "https": None,
        "content_type": None,
        "page_language": None,
        "page_allowed": None,
        "feed_url": None,
        "feed_found_how": None,
        "feed_language": None,
        "feed": None,
        "feed_allowed": None,
    }

    response, error = check_url(url)
    if response is None:
        r["error"] = error
    else:
        r["final_url"] = response.url
        r["status_code"] = response.status_code
        r["status_reason"] = response.reason
        r["seconds"] = response.elapsed.total_seconds()
        r["https"] = response.url.startswith("https://")
        r["content_type"] = response.headers.get("Content-Type", "unknown")
        if response.status_code == 200:  # an error page's language says nothing about the source
            r["page_language"] = page_language(response)
        r["page_allowed"] = robots_allows(response.url)

        if response.status_code == 200:
            feed_url, parsed, how = find_feed(response)
            if parsed:
                r["feed_url"] = feed_url
                r["feed_found_how"] = how
                r["feed_language"] = parsed.feed.get("language")
                r["feed"] = analyse_feed(parsed)
                r["feed_allowed"] = robots_allows(feed_url)

    r["verdict"], r["verdict_colour"], r["verdict_reason"] = decide_verdict(r)
    return r