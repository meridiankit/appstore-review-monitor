# App Store Reviews Scraper & New-Review Monitor

Get Apple App Store reviews for any app, in any country store: star rating, title, full text, app version, author and date. Run it once for a research export, or schedule it to receive **only reviews you have not seen before**.

## Who uses it

- **Product and support teams** catching 1★ and 2★ reviews right after a release.
- **Growth and ASO teams** tracking what users say about their own app and their competitors in each market.
- **Agencies and analysts** pulling review datasets for many apps and countries in one run.

## How to use it

1. Paste one or more apps. Any of these work:
   - `https://apps.apple.com/us/app/whatsapp-messenger/id310633997`
   - `310633997`
   - `id310633997`
2. Choose the country stores, for example `us`, `gb`, `de`, `in`. Each store has its own reviews, so an app with thousands of reviews in the US may have very few in Germany.
3. Optional: filter to certain star ratings, such as only 1★ and 2★.
4. Run it. Reviews appear in the **Output** tab and can be downloaded as JSON, CSV, Excel, or sent through an integration.

## Monitor new reviews on a schedule

1. Set **Which reviews to return** to **Only new since the last run**.
2. Give the monitor a name, for example `competitors-weekly`.
3. Create a schedule for this Actor with the same input.

Each run then returns only reviews that appeared since the last run with that monitor name. Different monitor names keep separate memory, so one Actor can track several watchlists.

If a run stops at your maximum charge, the reviews it could not save are **not** marked as seen. They arrive in the next run, and nothing is lost.

## Output

One row per review:

```json
{
  "appId": "310633997",
  "appName": "WhatsApp",
  "appUrl": "https://apps.apple.com/gb/app/whatsapp/id310633997?uo=4",
  "country": "gb",
  "reviewId": "14856782412",
  "rating": 1,
  "title": "Keep shutting down",
  "text": "While using app it's keep shutting down, can't answer the call either",
  "version": "26.46.74",
  "author": "Patel's@07",
  "authorUrl": "https://itunes.apple.com/gb/reviews/id1058588740",
  "date": "2026-12-01T05:49:02+00:00",
  "voteSum": 0,
  "voteCount": 0,
  "change": "new",
  "sourceUrl": "https://itunes.apple.com/gb/rss/customerreviews/page=1/id=310633997/sortby=mostrecent/json",
  "fetchedAt": "2026-12-02T16:19:56+00:00",
  "externalId": "14856782412"
}
```

Dates are in UTC. `change` is `new` the first time a monitor sees a review and `unchanged` after that.

## Run summary

Every run also saves a `SUMMARY` record in the run's key-value store, with one entry per app and country:

| Status | Meaning |
| --- | --- |
| `ok` | Reviews were read normally. |
| `app_not_found` | Apple does not sell this app in that country, or the id is wrong. |
| `country_not_available` | The country code is not an App Store country. |
| `partial` | Apple stopped responding partway through. You got the reviews read so far. |
| `failed` | Nothing could be read for this app and country. |
| `budget_reached` | The run hit your maximum charge. Unsaved reviews come in the next run. |
| `skipped` | Not read because the maximum charge was already reached. |

When nothing in a run could be read, the run is marked **Failed**, so scheduled monitors alert you instead of quietly returning nothing.

## Limits to know

- **Apple shows only the newest 500 reviews per app per country.** Older reviews cannot be fetched by any tool that uses Apple's public feed. When a star filter matches fewer reviews than you asked for, the summary says so.
- **Apple App Store only.** Google Play links are rejected with a clear message.
- Developer replies are not part of Apple's public feed.

## Pricing

You pay per review returned. A run that finds no matching reviews returns no rows and charges no review events. Set a maximum charge per run in the run options, and the Actor stops cleanly when it is reached.

## FAQ

**Why did I get fewer reviews than I asked for?**
Either the app has fewer reviews in that country, your star filter matched fewer reviews within Apple's newest 500, or in "Only new since the last run" mode there were fewer new reviews. The `SUMMARY` record explains each case.

**My link is from the UK store but I chose `us`.**
The run log warns you. Add `gb` to the countries to read the UK reviews.

**Do I need a proxy?**
Usually no. If you run very large batches and see `partial` results, turn on Apify Proxy in the input.
