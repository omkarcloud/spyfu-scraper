"""SpyFu's JSON answers -> clean dicts for every /spyfu/* endpoint.

Pure functions: no network, no cache, no config. The fixtures in
fixtures/ are the site's raw answers, taken 2026-12-05 (signed out, from
the calls the site's own pages make) and kept as they came.

How the site writes things, and what the parsers make of it:
  * money is a float in the country's currency (US: dollars), old months
    with many decimals -> rounded to cents, a whole amount as an int
  * a share (percentMobileSearches, percentOrganicClicks, ...) is a
    fraction 0-1 -> kept as a fraction, 4 decimals
  * a month is {"dateString": "202611"} -> "2026-11"; a day
    "20261001" -> "2026-10-01". The organic result rows carry
    dateSearched "0001-01-01T00:00:00" in every answer seen (no date), so
    that field is left out
  * ids (termId, domainId, urlId) are left out: they are the site's
    internal numbers, texts in some calls and 64-bit integers in others
  * what a signed-out visitor may not read is written
    "log in to see all results" (ads and their keywords): those rows are
    left out, never returned as text
  * the five category levels (topLevel ... fifthLevel) and the "your"
    comparison fields (yourRank, yourRankChange, yourUrl) are null for
    every visitor without a project and are left out
"""
import re

from scraper_utils.text import clean, multiline, plain
from scraper_utils.values import amount, as_dict, as_list, bool_or_none, rounded, to_int_round as to_int
from spyfu import refs

REDACTED = "log in to see all results"
_DOMAIN_LIKE = re.compile(r"[^\W\d_].*\.|\..*[^\W\d_]")   # a dot and at least one letter
MAX_OUTBOUND_DOMAINS = 100      # one backlink row listed 77,437 linked domains (2026-12-05): the row keeps the count
NO_DATE = "0001-01-01"          # how the SERP call writes "no date"


# ---- values --------------------------------------------------------------------------

def share(value):
    """A 0-1 fraction, 4 decimals; None when the site has none."""
    return rounded(value, 4)


def decimal(value, digits=2):
    """A number rounded to `digits`, a whole one as an int (32.0 -> 32)."""
    value = rounded(value, digits)
    if value is None:
        return None
    return int(value) if value == int(value) else value


def month_of(search_date):
    """{"dateString": "202611"} -> "2026-11"; "20261001" -> "2026-10-01";
    None for anything else."""
    text = str(search_date.get("dateString") or "") if isinstance(search_date, dict) else str(search_date or "")
    if re.fullmatch(r"\d{6}", text):
        return f"{text[:4]}-{text[4:]}"
    if re.fullmatch(r"\d{8}", text):
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return None


def iso_time(value):
    """The SERP's "2020-10-06T05:27:58.5425191Z" -> "2020-10-06T05:27:58Z";
    a time without zone stays without; the empty date -> None."""
    text = str(value or "")
    if not re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", text) or text.startswith(NO_DATE):
        return None
    return text[:19] + ("Z" if text.endswith("Z") else "")


def text_list(value):
    """'Images,People Also Ask' -> ['Images', 'People Also Ask']; '' and None -> []."""
    return [part.strip() for part in str(value or "").split(",") if part.strip()]


def ad_text(value):
    """An ad's body as plain text: the site escapes it like markdown
    ("Running \\& Fitness", a literal "\\n" for a line break, sitelinks as
    "[Shop New Arrivals](#)")."""
    if not isinstance(value, str):
        return None
    text = value.replace("\\n", "\n")
    text = re.sub(r"\[([^\]]*)\]\(#?[^)]*\)", r"\1", text)
    text = re.sub(r"\\([^\w\s])", r"\1", text)
    return multiline(text)


def _split3(row, stem, convert):
    """The broad / phrase / exact variants of one measure."""
    return {match: convert(row.get(f"{match}{stem}")) for match in ("broad", "phrase", "exact")}


