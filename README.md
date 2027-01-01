# Source Checker

Paste the URL of a public source (a news site, an official bulletin, a council website or a feed) and get a report on whether it can be collected reliably. Every source you check goes into a register you can download as a CSV.

**Live:** https://david-suarez-pios.codara.cloud

## Why

A data team that monitors press and official publications has to vet every new source before adding it to collection: is it online, does it have a feed, is the feed up to date and complete, and does the site allow collecting it? This is done again for each new client's list of sources. The Source Checker does the first pass in a few seconds and keeps a record of the results.

## How to use it

1. Paste a URL (a homepage, a section page or a feed URL) and press Enter.
2. Read the verdict at the top, then the checks underneath.
3. Add notes if needed (terms of use, who to ask for access).
4. Check more sources, then download the register as a CSV.

The register lives in your browser session and clears when you refresh the page, so download it to keep it.

## What it checks

- **Basics:** the page loads (status code), HTTPS, response time, content type, page language
- **Collection rules:** whether the site's robots.txt allows collecting the page and the feed
- **Feed:** looks for an RSS/Atom feed in four ways: the URL is itself a feed, the page announces one in its HTML, common addresses (`/feed`, `/rss`...), or the site's own RSS page (how the BOE lists its feeds)
- **Feed quality:** number of items, newest and oldest item, how often it publishes, % of items with a date, title and link, duplicates

## Verdicts

| Verdict | Meaning |
|---|---|
| RSS-ready | Working, up-to-date feed that robots.txt allows collecting |
| Needs a scraper | The page works but no feed was found |
| Blocked: needs permission or another route | robots.txt disallows it, or the site refuses automated requests (401/403) |
| Unusable | Unreachable, a server error, or the feed hasn't published in over 30 days |

## Tested on real sources (1 Jan 2027, from the live deploy)

| Source | Verdict | Note |
|---|---|---|
| elpais.com | RSS-ready | Feed on feeds.elpais.com, 142 items, several per hour |
| boe.es | RSS-ready | Feed found through boe.es/rss/, daily bulletin published in one batch |
| europapress.es | Blocked | Answers 403 to automated requests |
| madrid.es | Blocked | Answers 403 to automated requests |
| periodico.morelos.gob.mx | Unusable | No answer within 10 seconds |
| a non-existent domain | Unusable | Can't connect |

El País also showed why the verdict matters: after several checks in a row its homepage started answering 403, while its feed kept working. The tool reports that as Blocked and points to the feed.

## Design choices

- The tool identifies itself honestly (`CodaraSourceChecker/0.1`) and doesn't imitate a browser to get past blocks.
- robots.txt follows the standard (RFC 9309): a 4xx answer means no rules, so collecting is allowed; a 5xx or 429 is reported as unknown, to check manually.
- Results are cached for 10 minutes so the page doesn't re-check a site on every click.
- No login, no scheduling, no scraping, no AI: it does one job.

## Run it locally

```
python -m venv .venv
.venv\Scripts\activate        # Windows; on Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Code

- `checks.py`: all the checks; `check_source(url)` returns one dictionary of results
- `app.py`: the page (report, notes, register and CSV download)
- `Dockerfile`: python:3.12-slim, Streamlit on port 8501

## Deploying on Codara Cloud

Set the container port to 8501. On the Starter plan (0.5 vCPU in total), set each copy to 250m CPU / 512Mi and max copies to 1. A rollout runs the old and new copies side by side, and with one copy using all 0.5 vCPU the new one could never start.
