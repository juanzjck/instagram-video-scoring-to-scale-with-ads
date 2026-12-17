# Instagram ad checker

Find out whether Instagram posts, especially Collabs and "Paid partnership" posts, were also run as ads.

- **`links` mode**: give it post or reel links and it tells you which ones were run as ads.
- **`brand` mode**: give it a brand's username. It finds the brand's collaborations (Collab posts, Paid-partnership posts and, optionally, creators' posts that tag the brand) and checks each one.

Everything it uses is free: [Instaloader](https://instaloader.github.io/) for post data and Meta's official [Ad Library API](https://www.facebook.com/ads/library/api/) for ads.

## What it can and can't see

Instagram posts don't publicly show whether they were boosted. The script reads each post's owner, collaborators, caption and date, then looks for an ad with the same text in Meta's Ad Library.

| Ad shown in… | Found automatically? |
|---|---|
| The EU, running now or in roughly the past year | ✅ Yes, through the API |
| Anywhere, about politics or social issues | ✅ Yes |
| Only outside the EU (US, LatAm, etc.), **running now** | ⚠️ Not through the API. Every row gets **"Active ads" links** that open the Ad Library website already searched; one click shows it |
| Only outside the EU, **already ended** | ❌ Meta doesn't publish these anywhere |

So **"NO AD IN EU ARCHIVE" doesn't mean "never an ad"**. For posts aimed at the US, use the links in the HTML report.

## Setup (one time)

### 1. Install

```bash
cd Instagram_tools
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

### 2. Instagram session (strongly recommended)

Instagram blocks most requests that aren't logged in. Log in once with Instaloader. It asks for your password **in your own terminal** and saves a session file:

```bash
instaloader --login YOUR_IG_USERNAME
```

Then put `IG_USER=YOUR_IG_USERNAME` in `.env` (or pass `--ig-user`).

> Automated reading can get an account rate-limited or flagged by Instagram. Use a secondary account rather than your main or business account, and keep the default `--delay`.

### 3. Meta Ad Library API token (optional but needed for automatic ad matching)

Without a token, the script still lists collaborators and Paid-partnership tags and gives you the manual-check links. With one, it also searches the EU ad archive.

1. Confirm your identity with Meta at <https://www.facebook.com/ID> (it can take a day or two).
2. Go to <https://www.facebook.com/ads/library/api/>, click **Get started** and accept the terms.
3. At <https://developers.facebook.com/apps> create an app (any type, such as "Other" → "Business").
4. In the [Graph API Explorer](https://developers.facebook.com/tools/explorer/), select your app and click **Generate Access Token** (add the `ads_read` permission if asked).
5. That token lasts about 1–2 hours. To get one that lasts about 60 days, paste it into the [Access Token Debugger](https://developers.facebook.com/tools/debug/accesstoken/) and click **Extend Access Token**.
6. Put it in `.env`: `META_AD_LIBRARY_TOKEN=...`

## Use

```bash
# a list of links (txt or csv, one per line or in any column)
python ig_ad_checker.py links links.txt

# links directly
python ig_ad_checker.py links https://www.instagram.com/p/ABC123xyz/ https://www.instagram.com/reel/XYZ987abc/

# a brand's collaborations: last 60 posts + creator posts that tag the brand
python ig_ad_checker.py brand glossier --max-posts 60 --tagged

# only since a date, custom output file
python ig_ad_checker.py brand glossier --since 2026-06-01 --out results/glossier.csv
```

Each run writes a **CSV** and an **HTML report** (same name, open it in a browser for clickable links) to `results/`.

Useful options: `--delay 8` (slower, fewer blocks), `--threshold 0.5` (looser text matching), `--all-posts` (brand mode: check every post, not only collabs), `--all-placements` (also match ads that didn't run on Instagram), `--countries FR,DE,ES` (narrow the EU search). Run `python ig_ad_checker.py links -h` for all options.

## Reading the results

| `ad_status` | Meaning |
|---|---|
| **AD FOUND** | An ad in Meta's archive has text matching the caption (score ≥ 0.6). `ad_page`, dates, platforms, EU reach and who paid are filled in, plus a link to the ad. |
| **POSSIBLE AD - verify** | A weaker match (score 0.4–0.6). Open `ad_library_link` to compare. |
| **NO AD IN EU ARCHIVE** | Nothing matching in the EU or political archive. Check the "Active ads" links for ads running now elsewhere. |
| **NOT CHECKED (no Meta token)** | No token, so only post info and links. |
| **ERROR** | Instagram blocked the request, the post wasn't found, or the API failed. The `notes` column says which. |

Other columns: `collaborators` (Collab co-authors), `paid_partnership_with` (the "Paid partnership with…" label), `relation` (brand mode: Collab, paid partnership, or creator post tagging the brand).

## Troubleshooting

- **"Please wait a few minutes" / 401 / login required**: use `--ig-user`, raise `--delay`, or wait an hour before trying again.
- **"Meta token is invalid or expired"**: generate a new token (step 3).
- **"Meta refused access"**: identity confirmation isn't finished, or the Ad Library API terms weren't accepted.
- **A post you know was boosted shows no ad**: it probably ran only outside the EU. Open its "Active ads" links while the ad is running.