def _searches(row):
    not_clicked = row.get("percentSearchesNotClicked", row.get("percentNotClicked"))
    return {"mobile_share": share(row.get("percentMobileSearches")),
            "desktop_share": share(row.get("percentDesktopSearches")),
            "not_clicked_share": share(not_clicked)}


def _clicks(row):
    return {"paid_share": share(row.get("percentPaidClicks")), "organic_share": share(row.get("percentOrganicClicks"))}


# ---- keyword rows --------------------------------------------------------------------

def parse_advertisers_by_month(value):
    """serpAdvertisers -> the advertisers seen on the keyword in each of
    the last months, newest first. The site's lists hold a few entries
    that are no domain ("0.32", "0.10"): those are left out."""
    months = []
    for entry in as_list(value):
        entry = as_dict(entry)
        domains = [d for d in as_list(entry.get("domains")) if isinstance(d, str) and _DOMAIN_LIKE.search(d)]
        months.append({"month": month_of(str(entry.get("monthId") or "")), "advertisers_count": len(domains),
                       "advertisers": domains})
    return months


def parse_keyword(row):
    """One row of the paid, related, keyword-gap and bulk lists, and the
    keyword stats: the keyword's own numbers. adPosition is null in every
    row a signed-out visitor gets (2026-12-05) and is left out."""
    row = as_dict(row)
    keyword = clean(row.get("keyword"))
    return {
        "keyword": keyword,
        "link": refs.keyword_link(keyword) if keyword else None,
        "search_volume": to_int(row.get("searchVolume")),
        "live_search_volume": to_int(row.get("liveSearchVolume")),
        "ranking_difficulty": to_int(row.get("rankingDifficulty")),
        "total_monthly_clicks": to_int(row.get("totalMonthlyClicks")),
        "searches": _searches(row),
        "clicks": _clicks(row),
        "cost_per_click": _split3(row, "CostPerClick", amount),
        "monthly_clicks": _split3(row, "MonthlyClicks", decimal),
        "monthly_cost": _split3(row, "MonthlyCost", amount),
        "paid_competitors": to_int(row.get("paidCompetitors")),
        "ranking_homepages": to_int(row.get("rankingHomepages")),
        "serp_features": text_list(row.get("serpFeaturesCsv")),
        "top_result_domain": clean(row.get("serpFirstResult")),
        "is_question": bool_or_none(row.get("isQuestion")),
        "is_transactional": bool_or_none(row.get("isTransaction")),
        "is_nsfw": bool_or_none(row.get("isNotSafeForWork")),
        "advertisers_by_month": parse_advertisers_by_month(row.get("serpAdvertisers")),
    }


def parse_organic_keyword(row):
    """One row of a domain's organic lists: the keyword, where the domain
    ranks for it and with which page."""
    row = as_dict(row)
    keyword = clean(row.get("keyword"))
    return {
        "keyword": keyword,
        "link": refs.keyword_link(keyword) if keyword else None,
        "rank": to_int(row.get("rank")),
        "rank_change": to_int(row.get("rankChange")),
        "ranking_link": clean(row.get("topRankedUrl")),
        "search_volume": to_int(row.get("searchVolume")),
        "ranking_difficulty": to_int(row.get("rankingDifficulty")),
        "seo_clicks": to_int(row.get("seoClicks")),
        "seo_clicks_change": to_int(row.get("seoClicksChange")),
        "total_monthly_clicks": to_int(row.get("totalMonthlyClicks")),
        "searches": _searches(row),
        "clicks": _clicks(row),
        "cost_per_click": _split3(row, "CostPerClick", amount),
        "monthly_cost": _split3(row, "MonthlyCost", amount),
        "paid_competitors": to_int(row.get("paidCompetitors")),
        "ranking_homepages": to_int(row.get("rankingHomepages")),
    }


def parse_organic_keywords(raw):
    """One call of an organic list -> its rows and the list's totals."""
    raw = as_dict(raw)
    return {
        "summary": {
            "total_count": to_int(raw.get("total")),
            "unfiltered_total_count": to_int(raw.get("unfilteredTotal")),
            "adult_keywords_count": to_int(raw.get("adultKeywordTotal")),
            "total_search_volume": to_int(raw.get("totalVolume")),
            "total_seo_clicks": to_int(raw.get("totalSeoClicks")),
            "total_seo_clicks_change": to_int(raw.get("totalSeoClicksChange")),
        },
        "keywords": [parse_organic_keyword(row) for row in as_list(raw.get("keywords"))],
    }


