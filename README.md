# 📊 Google Maps Popular Times Visualizer

A single-page web app: paste a Google Maps URL (or a place name) and see a rich
visualization of when a place is busy — a weekly heatmap, an hourly bar chart
with labeled peaks, a "best time to visit" card, and day-by-day comparison.

No API key required. All data comes from scraping the public Google Maps page.

## Architecture

```
backend/   FastAPI server that scrapes & parses popular-times data → JSON
frontend/  Plain HTML/CSS/JS single-page app (no build step)
```

The FastAPI server also serves the frontend, so the whole thing runs from one
origin (no CORS headaches), though CORS is enabled too for separate dev servers.

## Quick start

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Then open <http://127.0.0.1:8000>.

Click **Try demo** to load a realistic sample dataset (no network needed), or
paste a real Maps link / place name and hit **Visualize**.

## API

| Endpoint | Description |
|---|---|
| `GET /api/popular-times?url=<maps url or place name>` | Scrape & return structured popular-times JSON |
| `GET /api/popular-times?demo=true` | Return realistic sample data (no scraping) |
| `GET /api/demo` | Same sample data |
| `GET /api/health` | Health check |

### Response shape

```json
{
  "name": "Blue Bottle Coffee",
  "url": "https://www.google.com/maps/place/...",
  "days": ["Monday", ..., "Sunday"],
  "popular_times": [[0,0,...,55,78,...], ...]   // 7 x 24, Monday-first, 0-100
}
```

`popular_times[d][h]` is the busyness percentage (0–100) for day `d`
(0 = Monday) at hour `h` (0–23). `0` typically means closed / no data.

### Errors

| Status | Meaning |
|---|---|
| `400` | Empty query |
| `404` | Place has no popular-times data |
| `429` | Google is rate limiting / served a consent or captcha wall |
| `502` | Couldn't reach Google or it returned an error |

## How the scraping works

Google embeds the popular-times histogram in a large JavaScript blob in the page
HTML (historically `window.APP_INITIALIZATION_STATE`), and **changes the exact
index path of that data fairly often**. To stay robust, `scraper.py` does *not*
hard-code a path like `data[6][84][0]`. Instead it:

1. Fetches the page with browser-like headers + a consent cookie (and `hl=en`,
   `gl=us` so labels are predictable).
2. Extracts every parseable JSON structure from the page, including JSON nested
   inside `)]}'`-prefixed strings that Google stores within the main blob.
3. **Pattern-matches on the *shape* of the data**, recursively searching for a
   list of up to 7 "days", where each day looks like
   `[day_number, [[hour, busyness_pct, ...], ...], ...]` — i.e. a day index
   followed by a list of hour entries `(hour 0–23, percent 0–100)`.
4. Picks the richest match and normalizes Google's Sunday-first day numbering
   into a Monday-first `7×24` matrix.

Because step 3 keys off the data's structure rather than its location, the
scraper keeps working when Google reshuffles the surrounding arrays.

### If scraping ever stops finding data

Google may have changed the encoding. To debug, dump the raw HTML and look for
**arrays of ~24 number-pairs repeated 7 times**:

```python
from scraper import fetch_html
_, html = fetch_html("your place name")
open("/tmp/maps.html", "w").write(html)   # then grep for the day/hour arrays
```

> Note: Google aggressively rate-limits and may serve a consent/captcha wall to
> datacenter IPs, returning `403`/`429`. The **Try demo** button and `demo=true`
> let you exercise the full visualization regardless.

## Visualization features

- **Weekly heatmap** — days × hours grid, color intensity = busyness, hover for details.
- **Hourly bar chart** — for the selected day (defaults to today), peaks highlighted.
- **Best time to visit** — least-busy open hour in the next 12 hours.
- **Day-by-day comparison** — tab between days; today is marked.
- **Labeled peaks** — "Morning rush", "Lunch rush", "Evening peak", etc., from
  timing heuristics applied to detected local maxima.
