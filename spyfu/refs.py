"""Reference resolvers, the site's own tokens and its page links for /spyfu/*.

ONE param per input (tripadvisor QueryOrIdField convention): `domain`
accepts a bare domain, any link of that website, or a spyfu.com page link
of the domain; `keyword` accepts the keyword or a spyfu.com page link of
it. Resolvers raise ValueError with a user-facing message (RefField turns
it into a 400).

What the site takes (measured 2026-12-05):
  * a domain is written without scheme and without "www."; a subdomain is
    read as its root domain by the stats and competitor calls, while the
    organic keyword list honours a subdomain (about.nike.com), a page link
    (www.nike.com/w/shoes-y7ok) and a path prefix (nike.com/jordan)
  * a keyword is matched without regard to case, but with its whitespace
    as written: two spaces in a row find nothing
  * countryCode is one of the 32 codes below. The United Kingdom is "UK";
    "GB" answers the site's HTTP 500 page, a code it does not know (or a
    missing one) answers 400
  * a sort token is the name of the row field. A token the list does not
    know answers the site's HTTP 500 page, so only the tokens that were
    seen sorting are offered
"""
import re
from urllib.parse import parse_qs, quote, urlparse

SITE = "https://www.spyfu.com"

# ---- countries ------------------------------------------------------------------------

# The site's country picker, in its order (from its script, 2026-12-05).
COUNTRIES = ("US", "UK", "DE", "FR", "AR", "AT", "AU", "BE", "BR", "CA", "CH", "CL", "CZ", "DK", "ES", "FI",
             "IE", "IN", "IT", "JP", "MX", "NL", "NO", "NZ", "PL", "PT", "SE", "SG", "TR", "UA", "VE", "ZA")
# The request value -> the site's code. "gb" is accepted for the United Kingdom.
COUNTRY_CHOICES = {**{code.lower(): code for code in COUNTRIES}, "gb": "UK"}
DEFAULT_COUNTRY = "us"

# The currency the money values of a country are in. The site's pages print
# "$" for the United States (the page state says so). Its script knows one
# more sign, "£", but no page of another country was seen, so the other 31
# countries answer null until one is.
CURRENCIES = {"US": "USD"}


def currency_of(country):
    return CURRENCIES.get(country)


# ---- domains --------------------------------------------------------------------------

MAX_REF_LENGTH = 300
_LABEL = r"[a-z0-9¡-￿](?:[a-z0-9¡-￿-]{0,61}[a-z0-9¡-￿])?"
_HOST_RE = re.compile(rf"^(?:{_LABEL}\.)+(?:[a-z¡-￿]{{2,63}}|xn--[a-z0-9-]{{2,59}})$")
_SPYFU_HOSTS = ("spyfu.com", "www.spyfu.com")
_DOMAIN_HELP = "Must be a domain (nike.com), a link of the website, or a spyfu.com page link of the domain."


def _split(value):
    """(host, the rest of the link from its path on) of a domain or a link, lower-cased host."""
    value = (value or "").strip()
    if not value or len(value) > MAX_REF_LENGTH or " " in value:
        raise ValueError(_DOMAIN_HELP)
    parsed = urlparse(value if re.match(r"^[a-z][a-z0-9+.-]*://", value, re.I) else "//" + value.lstrip("/"))
    host = (parsed.hostname or "").lower().rstrip(".")
    rest = parsed.path or ""
    if parsed.query:
        rest += "?" + parsed.query
    return host, rest, parsed


def _spyfu_query(parsed):
    """The `query` a spyfu.com page link carries (…/overview/domain?query=nike.com)."""
    query = (parse_qs(parsed.query).get("query") or [""])[0].strip()
    if not query:
        raise ValueError("A spyfu.com link must be a page link with `query` in it "
                         "(https://www.spyfu.com/overview/domain?query=nike.com).")
    return query


def _bare(host):
    return host[4:] if host.startswith("www.") else host


def _checked_host(host):
    if not _HOST_RE.match(host):
        raise ValueError(_DOMAIN_HELP)
    return host


def resolve_domain(value):
    """A domain, a link of the website or a spyfu.com page link -> the
    domain as the site writes it: 'https://www.Nike.com/w/shoes' -> 'nike.com'."""
    host, _, parsed = _split(value)
    if host in _SPYFU_HOSTS and parsed.query:
        host, _, _ = _split(_spyfu_query(parsed))
    return _checked_host(_bare(host))


def resolve_target(value):
    """What the organic keyword list is asked for: a domain ('nike.com'), a
    subdomain ('about.nike.com'), a page ('www.nike.com/w/shoes-y7ok') or a
    path prefix ('nike.com/jordan'). A link loses its scheme; a link that is
    only the home page is the domain."""
    host, rest, parsed = _split(value)
    if host in _SPYFU_HOSTS and parsed.query:
        return resolve_target(_spyfu_query(parsed))
    _checked_host(_bare(host))
    if rest in ("", "/"):
        return _bare(host)
    return host + rest


