"""The /spyfu/* endpoint functions (route_glue's route_table calls them
with the schema's loaded kwargs).

Every endpoint caches its own answer through cache.cached_call, keyed on
the validated params. Two records are shared, so several endpoints on the
same input cost one upstream call:

  spyfu.stats    every month of a (domain, country): domains/overview and
                 domains/history slice it, and a domain list that comes back
                 with no rows asks it whether the site knows the domain (the
                 site answers an unknown domain and a domain without rows
                 the same way: no rows, total 0)
  spyfu.keyword  the stats of a (keyword, country) with the id the result
                 page calls need: keywords/overview, serp, ads and
                 ranking-history read it

Pages. The site gives a signed-out visitor 5 rows per call and pages them
with startingRow up to row 10,000. One page here is 25 rows: the first
call says how long the list is, the calls for the rest of the page then go
out side by side on this module's own pool (ten at once answered 29 times
in 30 on 2026-12-05). The ad history gives 3 readable keywords per call, so
its page is 15; the ad recommendations honour the page size, so their page
is one call of 1,000.
"""
import math
from concurrent.futures import ThreadPoolExecutor

import config
from cache import cached_call
from scraper_utils import fanout
from spyfu import cache_config as ttl
from spyfu import fetch, parsers, refs, schemas
from spyfu.fetch import SpyfuNotFound

# The site's calls made side by side for one page (and the overview's four
# parts). Long-lived, so each worker keeps its curl session between requests.
_POOL = ThreadPoolExecutor(max_workers=config.SPYFU_WORKERS, thread_name_prefix="spyfu")


def _side_by_side(fns):
    return fanout.on_pool(_POOL, fns)


# ---- shared pieces -------------------------------------------------------------------

def _head(domain, country, money=True):
    """How every domain answer starts; `currency` only where the answer holds money."""
    head = {"domain": domain, "link": refs.domain_link(domain), "country": country}
    return {**head, "currency": refs.currency_of(country)} if money else head


def _keyword_head(keyword, country, money=True):
    head = {"keyword": keyword, "link": refs.keyword_link(keyword), "country": country}
    return {**head, "currency": refs.currency_of(country)} if money else head


def _pagination(page, per_page, total):
    """The block route_glue lifts into the answer. `total_count` is the
    site's own total; the pages stop at the last row it lets a visitor read."""
    total = max(total or 0, 0)          # the site writes -1 for a list asked past its end
    return {"page": page, "items_per_page": per_page,
            "total_pages": math.ceil(min(total, schemas.MAX_ROWS) / per_page), "total_count": total}


def _collect(fetch_from, parse, total_of, page, key, rows_per_call=None, calls=schemas.CALLS_PER_PAGE):
    """One page of a list the site serves a few rows at a time.

    fetch_from(starting_row) answers one raw call, parse(raw) its parsed
    form (its rows under `key`) and total_of(parsed) the length of the
    whole list. The first call is made alone; as many more as the page
    still has rows for follow side by side. A page past the end of the
    list has no rows: the backlink list answers its first rows again there
    (a list of 5 gave 5 rows from row 6 and from row 26, 2026-12-05).
    -> the parsed calls, in row order."""
    rows_per_call = rows_per_call or config.SPYFU_ROWS_PER_CALL
    first_row = (page - 1) * rows_per_call * calls + 1
    first = parse(fetch_from(first_row))
    last_row = min(total_of(first) or 0, schemas.MAX_ROWS)
    if first_row > last_row:
        first[key] = []
    starts = [first_row + i * rows_per_call for i in range(1, calls)]
    starts = [start for start in starts if start <= last_row]
    rest = _side_by_side([lambda start=start: parse(fetch_from(start)) for start in starts])
    return [first, *rest]


def _rows(parts, key):
    return [row for part in parts for row in part[key]]


# ---- the shared domain record --------------------------------------------------------

