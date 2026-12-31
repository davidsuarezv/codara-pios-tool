import calendar
import statistics
from datetime import datetime, timezone
from urllib.parse import urljoin

import feedparser
import requests
import streamlit as st
from bs4 import BeautifulSoup

USER_AGENT = "CodaraSourceChecker/0.1"
TIMEOUT = 10  # seconds before we give up on a site
PROBE_TIMEOUT = 5  # shorter timeout when guessing feed addresses
COMMON_FEED_PATHS = ["/feed", "/rss", "/rss.xml", "/feed.xml", "/atom.xml", "/index.xml", "/feed/rss"]
FEED_TYPES = ["application/rss+xml", "application/atom+xml", "application/xml", "text/xml"]


# ---------- Step 2: fetch the URL ----------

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
    url = url.strip()
    if url.startswith(("http://", "https://")):
        return fetch(url)

    response, error = fetch("https://" + url)
    if response is None:
        response, error = fetch("http://" + url)
    return response, error


# ---------- Step 3: find and analyse the feed ----------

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

    return None, None, None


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

    return {
        "count": count,
        "newest": dates[-1] if dates else None,
        "oldest": dates[0] if dates else None,
        "median_gap_hours": median_gap_hours,
        "pct_date": 100 * len(dates) / count,
        "pct_title": 100 * len(titles) / count,
        "pct_link": 100 * len(links) / count,
        "duplicates": len(links) - len(set(links)),
    }


def describe_gap(hours):
    if hours < 1:
        return "several items per hour"
    if hours < 48:
        return f"about every {hours:.0f} hours"
    return f"about every {hours / 24:.0f} days"


def page_language(response):
    """Read the language the page declares in <html lang="...">."""
    if "xml" in response.headers.get("Content-Type", ""):
        return None  # a feed, not a web page; its language is read from the feed instead
    soup = BeautifulSoup(response.text, "html.parser")
    html = soup.find("html")
    if html and html.get("lang"):
        return html["lang"]
    return None


# ---------- Display ----------

def show(level, text):
    """Show one check as green, amber or red."""
    if level == "green":
        st.success(text)
    elif level == "amber":
        st.warning(text)
    else:
        st.error(text)


st.title("Source Checker")
st.write("Paste a public source's URL to check whether it can be collected reliably")
url = st.text_input("URL")

if url:
    with st.spinner("Checking the source..."):
        response, error = check_url(url)

    if response is None:
        show("red", f"Unreachable. {error}")
        st.stop()

    # ----- Basic checks -----
    st.subheader("Basic checks")
    seconds = response.elapsed.total_seconds()
    content_type = response.headers.get("Content-Type", "unknown")

    col1, col2 = st.columns(2)
    col1.metric("Status code", response.status_code)
    col2.metric("Response time", f"{seconds:.2f} s")

    # Reachable
    if response.status_code == 200:
        show("green", "Reachable: the page loaded correctly (200 OK).")
    else:
        show("red", f"Not usable as is: the server answered {response.status_code} ({response.reason}).")

    # HTTPS, checked on the final URL after redirects
    if response.url.startswith("https://"):
        show("green", "Secure: served over HTTPS.")
    else:
        show("amber", "Not secure: served over plain HTTP.")

    # Speed
    if seconds < 1:
        show("green", f"Fast: responded in {seconds:.2f} s.")
    elif seconds <= 3:
        show("amber", f"Slow: responded in {seconds:.2f} s.")
    else:
        show("red", f"Very slow: responded in {seconds:.2f} s.")

    st.info(f"Content type: {content_type}")
    if "xml" not in content_type:
        language = page_language(response)
        st.info(f"Page language: {language}" if language else "Page language: not declared")

    if response.url != url:
        st.caption(f"Final URL after redirects: {response.url}")

    # ----- Feed -----
    st.subheader("Feed")
    with st.spinner("Looking for a feed..."):
        feed_url, parsed, how = find_feed(response)

    if parsed is None:
        show("amber", "No RSS/Atom feed found. Collecting this source would need a scraper.")
        st.stop()

    show("green", f"Feed found ({how}): {feed_url}")
    stats = analyse_feed(parsed)
    if parsed.feed.get("language"):
        st.info(f"Feed language: {parsed.feed.language}")

    col1, col2, col3 = st.columns(3)
    col1.metric("Items in feed", stats["count"])
    col2.metric("Newest item", stats["newest"].strftime("%d %b %Y") if stats["newest"] else "no dates")
    col3.metric("Oldest item", stats["oldest"].strftime("%d %b %Y") if stats["oldest"] else "no dates")

    # Freshness: how old is the newest item?
    if stats["newest"]:
        age_days = (datetime.now(timezone.utc) - stats["newest"]).days
        if age_days == 0:
            show("green", "Up to date: newest item is from today.")
        elif age_days <= 7:
            show("green", f"Up to date: newest item is {age_days} day(s) old.")
        elif age_days <= 30:
            show("amber", f"Slowing down: newest item is {age_days} days old.")
        else:
            show("red", f"Stale: newest item is {age_days} days old.")
    else:
        show("red", "Items have no dates, so freshness can't be checked.")

    # Update frequency
    if stats["median_gap_hours"] is not None:
        st.info(f"Update frequency: {describe_gap(stats['median_gap_hours'])}.")

    # Completeness: do items have a date, title and link?
    worst = min(stats["pct_date"], stats["pct_title"], stats["pct_link"])
    detail = (f"date {stats['pct_date']:.0f}%, title {stats['pct_title']:.0f}%, "
              f"link {stats['pct_link']:.0f}% of items")
    if worst >= 90:
        show("green", f"Complete items: {detail}.")
    elif worst >= 50:
        show("amber", f"Some items are missing fields: {detail}.")
    else:
        show("red", f"Many items are missing fields: {detail}.")

    # Duplicates
    if stats["duplicates"] == 0:
        show("green", "No duplicate items.")
    else:
        show("amber", f"{stats['duplicates']} duplicate item(s) (same link appears more than once).")
