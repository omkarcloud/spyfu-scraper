# 🚀 Spyfu Scraper

Spyfu Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Spyfu data for free.

## ✨ What Can I Get?

- 🌐 **SEO & PPC profiles of 152M+ domains** — organic keywords, monthly clicks, traffic value, ad budget, domain strength, competitors and top countries
- 🔑 **13.1B+ keywords with full metrics** — search volume, CPC (broad, phrase & exact), ranking difficulty, clicks, SERP results, advertisers and related keywords
- 📈 **18+ years of history** — monthly SEO & PPC stats back to 2006, keyword ranking history and the Google ads a domain ran, keyword by keyword
- 🔗 **Backlinks, keyword gaps & ad ideas** — 180K+ backlinks and 3.7M ranking keywords for nike.com alone, gaps between up to 5 rivals, and the keywords your competitors buy

## 🌐 Example: A Full Spyfu Domain

```json
{
  "domain": "nike.com",
  "link": "https://www.spyfu.com/overview/domain?query=nike.com",
  "country": "US",
  "currency": "USD",
  "website": "https://nike.com",
  "month": "2026-11",
  "domain_strength": 70,
  "organic": { "keywords": 3729000, "monthly_clicks": 6892000, "monthly_value": 8953000, "average_rank": 32.4, "newly_ranked_keywords": 1016233, "gained_ranks_keywords": 347157, "lost_ranks_keywords": 344762 },
  "paid": { "keywords": 83520, "monthly_clicks": 5019000, "monthly_budget": 1362000, "average_ad_rank": 1.6 },
  "first_month": "2006-06",
  "months_count": 246,
  "organic_competitors": [
    { "domain": "footlocker.com", "link": "https://www.spyfu.com/overview/domain?query=footlocker.com", "common_keywords": 23877, "overlap_score": 0.019991 },
    { "domain": "dickssportinggoods.com", "link": "https://www.spyfu.com/overview/domain?query=dickssportinggoods.com", "common_keywords": 34236, "overlap_score": 0.017093 }
  ],
  "paid_competitors": [
    { "domain": "dickssportinggoods.com", "link": "https://www.spyfu.com/overview/domain?query=dickssportinggoods.com", "common_keywords": 12096, "overlap_score": 0.004896 },
    { "domain": "stockx.com", "link": "https://www.spyfu.com/overview/domain?query=stockx.com", "common_keywords": 7129, "overlap_score": 0.003997 }
  ],
  "countries": [
    { "country": "US", "organic_keywords": 3729000, "is_primary": true },
    { "country": "UK", "organic_keywords": 1197000, "is_primary": false }
  ]
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Spyfu Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/spyfu-scraper
cd spyfu-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

Spyfu answers your own connection, so no proxy is needed.

Want your calls to leave through another IP? Set `SPYFU_PROXY=http://user:pass@host:port` and keep going.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/domains/overview?domain=nike.com"
```

```json
{
  "domain": "nike.com",
  "link": "https://www.spyfu.com/overview/domain?query=nike.com",
  "country": "US",
  "currency": "USD",
  "website": "https://nike.com",
  "month": "2026-11",
  "domain_strength": 70,
  "organic": { "keywords": 3729000, "monthly_clicks": 6892000, "monthly_value": 8953000, "average_rank": 32.4 },
  "paid": { "keywords": 83520, "monthly_clicks": 5019000, "monthly_budget": 1362000, "average_ad_rank": 1.6 },
  "first_month": "2006-06",
  "months_count": 246,
  "organic_competitors": [
    { "domain": "footlocker.com", "link": "https://www.spyfu.com/overview/domain?query=footlocker.com", "common_keywords": 23877, "overlap_score": 0.019991 }
  ],
  "paid_competitors": [
    { "domain": "dickssportinggoods.com", "link": "https://www.spyfu.com/overview/domain?query=dickssportinggoods.com", "common_keywords": 12096, "overlap_score": 0.004896 }
  ],
  "countries": [
    { "country": "US", "organic_keywords": 3729000, "is_primary": true }
  ]
}
```

All 22 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

22 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Domain Overview | `/domains/overview` | A domain's full SEO and PPC picture (contacts: hosted API only) |
| Domain Suggestions / Search Domains | `/domains/suggestions`, `/domains/search` | Any domain Spyfu tracks, from a few letters or its name |
| Domain Organic Keywords | `/domains/organic-keywords` | The keywords a domain ranks for: 9 lists, 12 sorts, rich filters |
| Domain Paid Keywords | `/domains/paid-keywords` | The keywords a domain buys Google Ads on, with costs |
| Domain Competitors | `/domains/competitors` | Top organic and paid rivals plus the biggest advertisers |
| Domain Backlinks | `/domains/backlinks` | Pages linking to a domain, filtered by kind, word or target |
| Domain Ads | `/domains/ads` | The Google ads a domain ran, keyword by keyword |
| Domain Ranking History / Domain History | `/domains/ranking-history`, `/domains/history` | Keyword ranks month by month, and every month since 2006 |
| Domain Top Keywords | `/domains/top-keywords` | 11 ready-made lists: most valuable, new, gained and lost keywords |
| Domain Keyword Gap | `/domains/keyword-gap` | The keywords up to 5 rivals share, or the ones you miss |
| Domain Ad Recommendations | `/domains/ad-recommendations` | Keywords your competitors buy ads on, 1,000 per page |
| Bulk Domains | `/domains/bulk` | The latest numbers of up to 100 domains in one call |
| Keyword Overview / Keyword Suggestions | `/keywords/overview`, `/keywords/suggestions` | Volume, CPC, difficulty and clicks of any keyword, plus ideas |
| Related Keywords | `/keywords/related` | Similar keywords, questions and buying-intent keywords, filtered your way |
| Keyword SERP / Keyword Ads | `/keywords/serp`, `/keywords/ads` | The organic results and the Google ads of any keyword |
| Keyword Ranking History | `/keywords/ranking-history` | How the top 10 domains ranked on a keyword, month by month |
| Keyword Backlinks | `/keywords/backlinks` | The backlinks of the pages ranking for a keyword |
| Bulk Keywords | `/keywords/bulk` | Volume, CPC and difficulty of up to 100 keywords at once |

## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/spyfu-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=spyfu-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/spyfu-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=spyfu-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://spyfu-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/domains/overview",
    params={"domain": "nike.com"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Spyfu Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/spyfu-scraper-github-whatsapp)

[![Ask Us by Email about Spyfu Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Spyfu%20Scraper%20API&body=I%20need%20help%20using%20the%20Spyfu%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/spyfu-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/spyfu-scraper)