def _stats_record(domain, country):
    raw = fetch.fetch_domain_stats(domain, country)
    return {"domain": parsers.stats_domain(raw), "months": parsers.parse_domain_history(raw)}


def _stats(domain, country):
    """Every month of a domain, from the cache; SpyfuNotFound when the
    site does not know the domain in that country."""
    record = cached_call("spyfu.stats", {"domain": domain, "country": country}, _stats_record, ttl.STATS_CACHE)
    if not record["domain"]:
        raise SpyfuNotFound(f"SpyFu has no data for the domain {domain} in {country}.")
    return record


def _require_domain(domain, country):
    """Raise SpyfuNotFound for a domain the site does not know (a list
    alone cannot tell it from a domain that has no rows)."""
    _stats(refs.target_domain(domain), country)


def _require_domains(domains, country):
    """The same for several domains, in one call."""
    known = [row["domain"] for row in parsers.parse_bulk_domains(fetch.fetch_bulk_domain_stats(domains, country))]
    missing = [d for d in domains if not any(refs.is_same_site(k, d) for k in known)]
    if missing:
        raise SpyfuNotFound(f"SpyFu has no data for {', '.join(missing)} in {country}.")


# ---- domains/overview, domains/history ------------------------------------------------

def _overview(domain, country):
    record = _stats(domain, country)
    site_domain = record["domain"]
    months = record["months"]
    latest = parsers.latest_month(months) or parsers.parse_month_stats({})
    top, geo, movement, totals = _side_by_side([
        lambda: fetch.fetch_top_competitors(site_domain, country),
        lambda: fetch.fetch_primary_geo(site_domain, country),
        lambda: fetch.fetch_organic_movement(site_domain, country),
        lambda: fetch.fetch_organic_totals(site_domain, country),
    ])
    competitors = parsers.parse_competitors(top, None, site_domain)
    live = parsers.parse_organic_totals(totals)
    return {
        **_head(site_domain, country),
        "website": refs.website_of(site_domain),
        "month": latest["month"],
        "domain_strength": latest["domain_strength"],
        "organic": {**latest["organic"], "monthly_clicks_change": live["monthly_clicks_change"],
                    **parsers.parse_organic_movement(movement)},
        "paid": latest["paid"],
        "first_month": months[0]["month"] if months else None,
        "months_count": len(months),
        "organic_competitors": competitors["organic_competitors"],
        "paid_competitors": competitors["paid_competitors"],
        "countries": parsers.parse_countries(geo),
    }


def domain_overview(**data):
    return cached_call("spyfu.overview", data, _overview, ttl.OVERVIEW_CACHE)


def domain_history(domain, country):
    """Every month the site has for the domain, oldest first (the cached
    stats record, so it costs no call after a domains/overview)."""
    record = _stats(domain, country)
    return {**_head(record["domain"], country), "months_count": len(record["months"]), "months": record["months"]}


# ---- domains/bulk --------------------------------------------------------------------

def _domains_bulk(domains, country):
    rows = parsers.parse_bulk_domains(fetch.fetch_bulk_domain_stats(domains, country))
    known = [row["domain"] for row in rows]
    return {
        "country": country,
        "currency": refs.currency_of(country),
        "count": len(rows),
        "results": rows,
        "not_found": [d for d in domains if not any(refs.is_same_site(k, d) for k in known)],
    }


def domains_bulk(**data):
    return cached_call("spyfu.domains_bulk", data, _domains_bulk, ttl.BULK_DOMAINS_CACHE)


# ---- domains/top-keywords ------------------------------------------------------------

def _top_keywords(domain, country):
    lists = parsers.parse_keyword_lists(fetch.fetch_keyword_lists(domain, country))
    if not any(entry["total_count"] for entry in lists):
        _require_domain(domain, country)
    return {**_head(domain, country), "lists": lists}


def domain_top_keywords(**data):
    return cached_call("spyfu.top_keywords", data, _top_keywords, ttl.KEYWORD_LIST_CACHE)


# ---- domains/organic-keywords --------------------------------------------------------