def parse_keywords(raw):
    """One call of a paid, related or keyword-gap list -> its rows and the
    list's totals."""
    raw = as_dict(raw)
    return {
        "summary": {
            "total_count": to_int(raw.get("totalResults")),
            "unfiltered_total_count": to_int(raw.get("totalUnfilteredResults")),
            "adult_keywords_count": to_int(raw.get("adultKeywordTotal")),
            "total_search_volume": to_int(raw.get("totalVolume")),
            "total_monthly_clicks": to_int(raw.get("monthlyClicksTotal")),
            "total_monthly_budget": amount(raw.get("monthlyBudget")),
        },
        "keywords": [parse_keyword(row) for row in as_list(raw.get("keywords"))],
    }


def parse_keyword_lists(raw):
    """The eleven organic lists of a domain's overview, five rows each."""
    lists = []
    for entry in as_list(raw):
        entry = as_dict(entry)
        name = str(entry.get("searchType") or "")
        lists.append({
            "type": refs.TOP_LIST_NAMES.get(name) or re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower() or None,
            "total_count": to_int(entry.get("total")),
            "keywords": [parse_organic_keyword(row) for row in as_list(entry.get("keywords"))],
        })
    return lists


def is_known_keyword(raw):
    """False for the keyword stats of a keyword the site does not know
    (termId "0", every number null)."""
    return str(as_dict(raw).get("termId") or "0") != "0"


def term_id_of(raw):
    return str(as_dict(raw).get("termId") or "0")


def parse_keyword_overview(raw):
    """The keyword stats: the keyword row plus what only this call has."""
    raw = as_dict(raw)
    record = parse_keyword(raw)
    record.pop("advertisers_by_month")          # the stats call leaves the list empty; keywords/ads has the advertisers
    record.update({
        "exact_local_search_volume": to_int(raw.get("exactLocalSearchVolume")),
        "exact_global_search_volume": to_int(raw.get("exactGlobalSearchVolume")),
        "ad_click_through_rate": share(raw.get("broadCtr")),
        "result_page": {
            "has_images": bool_or_none(raw.get("hasImage")),
            "has_map": bool_or_none(raw.get("hasMap")),
            "has_news": bool_or_none(raw.get("hasNews")),
            "has_shopping": bool_or_none(raw.get("hasShopping")),
            "has_videos": bool_or_none(raw.get("hasVideo")),
        },
    })
    return record


def parse_keywords_bulk(raw):
    """The bulk keyword call -> one row per keyword the site knows, and
    the keywords it does not. The call repeats a keyword as a second row
    without numbers (another internal id of the same text): the row with
    numbers is kept."""
    raw = as_dict(raw)
    rows = {}
    for row in as_list(raw.get("keywords")):
        parsed = parse_keyword(row)
        key = parsed["keyword"]
        if not key:
            continue
        kept = rows.get(key)
        if kept is None or (kept["search_volume"] is None and parsed["search_volume"] is not None):
            rows[key] = parsed
    return {
        "keywords": list(rows.values()),
        "not_found": [k for k in (clean(k) for k in as_list(raw.get("missingKeywords"))) if k],
    }


# ---- domain stats --------------------------------------------------------------------

def parse_month_stats(row):
    """One month of a domain: its organic and paid size."""
    row = as_dict(row)
    return {
        "month": month_of(row.get("searchDate")),
        "organic": {
            "keywords": to_int(row.get("totalOrganicResults")),
            "monthly_clicks": to_int(row.get("monthlyOrganicClicks")),
            "monthly_value": amount(row.get("monthlyOrganicValue")),
            "average_rank": decimal(row.get("averageOrganicRank"), 1),
        },
        "paid": {
            "keywords": to_int(row.get("totalAdsPurchased")),
            "monthly_clicks": to_int(row.get("monthlyPaidClicks")),
            "monthly_budget": amount(row.get("monthlyBudget")),
            "average_ad_rank": decimal(row.get("averageAdRank"), 1),
        },
        "domain_strength": to_int(row.get("strength")),
        "has_data": bool_or_none(row.get("hasData")),
    }


