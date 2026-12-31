import requests
import streamlit as st

USER_AGENT = "CodaraSourceChecker/0.1"
TIMEOUT = 10  # seconds before we give up on a site


def fetch(url):
    """Download the URL. Returns (response, error_message); one of them is None."""
    try:
        response = requests.get(url, timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
        return response, None
    except requests.exceptions.Timeout:
        return None, f"The site didn't respond within {TIMEOUT} seconds."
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
    response, error = check_url(url)

    if response is None:
        show("red", f"Unreachable. {error}")
        st.stop()

    seconds = response.elapsed.total_seconds()
    content_type = response.headers.get("Content-Type", "unknown")

    col1, col2 = st.columns(2)
    col1.metric("Status code", response.status_code)
    col2.metric("Response time", f"{seconds:.2f} s")

    # 1. Reachable
    if response.status_code == 200:
        show("green", "Reachable: the page loaded correctly (200 OK).")
    else:
        show("red", f"Not usable as is: the server answered {response.status_code} ({response.reason}).")

    # 2. HTTPS, checked on the final URL after redirects
    if response.url.startswith("https://"):
        show("green", "Secure: served over HTTPS.")
    else:
        show("amber", "Not secure: served over plain HTTP.")

    # 3. Speed
    if seconds < 1:
        show("green", f"Fast: responded in {seconds:.2f} s.")
    elif seconds <= 3:
        show("amber", f"Slow: responded in {seconds:.2f} s.")
    else:
        show("red", f"Very slow: responded in {seconds:.2f} s.")

    # 4. Content type (feed detection comes in step 3)
    if "xml" in content_type or "rss" in content_type or "atom" in content_type:
        st.info(f"Content: looks like a feed ({content_type}).")
    else:
        st.info(f"Content: {content_type}")

    if response.url != url:
        st.caption(f"Final URL after redirects: {response.url}")