def _organic_keywords(domain, country, type, sort_by, sort_order, include, include_match, exclude, url_contains,
                      exclude_homepage, adult, page, **ranges):
    facets = refs.facets(
        refs.range_facets(refs.ORGANIC_RANGES, ranges),
        refs.term_facets(refs.ORGANIC_INCLUDE_FIELD, include, include_match == "all", exclude, url_contains))
    parts = _collect(
        lambda start: fetch.fetch_organic_keywords(type, domain, country, start, facets, sort_by,
                                                   sort_order or "descending", exclude_homepage, adult),
        parsers.parse_organic_keywords, lambda part: part["summary"]["total_count"], page, "keywords")
    summary = parts[0]["summary"]
    if page == 1 and not summary["total_count"]:
        _require_domain(domain, country)
    return {
        **_head(refs.target_domain(domain), country),
        "target": domain,
        "summary": summary,
        "keywords": _rows(parts, "keywords"),
        "pagination": _pagination(page, schemas.ROWS_PER_PAGE, summary["total_count"]),
    }


def domain_organic_keywords(**data):
    return cached_call("spyfu.organic_keywords", data, _organic_keywords, ttl.KEYWORD_LIST_CACHE)


# ---- domains/paid-keywords -----------------------------------------------------------

def _paid_keywords(domain, country, type, sort_by, sort_order, include, exclude, page, **ranges):
    facets = refs.facets(refs.range_facets(refs.PAID_RANGES, ranges),
                         refs.term_facets(refs.INCLUDE_FIELD, include, False, exclude))
    parts = _collect(
        lambda start: fetch.fetch_paid_keywords(type, domain, country, start, facets, sort_by,
                                                sort_order or "descending"),
        parsers.parse_keywords, lambda part: part["summary"]["total_count"], page, "keywords")
    summary = parts[0]["summary"]
    if page == 1 and not summary["total_count"]:
        _require_domain(domain, country)
    return {
        **_head(domain, country),
        "summary": summary,
        "keywords": _rows(parts, "keywords"),
        "pagination": _pagination(page, schemas.ROWS_PER_PAGE, summary["total_count"]),
    }


def domain_paid_keywords(**data):
    return cached_call("spyfu.paid_keywords", data, _paid_keywords, ttl.KEYWORD_LIST_CACHE)


# ---- domains/competitors -------------------------------------------------------------

def _competitors(domain, country):
    top, previews = _side_by_side([
        lambda: fetch.fetch_top_competitors(domain, country),
        lambda: fetch.fetch_paid_competitor_previews(domain, country),
    ])
    if top is None:                      # HTTP 204: an unknown domain, or one without a competitor
        _require_domain(domain, country)
    return {**_head(domain, country), **parsers.parse_competitors(top, previews, domain)}


def domain_competitors(**data):
    return cached_call("spyfu.competitors", data, _competitors, ttl.COMPETITORS_CACHE)


# ---- domains/backlinks, keywords/backlinks -------------------------------------------

def _backlink_page(query, country, page, of_keyword=False, **filters):
    parts = _collect(
        lambda start: fetch.fetch_backlinks(query, country, start, of_keyword=of_keyword, **filters),
        parsers.parse_backlinks, lambda part: part["total_count"], page, "backlinks")
    first = parts[0]
    return first, {
        "backlink_types": first["backlink_types"],
        "backlinks": _rows(parts, "backlinks"),
        "pagination": _pagination(page, schemas.ROWS_PER_PAGE, first["total_count"]),
    }


def _backlinks(domain, country, types, sort_by, sort_order, exclude_domains, include, links_to, not_links_to,
               page):
    first, body = _backlink_page(
        domain, country, page, link_types=types or (), sort_by=sort_by, sort_order=sort_order or "descending",
        exclude_domains=exclude_domains or (), words=include or (), links_to=links_to or (),
        not_links_to=not_links_to or ())
    if page == 1 and not first["total_count"]:
        _require_domain(domain, country)
    return {**_head(domain, country, money=False), **body}