def stats_domain(raw):
    """The domain a stats answer is about; None when the site does not
    know the domain ({"domain": "", "domainStats": []})."""
    raw = as_dict(raw)
    domain = clean(raw.get("domain"))
    return domain if domain and as_list(raw.get("domainStats")) else None


def parse_domain_history(raw):
    """Every month of a domain, oldest first."""
    return [parse_month_stats(row) for row in as_list(as_dict(raw).get("domainStats"))]


def latest_month(months):
    """The newest month that has data, else the newest month, else None."""
    for month in reversed(months):
        if month["has_data"]:
            return month
    return months[-1] if months else None


def parse_competitor(row):
    row = as_dict(row)
    domain = clean(row.get("domain"))
    return {
        "domain": domain,
        "link": refs.domain_link(domain) if domain else None,
        "common_keywords": to_int(row.get("commonTerms")),
        "overlap_score": rounded(row.get("rank"), 6),
    }


def parse_competitor_preview(row):
    row = as_dict(row)
    return {
        **parse_competitor(row),
        "paid_keywords": to_int(row.get("keywords")),
        "monthly_budget": amount(row.get("monthlyValue")),
        "monthly_clicks": to_int(row.get("monthlyClicks")),
    }


def parse_competitors(top, previews, domain):
    """The five closest organic and paid competitors (by shared keywords),
    and the advertisers the site compares the domain's ad spend with. A
    domain the calls do not know (HTTP 204 -> None) has empty lists."""
    top = as_dict(top)

    def others(rows, parse):
        parsed = [parse(row) for row in as_list(rows)]
        # The calls read a subdomain as its root domain, so the root is the domain itself too.
        return [row for row in parsed if row["domain"] and not refs.is_same_site(row["domain"], domain)]

    return {
        "organic_competitors": others(top.get("organicCompetitors"), parse_competitor),
        "paid_competitors": others(top.get("paidCompetitors"), parse_competitor),
        "largest_paid_competitors": others(previews, parse_competitor_preview),
    }


def parse_countries(raw):
    """The domain's organic keywords in each country the site tracks,
    largest first; [] for a domain it does not know (one "Unknown" row)."""
    rows = []
    for row in as_list(raw):
        row = as_dict(row)
        code = clean(row.get("countryCode"))
        if not code or code not in refs.COUNTRIES:
            continue
        rows.append({"country": code, "organic_keywords": to_int(row.get("keywords")),
                     "is_primary": bool_or_none(row.get("isPrimary"))})
    return rows


def parse_organic_movement(raw):
    """How many keywords the domain newly ranks for, gained ranks on and
    lost ranks on since the month before."""
    totals = {str(as_dict(e).get("searchType")): to_int(as_dict(e).get("total")) for e in as_list(raw)}
    return {
        "newly_ranked_keywords": totals.get("NewlyRanked"),
        "gained_ranks_keywords": totals.get("GainedRanks"),
        "lost_ranks_keywords": totals.get("LostRanks"),
    }


def parse_organic_totals(raw):
    """The live organic totals of a domain (the monthly stats round them)."""
    raw = as_dict(raw)
    return {
        "keywords": to_int(raw.get("total")),
        "monthly_clicks": to_int(raw.get("totalEstimatedOrganicClicks")),
        "monthly_clicks_change": to_int(raw.get("totalEstimatedOrganicClicksChange")),
        "monthly_value": amount(raw.get("estimatedMonthlyOrganicValue")),
    }