def target_domain(target):
    """The domain a target belongs to: 'www.nike.com/w/shoes-y7ok' -> 'nike.com'."""
    return _bare(re.split(r"[/?]", target, maxsplit=1)[0])


def is_same_site(domain, other):
    """True when `other` is `domain` or one of its subdomains."""
    return other == domain or other.endswith("." + domain)


# ---- keywords -------------------------------------------------------------------------

MAX_KEYWORD_LENGTH = 200


def resolve_keyword(value):
    """A keyword, or a spyfu.com page link of one
    (…/keyword/overview?query=running%20shoes) -> the keyword in lower
    case with single spaces, the way the site matches it."""
    value = (value or "").strip()
    if re.match(r"^https?://", value, re.I):
        parsed = urlparse(value)
        if (parsed.hostname or "").lower() not in _SPYFU_HOSTS:
            raise ValueError("Must be a keyword, or a spyfu.com page link of the keyword.")
        value = _spyfu_query(parsed)
    value = " ".join(value.lower().split())
    if not value:
        raise ValueError("Must be a keyword.")
    if len(value) > MAX_KEYWORD_LENGTH:
        raise ValueError(f"A keyword has at most {MAX_KEYWORD_LENGTH} characters.")
    return value


# ---- the site's page links ------------------------------------------------------------

def domain_link(domain):
    return f"{SITE}/overview/domain?query={quote(domain, safe='')}"


def keyword_link(keyword):
    return f"{SITE}/keyword/overview?query={quote(keyword, safe='')}"


def website_of(domain):
    return f"https://{domain}"


def page(path, query=None):
    """A page of the site, as the referer of the calls that page makes."""
    return f"{SITE}{path}" + (f"?query={quote(query, safe='')}" if query else "")


# ---- list types: the request value -> the site's call or token ---------------------------

ORGANIC_TYPES = {
    "most_valuable": "GetMostValuableKeywords",
    "newly_ranked": "GetNewlyRankedKeywords",
    "gained_ranks": "GetGainedRanksKeywords",
    "lost_ranks": "GetLostRanksKeywords",
    "gained_clicks": "GetGainedClicksKeywords",
    "lost_clicks": "GetLostClicksKeywords",
    "just_made_first_page": "GetJustMadeItKeywords",
    "just_fell_off_first_page": "GetJustFellOffKeywords",
    "almost_first_page": "GetAlmostThereKeywords",
}
PAID_TYPES = {"top": "GetMostSuccessfulKeywords", "new": "GetNewKeywords"}
RELATED_TYPES = {
    "similar": "GetPhraseMatchedKeywords",
    "questions": "GetQuestionKeywords",
    "also_buys_ads_for": "GetAlsoBuysAdsForKeywords",
    "also_ranks_for": "GetAlsoRanksForKeywords",
    "transactional": "GetTransactionKeywords",
}
HISTORY_TYPES = {
    "new": "NewKeywords",
    "lost": "NoLongerRanks",
    "gained_ranks": "GainedRanks",
    "lost_ranks": "LostRanks",
    "gained_clicks": "GainedClicks",
    "lost_clicks": "LostClicks",
    "most_valuable": "MostValuable",
    "fell_from_top_10": "FellFromTop10",
    "made_top_10": "MadeTheTop10",
}
# The eleven lists of the domain's organic overview, by the site's name.
TOP_LIST_NAMES = {
    "MostValuable": "most_valuable",
    "NewlyRanked": "newly_ranked",
    "GainedRanks": "gained_ranks",
    "LostRanks": "lost_ranks",
    "GainedClicks": "gained_clicks",
    "LostClicks": "lost_clicks",
    "JustMadeIt": "just_made_first_page",
    "JustFellOff": "just_fell_off_first_page",
    "AlmostThere": "almost_first_page",
    "PageOne": "first_page",
    "PastPageOne": "past_first_page",
}
# The kinds of linking page the backlink lists filter on: the site's own filter list (its script,
# 2026-12-07: blog, news, affiliate, forum, govedu, directory). The counts block names one more kind,
# "uncategorized" (a page of no other kind), which no filter reads: linkTypesCsv=["uncategorized"]
# answered no rows for nike.com while the counts said 167,779 (2026-12-07).
BACKLINK_TYPES = {"affiliate": "affiliate", "blog": "blog", "directory": "directory", "forum": "forum",
                  "news": "news", "gov_edu": "govedu"}
# The kinds the counts block names -> their names in the answer. It counts directory pages under
# "uncategorized".
BACKLINK_TYPE_NAMES = {"affiliate": "affiliate", "blog": "blog", "forum": "forum", "news": "news",
                       "govedu": "gov_edu", "uncategorized": "other"}
GAP_TYPES = ("shared", "missing", "exclusive")

# ---- sort tokens: the request value -> the row field the site sorts by ----------------------