def domain_backlinks(**data):
    return cached_call("spyfu.backlinks", data, _backlinks, ttl.BACKLINKS_CACHE)


def _keyword_backlinks(keyword, country, page):
    _, body = _backlink_page(keyword, country, page, of_keyword=True)
    return {**_keyword_head(keyword, country, money=False), **body}


def keyword_backlinks(**data):
    return cached_call("spyfu.keyword_backlinks", data, _keyword_backlinks, ttl.BACKLINKS_CACHE)


# ---- domains/ads ---------------------------------------------------------------------

def _domain_ads(domain, country, filter, page):
    per_call = config.SPYFU_AD_KEYWORDS_PER_CALL
    parts = _collect(
        lambda start: fetch.fetch_domain_ads(domain, country, start, per_call, filter),
        parsers.parse_domain_ads, lambda part: part["total_count"], page, "keywords", rows_per_call=per_call)
    total = parts[0]["total_count"]
    if page == 1 and not total:
        _require_domain(domain, country)
    top_ads = {}
    for ad in _rows(parts, "top_ads"):
        top_ads.setdefault(ad["ad_id"], ad)
    return {
        **_head(domain, country),
        "top_ads": list(top_ads.values()),
        "keywords": _rows(parts, "keywords"),
        "pagination": _pagination(page, schemas.AD_KEYWORDS_PER_PAGE, total),
    }


def domain_ads(**data):
    return cached_call("spyfu.domain_ads", data, _domain_ads, ttl.ADS_CACHE)


# ---- domains/ranking-history ---------------------------------------------------------

# A long range is slow on a large domain: one call of nike.com took 4 s for 24 months, 28 s for 36 and 27 s
# for 59, so a 59-month page took 78 s; the five calls sent at once took 125 s, so they stay one, then four
# (2026-12-05). A small domain answered 59 months in 1.4 s.
def _ranking_history(domain, country, type, start, end, sort_by, sort_order, include, page, **ranges):
    facets = refs.facets(refs.range_facets(refs.HISTORY_RANGES, ranges),
                         refs.term_facets(refs.INCLUDE_FIELD, include))
    parts = _collect(
        lambda row: fetch.fetch_ranking_history(domain, country, row, type, refs.month_token(start),
                                                refs.month_token(end), facets, sort_by, sort_order or "descending"),
        parsers.parse_ranking_history, lambda part: part["summary"]["total_count"], page, "keywords")
    first = parts[0]
    if page == 1 and not first["summary"]["total_count"]:
        _require_domain(domain, country)
    return {
        **_head(domain, country, money=False),
        "start": start,
        "end": end,
        "summary": first["summary"],
        "graph": first["graph"],
        "keywords": _rows(parts, "keywords"),
        "pagination": _pagination(page, schemas.ROWS_PER_PAGE, first["summary"]["total_count"]),
    }


def domain_ranking_history(**data):
    return cached_call("spyfu.ranking_history", data, _ranking_history, ttl.RANKING_HISTORY_CACHE)


# ---- domains/keyword-gap -------------------------------------------------------------

def _keyword_gap(domains, exclude, match, search, questions, country, page):
    exclude = exclude or []
    is_overlap = match == "all" and len(domains) > 1
    parts = _collect(
        lambda start: fetch.fetch_keyword_gap(search, domains, exclude, is_overlap, questions, country, start),
        parsers.parse_keywords, lambda part: part["summary"]["total_count"], page, "keywords")
    summary = parts[0]["summary"]
    if page == 1 and not summary["total_count"]:
        _require_domains([*domains, *exclude], country)
    return {
        "domains": domains,
        "exclude": exclude,
        "match": match,
        "search": search,
        "country": country,
        "currency": refs.currency_of(country),
        "summary": summary,
        "keywords": _rows(parts, "keywords"),
        "pagination": _pagination(page, schemas.ROWS_PER_PAGE, summary["total_count"]),
    }