def parse_bulk_domains(raw):
    """The bulk stats call -> one row per domain the site knows (a row
    with an empty domain is one it does not)."""
    rows = []
    for entry in as_list(raw):
        entry = as_dict(entry)
        domain = clean(entry.get("domain"))
        stats = as_list(entry.get("domainStats"))
        if not domain or not stats:
            continue
        rows.append({"domain": domain, "link": refs.domain_link(domain), **parse_month_stats(stats[-1])})
    return rows


def parse_domain_search(raw):
    rows = []
    for row in as_list(raw):
        row = as_dict(row)
        domain = clean(row.get("domain"))
        if not domain:
            continue
        rows.append({"domain": domain, "link": refs.domain_link(domain),
                     "organic_keywords": to_int(row.get("seoKeywordCount")),
                     "paid_keywords": to_int(row.get("ppcKeywordCount"))})
    return rows


def parse_suggestions(raw):
    return [text for text in (clean(v) for v in as_list(raw)) if text]


# ---- backlinks -----------------------------------------------------------------------

def parse_backlink(row):
    row = as_dict(row)
    outbound = [d for d in as_list(row.get("outboundLinks")) if isinstance(d, str) and d]
    return {
        "link": clean(row.get("url")),
        "domain": clean(row.get("backlinkDomain")),
        "domain_strength": to_int(row.get("domainStrength")),
        "domain_monthly_organic_clicks": to_int(row.get("domainMonthlyOrganicClicks")),
        "page_monthly_organic_clicks": to_int(row.get("pageMonthlyOrganicClicks")),
        "ranked_keywords": to_int(row.get("rankedKeywords")),
        "outbound_links_count": to_int(row.get("numOutboundLinks")),
        "outbound_domains_count": len(outbound),
        "outbound_domains": outbound[:MAX_OUTBOUND_DOMAINS],
    }


def parse_backlinks(raw):
    """One call of a backlink list -> its rows, the total and how many
    backlinks of each kind the list has."""
    raw = as_dict(raw)
    types = []
    for entry in as_list(raw.get("backlinkTypes")):
        entry = as_dict(entry)
        token = clean(entry.get("category"))
        if token:
            types.append({"type": refs.BACKLINK_TYPE_NAMES.get(token, token), "count": to_int(entry.get("count"))})
    return {
        "total_count": to_int(raw.get("totalResults")),
        "backlink_types": types,
        "backlinks": [parse_backlink(row) for row in as_list(raw.get("backlinks"))],
    }


# ---- ads -----------------------------------------------------------------------------

def _readable(value):
    text = clean(value)
    return None if text == REDACTED else text


def parse_ad_sighting(row):
    """One month an ad was seen on a keyword; None for a row the site
    keeps for signed-in visitors."""
    row = as_dict(row)
    if row.get("isThrottled") or clean(row.get("title")) == REDACTED:
        return None
    return {
        "ad_id": to_int(row.get("adId")),
        "date": month_of(row.get("searchDate")),
        "position": to_int(row.get("position")),
        "title": clean(row.get("title")),
        "body": ad_text(row.get("body")),
        "domain": clean(row.get("domainName")),
        "link": clean(row.get("fullUrl")),
        "ads_on_page": to_int(row.get("adCount")),
        "is_leaderboard_ad": bool_or_none(row.get("isLeaderboardAd")),
    }


def parse_ad_keyword(row):
    """One keyword a domain bought, with the ads a signed-out visitor may
    read (three sightings per keyword); None for a keyword that is hidden."""
    row = as_dict(row)
    keyword = _readable(row.get("term"))
    if row.get("isThrottled") or not keyword:
        return None
    ads = [ad for ad in (parse_ad_sighting(a) for a in as_list(row.get("ads"))) if ad]
    return {
        "keyword": keyword,
        "link": refs.keyword_link(keyword),
        "monthly_clicks": to_int(row.get("clicksPerMonth")),
        "cost_per_click": amount(row.get("costPerClick")),
        "ads_count": to_int(row.get("adCount")),
        "months_seen": to_int(row.get("termAdCount")),
        "months_checked": to_int(row.get("potentialViews")),
        "coverage": share(row.get("coverage")),
        "sightings_count": len(as_list(row.get("ads"))),
        "readable_sightings_count": len(ads),
        "sightings": ads,
    }


