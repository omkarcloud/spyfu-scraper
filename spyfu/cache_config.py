"""Cache TTL per /spyfu/* endpoint (cache.py, keyed on the validated
params). SpyFu rebuilds its numbers once a month (the page state said
"lastUpdated": "2026-12-02" on 2026-12-05) and its lists come from that
same monthly build, so a day of caching never serves a stale number and a
repeated call costs the site nothing.
"""
from datetime import timedelta

# One row per (domain, country): every month of the domain. domains/overview
# and domains/history slice it, and the list endpoints ask it whether a
# domain without rows is one the site does not know.
STATS_CACHE = timedelta(hours=24)
# The overview adds competitors, countries and keyword movement: monthly too.
OVERVIEW_CACHE = timedelta(hours=24)
# The latest month of up to 100 domains.
BULK_DOMAINS_CACHE = timedelta(hours=24)
# Keyword lists of a domain (top lists, organic, paid, gap): monthly build.
KEYWORD_LIST_CACHE = timedelta(hours=24)
# Competitor lists move with the monthly build.
COMPETITORS_CACHE = timedelta(hours=24)
# Backlinks are found by the same monthly crawl.
BACKLINKS_CACHE = timedelta(hours=24)
# Ad history gains one month per month.
ADS_CACHE = timedelta(hours=24)
# Ranking history: a month is added once a month.
RANKING_HISTORY_CACHE = timedelta(hours=24)
# Ad recommendations are computed from the monthly paid lists.
RECOMMENDATIONS_CACHE = timedelta(hours=24)
# Domain name search and the two suggestion lists: names change slowly.
SEARCH_CACHE = timedelta(hours=24)
# One row per (keyword, country): its stats and the id the SERP calls need.
KEYWORD_CACHE = timedelta(hours=24)
# The numbers of up to 100 keywords.
BULK_KEYWORDS_CACHE = timedelta(hours=24)
# The organic result page the site stored for a keyword: re-read monthly.
SERP_CACHE = timedelta(hours=24)