def domain_keyword_gap(**data):
    return cached_call("spyfu.keyword_gap", data, _keyword_gap, ttl.KEYWORD_LIST_CACHE)


# ---- domains/ad-recommendations ------------------------------------------------------

def _ad_recommendations(domain, competitors, country, page):
    if not competitors:
        # What the site's own page sends: the paid competitors it finds, the domain itself among them.
        previews = fetch.fetch_paid_competitor_previews(domain, country)
        competitors = [row["domain"] for row in (parsers.parse_competitor_preview(r) for r in previews or [])
                       if row["domain"]]
    per_page = schemas.RECOMMENDATIONS_PER_PAGE
    parsed = {"total_count": 0, "recommendations": []}
    if competitors:
        parsed = parsers.parse_ad_recommendations(fetch.fetch_ad_recommendations(
            domain, competitors, country, (page - 1) * per_page + 1, per_page))
    if page == 1 and not parsed["total_count"]:
        _require_domain(domain, country)
    return {
        **_head(domain, country),
        "competitors": [c for c in competitors if not refs.is_same_site(c, domain)],
        "recommendations": parsed["recommendations"],
        "pagination": _pagination(page, per_page, parsed["total_count"]),
    }


def domain_ad_recommendations(**data):
    return cached_call("spyfu.ad_recommendations", data, _ad_recommendations, ttl.RECOMMENDATIONS_CACHE)


# ---- domains/search, domains/suggestions, keywords/suggestions -----------------------

def _domain_search(query, country):
    rows = parsers.parse_domain_search(fetch.fetch_domain_search(query, country))
    return {"query": query, "country": country, "count": len(rows), "results": rows}


def domain_search(**data):
    return cached_call("spyfu.domain_search", data, _domain_search, ttl.SEARCH_CACHE)


def _domain_suggestions(query):
    domains = parsers.parse_suggestions(fetch.fetch_domain_suggestions(query))
    return {"query": query, "count": len(domains), "suggestions": domains}


def domain_suggestions(**data):
    return cached_call("spyfu.domain_suggestions", data, _domain_suggestions, ttl.SEARCH_CACHE)


def _keyword_suggestions(query):
    keywords = parsers.parse_suggestions(fetch.fetch_keyword_suggestions(query))
    return {"query": query, "count": len(keywords), "suggestions": keywords}


def keyword_suggestions(**data):
    return cached_call("spyfu.keyword_suggestions", data, _keyword_suggestions, ttl.SEARCH_CACHE)


# ---- the shared keyword record -------------------------------------------------------

def _keyword_record(keyword, country):
    raw = fetch.fetch_keyword_stats(keyword, country)
    known = parsers.is_known_keyword(raw)
    return {"term_id": parsers.term_id_of(raw) if known else None,
            "overview": parsers.parse_keyword_overview(raw) if known else None}


def _keyword(keyword, country):
    """A keyword's stats and term id, from the cache; SpyfuNotFound for a
    keyword the site does not know in that country."""
    record = cached_call("spyfu.keyword", {"keyword": keyword, "country": country}, _keyword_record,
                         ttl.KEYWORD_CACHE)
    if not record["term_id"]:
        raise SpyfuNotFound(f"SpyFu has no data for the keyword '{keyword}' in {country}.")
    return record


# ---- keywords/overview, keywords/bulk ------------------------------------------------

def keyword_overview(keyword, country):
    """The keyword's numbers (the cached keyword record)."""
    overview = dict(_keyword(keyword, country)["overview"])
    overview.pop("keyword", None)
    overview.pop("link", None)
    return {**_keyword_head(keyword, country), **overview}


def _keywords_bulk(keywords, country):
    parsed = parsers.parse_keywords_bulk(fetch.fetch_keywords_bulk(keywords, country))
    found = {row["keyword"] for row in parsed["keywords"]}
    # The answer is sorted by search volume: give the rows back in the order asked.
    order = {keyword: i for i, keyword in enumerate(keywords)}
    rows = sorted(parsed["keywords"], key=lambda row: order.get(row["keyword"], len(order)))
    return {"country": country, "currency": refs.currency_of(country), "count": len(rows), "results": rows,
            "not_found": [k for k in keywords if k not in found]}