def parse_top_ad(row):
    """One of the domain's most used ads; None for a hidden one."""
    row = as_dict(row)
    title = _readable(row.get("title"))
    if not title:
        return None
    return {
        "ad_id": to_int(row.get("adId")),
        "title": title,
        "body": ad_text(row.get("body")),
        "link": clean(row.get("fullUrl")),
        "average_position": decimal(row.get("averagePosition")),
        "average_ads_on_page": decimal(row.get("averageAdCount")),
        "leaderboard_count": to_int(row.get("leaderboardCount")),
        "leaderboard_share": share(row.get("percentageLeaderboard")),
        "ads_served_share": share(row.get("percentageAdsServed")),
    }


def parse_domain_ads(raw):
    """One call of a domain's ad history -> the keywords and top ads a
    signed-out visitor may read, and how many keywords the domain bought
    (the site writes -1 past the end)."""
    raw = as_dict(raw)
    total = to_int(raw.get("keywordCount"))
    return {
        "total_count": total if total is not None and total >= 0 else 0,
        "top_ads": [ad for ad in (parse_top_ad(a) for a in as_list(raw.get("topAds"))) if ad],
        "keywords": [k for k in (parse_ad_keyword(row) for row in as_list(raw.get("keywords"))) if k],
    }


def parse_keyword_ad(row):
    """One ad seen on a keyword's result page. costPerClick and isNsfw are
    null and keywordDifficulty 0 in every row seen (2026-12-05): left out,
    keywords/overview has the keyword's cost per click."""
    row = as_dict(row)
    return {
        "position": to_int(row.get("position")),
        "ads_on_page": to_int(row.get("totalAds")),
        "searched_at": iso_time(row.get("dateSearched")),
        "title": clean(row.get("title")),
        "body": plain(row.get("bodyHtml")),
        "domain": clean(row.get("domain")),
        "link": clean(row.get("url")),
        "display_link": clean(row.get("displayUrl")),
        "search_volume": to_int(row.get("searchVolume")),
    }


def parse_keyword_ads(raw):
    """The ads the site has seen on a keyword, newest first."""
    ads = [parse_keyword_ad(row) for row in as_list(raw)]
    return sorted(ads, key=lambda ad: (ad["searched_at"] or "", -(ad["position"] or 0)), reverse=True)


# ---- ranking history -----------------------------------------------------------------

def _ranks(rows):
    return [{"month": month_of(as_dict(r).get("searchDate")), "rank": to_int(as_dict(r).get("rank"))}
            for r in as_list(rows)]


def parse_ranking_history(raw):
    """One call of a domain's ranking history -> its keywords with their
    monthly ranks, the totals of the whole list and its monthly graph."""
    raw = as_dict(raw)
    keywords = []
    for row in as_list(raw.get("keywords")):
        row = as_dict(row)
        keyword = clean(row.get("keyword"))
        keywords.append({
            "keyword": keyword,
            "link": refs.keyword_link(keyword) if keyword else None,
            "start_rank": to_int(row.get("startRank")),
            "end_rank": to_int(row.get("endRank")),
            "rank_change": to_int(row.get("rankChange")),
            "end_clicks": to_int(row.get("endClicks")),
            "clicks_change": to_int(row.get("clicksChange")),
            "search_volume": to_int(row.get("searchVolume")),
            "ranks": _ranks(row.get("rankSnapshots")),
        })
    graph = []
    for point in as_list(raw.get("rankingGraph")):
        point = as_dict(point)
        graph.append({"month": month_of(point.get("searchDate")), "keywords": to_int(point.get("keywords")),
                      "clicks": to_int(point.get("clicks")), "average_rank": decimal(point.get("position"))})
    return {
        "summary": {
            "total_count": to_int(raw.get("totalKeywords")),
            "total_search_volume": to_int(raw.get("totalVolume")),
            "total_clicks": to_int(raw.get("totalClicks")),
            "total_clicks_change": to_int(raw.get("totalClicksChange")),
            "total_rank_change": to_int(raw.get("totalRankChange")),
            "average_rank": decimal(raw.get("rankAverage")),
            "average_rank_change": decimal(raw.get("rankAverageChange")),
        },
        "graph": graph,
        "keywords": keywords,
    }


