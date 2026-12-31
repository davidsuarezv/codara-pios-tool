"""Source Checker: the page. All the checking happens in checks.py."""
import streamlit as st

from checks import STALE_DAYS, check_source, describe_gap


@st.cache_data(ttl=600, show_spinner=False)
def run_checks(url):
    """Run the checks, remembering results for 10 minutes so the page doesn't re-check on every click."""
    return check_source(url)


def show(colour, text):
    """Show one check as green, amber or red."""
    if colour == "green":
        st.success(text)
    elif colour == "amber":
        st.warning(text)
    else:
        st.error(text)


def show_robots(allowed, what):
    if allowed is True:
        show("green", f"robots.txt allows collecting the {what}.")
    elif allowed is False:
        show("red", f"robots.txt does not allow collecting the {what}.")
    else:
        show("amber", f"robots.txt couldn't be read for the {what}. Check the site's terms manually.")


st.title("Source Checker")
st.write("Paste a public source's URL (a homepage, section page or feed) to check whether it can be collected reliably")
url = st.text_input("URL")

if url:
    with st.spinner("Checking the source..."):
        r = run_checks(url)

    # ----- Verdict first -----
    st.subheader(f"Verdict: {r['verdict']}")
    show(r["verdict_colour"], r["verdict_reason"])

    if r["error"]:
        st.stop()

    # ----- Basic checks -----
    st.subheader("Basic checks")
    col1, col2 = st.columns(2)
    col1.metric("Status code", r["status_code"])
    col2.metric("Response time", f"{r['seconds']:.2f} s")

    if r["status_code"] == 200:
        show("green", "Reachable: the page loaded correctly (200 OK).")
    else:
        show("red", f"Not usable as is: the server answered {r['status_code']} ({r['status_reason']}).")

    if r["https"]:
        show("green", "Secure: served over HTTPS.")
    else:
        show("amber", "Not secure: served over plain HTTP.")

    if r["seconds"] < 1:
        show("green", f"Fast: responded in {r['seconds']:.2f} s.")
    elif r["seconds"] <= 3:
        show("amber", f"Slow: responded in {r['seconds']:.2f} s.")
    else:
        show("red", f"Very slow: responded in {r['seconds']:.2f} s.")

    st.info(f"Content type: {r['content_type']}")
    if "xml" not in r["content_type"]:
        st.info(f"Page language: {r['page_language'] or 'not declared'}")
    if r["final_url"].rstrip("/") != r["input_url"].rstrip("/"):
        st.caption(f"Final URL after redirects: {r['final_url']}")

    # ----- Collection rules -----
    st.subheader("Collection rules")
    show_robots(r["page_allowed"], "page")
    if r["feed_url"]:
        show_robots(r["feed_allowed"], "feed")

    # ----- Feed -----
    st.subheader("Feed")
    if not r["feed_url"]:
        show("amber", "No feed found automatically. Check the site for an RSS page; "
                      "if it has one, paste the feed URL here to analyse it.")
        st.stop()

    feed = r["feed"]
    show("green", f"Feed found ({r['feed_found_how']}): {r['feed_url']}")
    if r["feed_language"]:
        st.info(f"Feed language: {r['feed_language']}")

    col1, col2, col3 = st.columns(3)
    col1.metric("Items in feed", feed["count"])
    col2.metric("Newest item", feed["newest"].strftime("%d %b %Y") if feed["newest"] else "no dates")
    col3.metric("Oldest item", feed["oldest"].strftime("%d %b %Y") if feed["oldest"] else "no dates")

    # Freshness: how old is the newest item?
    age = feed["age_days"]
    if age is None:
        show("red", "Items have no dates, so freshness can't be checked.")
    elif age == 0:
        show("green", "Up to date: newest item is from today.")
    elif age <= 7:
        show("green", f"Up to date: newest item is {age} day(s) old.")
    elif age <= STALE_DAYS:
        show("amber", f"Slowing down: newest item is {age} days old.")
    else:
        show("red", f"Stale: newest item is {age} days old.")

    if feed["median_gap_hours"] is not None:
        st.info(f"Update frequency: {describe_gap(feed['median_gap_hours'])}.")

    # Completeness: do items have a date, title and link?
    worst = min(feed["pct_date"], feed["pct_title"], feed["pct_link"])
    detail = (f"date {feed['pct_date']:.0f}%, title {feed['pct_title']:.0f}%, "
              f"link {feed['pct_link']:.0f}% of items")
    if worst >= 90:
        show("green", f"Complete items: {detail}.")
    elif worst >= 50:
        show("amber", f"Some items are missing fields: {detail}.")
    else:
        show("red", f"Many items are missing fields: {detail}.")

    if feed["duplicates"] == 0:
        show("green", "No duplicate items.")
    else:
        show("amber", f"{feed['duplicates']} duplicate item(s) (same link appears more than once).")