def keywords_bulk(**data):
    return cached_call("spyfu.keywords_bulk", data, _keywords_bulk, ttl.BULK_KEYWORDS_CACHE)


# ---- keywords/related ----------------------------------------------------------------

def _related_keywords(keyword, country, type, sort_by, sort_order, include, exclude, page, **ranges):
    facets = refs.facets(refs.range_facets(refs.RELATED_RANGES, ranges),
                         refs.term_facets(refs.INCLUDE_FIELD, include, False, exclude))
    parts = _collect(
        lambda start: fetch.fetch_related_keywords(type, keyword, country, start, facets, sort_by,
                                                   sort_order or "descending"),
        parsers.parse_keywords, lambda part: part["summary"]["total_count"], page, "keywords")
    summary = parts[0]["summary"]
    return {
        **_keyword_head(keyword, country),
        "summary": summary,
        "keywords": _rows(parts, "keywords"),
        "pagination": _pagination(page, schemas.ROWS_PER_PAGE, summary["total_count"]),
    }


def keyword_related(**data):
    return cached_call("spyfu.related_keywords", data, _related_keywords, ttl.KEYWORD_LIST_CACHE)


# ---- keywords/serp -------------------------------------------------------------------

def _serp_record(keyword, country):
    term_id = _keyword(keyword, country)["term_id"]
    return parsers.parse_serp(fetch.fetch_serp(term_id, country, keyword))


def _serp(keyword, country):
    return cached_call("spyfu.serp", {"keyword": keyword, "country": country}, _serp_record, ttl.SERP_CACHE)


def keyword_serp(keyword, country):
    """The organic result page the site stored for the keyword (cached,
    shared with keywords/ranking-history)."""
    serp = dict(_serp(keyword, country))
    results = serp.pop("results")
    return {**_keyword_head(keyword, country), **serp, "results_count": len(results), "results": results}


# ---- keywords/ads --------------------------------------------------------------------

def _keyword_ads(keyword, country):
    term_id = _keyword(keyword, country)["term_id"]
    raw_ads, raw_advertisers = _side_by_side([
        lambda: fetch.fetch_paid_serps(term_id, country, keyword),
        lambda: fetch.fetch_keyword_advertisers(keyword, country),
    ])
    ads = parsers.parse_keyword_ads(raw_ads)
    advertisers = parsers.parse_suggestions(raw_advertisers)
    return {**_keyword_head(keyword, country), "ads_count": len(ads), "ads": ads,
            "advertisers_count": len(advertisers), "advertisers": advertisers}


def keyword_ads(**data):
    return cached_call("spyfu.keyword_ads", data, _keyword_ads, ttl.ADS_CACHE)


# ---- keywords/ranking-history --------------------------------------------------------

def _keyword_ranking_history(keyword, domains, country):
    _keyword(keyword, country)
    if not domains:
        # What the site's own page asks for: the ten top results of the keyword.
        domains = list(dict.fromkeys(
            row["domain"] for row in _serp(keyword, country)["results"] if row["domain"]))[:schemas.MAX_HISTORY_DOMAINS]
    rows = parsers.parse_keyword_history(fetch.fetch_keyword_history(keyword, domains, country)) if domains else []
    ranked = [row["domain"] for row in rows]
    return {
        **_keyword_head(keyword, country, money=False),
        "domains_count": len(rows),
        "domains": rows,
        "never_ranked": [d for d in domains if not any(refs.is_same_site(r, d) for r in ranked)],
    }


def keyword_ranking_history(**data):
    return cached_call("spyfu.keyword_ranking_history", data, _keyword_ranking_history, ttl.RANKING_HISTORY_CACHE)