def parse_keyword_history(raw):
    """The monthly rank of each domain on one keyword."""
    domains = []
    for row in as_list(raw):
        row = as_dict(row)
        domain = clean(row.get("domain"))
        if not domain:
            continue
        domains.append({"domain": domain, "link": refs.domain_link(domain), "ranks": _ranks(row.get("history"))})
    return domains


# ---- ad recommendations --------------------------------------------------------------

def parse_ad_recommendations(raw):
    """Keywords the competitors buy and the domain does not."""
    raw = as_dict(raw)
    rows = []
    for row in as_list(raw.get("recommendations")):
        row = as_dict(row)
        keyword = clean(row.get("keyword"))
        competitors = [d for d in as_list(row.get("matchingCompetitors")) if isinstance(d, str) and d]
        rows.append({
            "keyword": keyword,
            "link": refs.keyword_link(keyword) if keyword else None,
            "search_volume": to_int(row.get("searchVolume")),
            "monthly_clicks": to_int(row.get("clicksPerMonth")),
            "cost_per_click": amount(row.get("costPerClick")),
            "monthly_cost": amount(row.get("costPerMonth")),
            "competitors_count": len(competitors),
            "competitors": competitors,
            "average_weight": rounded(row.get("averageWeight"), 4),
        })
    return {"total_count": to_int(raw.get("total")) or 0, "recommendations": rows}


# ---- the organic result page ---------------------------------------------------------

def parse_serp(raw):
    """A keyword's organic result page: the page's own numbers and its rows."""
    raw = as_dict(raw)
    rows = as_list(raw.get("serpAnalysisKeywords"))
    first = as_dict(rows[0]) if rows else {}
    results = []
    for row in rows:
        row = as_dict(row)
        domain = clean(row.get("domain"))
        results.append({
            "position": to_int(row.get("position")),
            "position_change": to_int(row.get("positionChange")),
            "title": clean(row.get("title")),
            "link": clean(row.get("url")) or clean(row.get("uri")),
            "domain": domain,
            "domain_link": refs.domain_link(domain) if domain else None,
            "domain_results_count": to_int(row.get("domainAppearances")),
            "estimated_monthly_clicks": to_int(row.get("estimatedOrganicClicks")),
        })
    return {
        "search_volume": to_int(first.get("searchVolume")),
        "total_monthly_clicks": to_int(first.get("totalMonthlyClicks")),
        "ranking_difficulty": to_int(raw.get("keywordSEODifficulty")),
        "click_value": amount(first.get("estimatedClickValue")),
        "max_organic_monthly_clicks": to_int(raw.get("maxOrganicMonthlyClicks")),
        "max_organic_monthly_value": amount(raw.get("maxOrganicMonthlyValue")),
        "top_100": {
            "homepages_count": to_int(raw.get("top100NumberOfHomepages")),
            "gov_edu_mil_domains_count": to_int(raw.get("top100GovEduMilDomains")),
            "titles_with_keyword_count": to_int(raw.get("top100TitleContainsKeyword")),
            "links_with_keyword_count": to_int(raw.get("top100UrlContainsKeyword")),
            "domain_diversity": share(raw.get("top100DomainDiversity")),
            "has_wikipedia": bool_or_none(raw.get("top100Wiki")),
            "has_facebook": bool_or_none(raw.get("top100Facebook")),
            "has_twitter": bool_or_none(raw.get("top100Twitter")),
            "has_youtube": bool_or_none(raw.get("top100YouTube")),
            "has_pinterest": bool_or_none(raw.get("top100Pinterest")),
            "has_tumblr": bool_or_none(raw.get("top100Tumblr")),
            "has_linkedin": bool_or_none(raw.get("top100LinkedIn")),
        },
        "results": results,
    }