ORGANIC_SORTS = {
    "seo_clicks": "seoClicks",
    "seo_clicks_change": "seoClicksChange",
    "search_volume": "searchVolume",
    "rank": "rank",
    "rank_change": "rankChange",
    "ranking_difficulty": "rankingDifficulty",
    "cost_per_click": "broadCostPerClick",
    "cost_per_click_exact": "exactCostPerClick",
    "total_monthly_clicks": "totalMonthlyClicks",
    "paid_competitors": "paidCompetitors",
    "mobile_share": "percentMobileSearches",
    "keyword": "term",
}
PAID_SORTS = {
    "search_volume": "searchVolume",
    "live_search_volume": "liveSearchVolume",
    "ranking_difficulty": "rankingDifficulty",
    "cost_per_click": "broadCostPerClick",
    "monthly_cost": "broadMonthlyCost",
    "monthly_cost_exact": "exactMonthlyCost",
    "total_monthly_clicks": "totalMonthlyClicks",
    "paid_competitors": "paidCompetitors",
}
RELATED_SORTS = {
    "search_volume": "searchVolume",
    "ranking_difficulty": "rankingDifficulty",
    "cost_per_click": "broadCostPerClick",
    "total_monthly_clicks": "totalMonthlyClicks",
    "paid_competitors": "paidCompetitors",
    "mobile_share": "percentMobileSearches",
    "ranking_homepages": "rankingHomepages",
}
BACKLINK_SORTS = {
    "domain_strength": "domainStrength",
    "domain_monthly_clicks": "domainMonthlyOrganicClicks",
    "page_monthly_clicks": "pageMonthlyOrganicClicks",
    "ranked_keywords": "rankedKeywords",
    "outbound_links": "numOutboundLinks",
}
HISTORY_SORTS = {
    "search_volume": "searchVolume",
    "end_rank": "endRank",
    "start_rank": "startRank",
    "rank_change": "rankChange",
    "end_clicks": "endClicks",
    "clicks_change": "clicksChange",
}
SORT_ORDERS = {"desc": "descending", "asc": "ascending"}

# ---- filters: what the site's own filter panel sends --------------------------------------

# The request name of a min_ / max_ pair -> the field the list filters on.
ORGANIC_RANGES = {"search_volume": "searchVolume", "rank": "rank", "ranking_difficulty": "rankingDifficulty",
                  "cost_per_click": "broadCostPerClick", "seo_clicks": "seoClicks"}
PAID_RANGES = {"search_volume": "searchVolume", "ranking_difficulty": "rankingDifficulty",
               "cost_per_click": "broadCostPerClick", "monthly_cost": "broadMonthlyCost"}
RELATED_RANGES = {"search_volume": "searchVolume", "word_count": "keywordCount"}
HISTORY_RANGES = {"search_volume": "searchVolume", "end_rank": "endRank"}
# The field that holds the words a keyword must have: the organic list names it differently.
ORGANIC_INCLUDE_FIELD = "porter"
INCLUDE_FIELD = "keywordPorter"


def range_facets(names, values):
    """The site's range filters for the min_<name> / max_<name> values a
    request carries: [{"field", "min", "max"}], a bound that was not given
    left out (the lists accept one bound alone)."""
    ranges = []
    for name, field in names.items():
        low, high = values.get(f"min_{name}"), values.get(f"max_{name}")
        if low is None and high is None:
            continue
        entry = {"field": field}
        if low is not None:
            entry["min"] = _plain_number(low)
        if high is not None:
            entry["max"] = _plain_number(high)
        ranges.append(entry)
    return ranges


def _plain_number(value):
    """1000.0 -> 1000 (the page sends whole bounds as integers); 2.5 stays."""
    return int(value) if float(value).is_integer() else value


def term_facets(include_field, include=None, include_all=False, exclude=None, link_contains=None):
    """The site's word filters: keywords without `exclude`, keywords with
    any (or all) of `include`, and, on the organic list, keywords whose
    ranking page link contains one of `link_contains`."""
    terms = []
    if exclude:
        terms.append({"field": "keyword", "excluded": list(exclude)})
    if include:
        terms.append({"field": include_field, "included": list(include), "includeAnyTerm": not include_all})
    if link_contains:
        terms.append({"field": "topRankedUrl", "included": list(link_contains), "includeAnyTerm": True})
    return terms


def facets(ranges=None, terms=None):
    return {"ranges": list(ranges or []), "terms": list(terms or [])}


# ---- months ---------------------------------------------------------------------------

def month_token(value):
    """'2026-11' -> '202611', the way the ranking history writes a month."""
    return value.replace("-", "")


def months_before(month, count):
    """The 'YYYY-MM' that lies `count` months before the 'YYYY-MM' given."""
    year, number = int(month[:4]), int(month[5:7])
    index = year * 12 + (number - 1) - count
    return f"{index // 12:04d}-{index % 12 + 1:02d}"
