"""SpyFu transport: plain curl_cffi with chrome TLS on the JSON calls the
site's own pages make. No browser, no login, no cookie and no token. One
session per request thread on the exit config.SPYFU_EXIT names (the
server's own IP in production: it passed every call, pod probe
2026-12-05); a retryable failure drops the session, so the retry rides a
fresh connection.

Every call lives under https://www.spyfu.com/NsaApi/ and answers JSON.
What the calls need and how they fail (measured 2026-12-05, about 600
requests, no challenge met):

  referer        must be present. Without it a list answers HTTP 200 with
                 no rows. Each call sends the link of the page that makes it.
  x-csrf-token   the pages send one; the calls answer the same without it,
                 so none is sent.
  countryCode    on every call. A missing or unknown code answers 400
                 "Bad Request"; "GB" answers the site's 500 page ("UK" is
                 the code).
  rows           a signed-out visitor gets 5 rows per call from the keyword,
                 backlink, keyword-gap and ranking-history lists whatever
                 pageSize says; startingRow pages them up to row 10,000.
                 The ad recommendations and the bulk calls honour pageSize.
  past the end   startingRow above 10,000 answers no rows on the keyword
                 lists and the site's 500 page on backlinks and the ranking
                 history, so the endpoints never ask for one.
  not found      four ways: {"domain": "", "domainStats": []} from the
                 stats, HTTP 204 with no body from the competitor calls,
                 termId "0" with nulls from the keyword stats, and a list
                 with no rows and a total of 0.
  wrong token    a sort or filter field the list does not know answers the
                 site's 500 page (HTML): the schemas only let known ones in.
  pace           most calls answer in about a second, a few take 8-30 s,
                 one in forty timed out: a timeout is retried.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  SpyfuUpstreamError  transport failure / 5xx / unexpected body   retryable
  SpyfuBlocked        401 / 403 / 429 / a challenge page          retryable
  SpyfuBadRequest     the site rejected the parameters (400)      never retried
  SpyfuNotFound       no such domain or keyword                   never retried
"""
import json
import threading

import config
import egress
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import pages, retry, sessions
from spyfu import refs
from spyfu.refs import SITE

IMPERSONATE = "chrome"
API = SITE + "/NsaApi"

# What the pages send with a data call (samples/calls/*.request.json,
# 2026-12-05). The session adds user-agent, sec-ch-ua, accept-encoding and
# the exit's language; the referer is the page of the call.
GET_HEADERS = {
    "accept": "application/json, text/plain, */*",
    "priority": "u=1, i",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
}
POST_HEADERS = {
    "accept": "application/json, text/plain, */*",
    "content-type": "application/json;charset=UTF-8",
    "origin": SITE,
    "priority": "u=1, i",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
}


class SpyfuUpstreamError(UpstreamError):
    """Transport failure, 5xx or an unexpected payload — retryable."""


class SpyfuBlocked(SpyfuUpstreamError, Blocked):
    """401 / 403 / 429, or a page where JSON was expected — retryable."""


class SpyfuBadRequest(BadRequest):
    """The site rejected the parameters (HTTP 400) — never retried."""


class SpyfuNotFound(NotFound):
    """No such domain or keyword — never retried."""


# ---- sessions ------------------------------------------------------------------------

# One curl session per thread (a curl handle must not be shared across
# threads). The calls are stateless: no cookie or token is carried.
_local = threading.local()


def _session():
    return sessions.thread_session(
        _local, lambda: egress.exit_session(config.SPYFU_EXIT, impersonate=IMPERSONATE))


def _drop_session():
    """Close the thread's session so the retry rides a fresh connection / exit."""
    sessions.drop(_local)


def _retrying(fn):
    """fn() under the shared retry policy: only SpyfuUpstreamError (Blocked
    included) is retried; NotFound and BadRequest surface at once."""
    return retry.run(fn, config, SpyfuUpstreamError, lambda e: _drop_session())


# ---- one request ---------------------------------------------------------------------

def _read(resp, label, empty):
    """The decoded JSON of a 200. A status listed in `empty` answers None
    (the competitor calls say 204 for a domain they do not know)."""
    status = resp.status_code
    if status in empty:
        return None
    text = resp.text or ""
    if pages.is_challenged(status, resp.headers, text):
        raise SpyfuBlocked(f"challenge page for {label}")
    if status == 400:
        raise SpyfuBadRequest(f"SpyFu rejected the request for {label}")
    if status in (401, 403, 429):
        raise SpyfuBlocked(f"HTTP {status} for {label}")
    if status != 200:
        raise SpyfuUpstreamError(f"HTTP {status} for {label}")
    try:
        return json.loads(text)
    except ValueError:
        raise SpyfuBlocked(f"non-JSON answer for {label}: {text[:120]!r}")


def _get(path, params, referer, label, empty=()):
    def once():
        try:
            resp = _session().get(API + path, params=params, headers={**GET_HEADERS, "referer": referer},
                                  timeout=config.SPYFU_TIMEOUT)
        except Exception as e:
            raise SpyfuUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
        return _read(resp, label, empty)
    return _retrying(once)


def _post(path, body, referer, label, empty=()):
    data = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    def once():
        try:
            resp = _session().post(API + path, data=data, headers={**POST_HEADERS, "referer": referer},
                                   timeout=config.SPYFU_TIMEOUT)
        except Exception as e:
            raise SpyfuUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
        return _read(resp, label, empty)
    return _retrying(once)


def _dict(payload, label):
    if not isinstance(payload, dict):
        raise SpyfuUpstreamError(f"unexpected payload for {label}: {str(payload)[:120]!r}")
    return payload


def _list(payload, label):
    if not isinstance(payload, list):
        raise SpyfuUpstreamError(f"unexpected payload for {label}: {str(payload)[:120]!r}")
    return payload


def _rows(payload, key, label):
    """A list answer: an object whose `key` holds the rows."""
    payload = _dict(payload, label)
    if not isinstance(payload.get(key), list):
        raise SpyfuUpstreamError(f"{label} answered no `{key}`: {str(payload)[:120]!r}")
    return payload


# ---- domains: stats, competitors -----------------------------------------------------

def fetch_domain_stats(domain, country):
    """Every month the site has for a domain (oldest first); an unknown
    domain answers {"domain": "", "domainStats": []}."""
    label = f"stats of {domain}"
    return _rows(_get("/DomainStats/getDomainStatsForAllTime", {"domain": domain, "countryCode": country},
                      refs.page("/overview/domain", domain), label), "domainStats", label)


def fetch_bulk_domain_stats(domains, country):
    """The latest month of many domains in one call: a list in the order
    asked, a repeated or folded domain once, an unknown one with domain ""."""
    return _list(_post("/DomainStats/GetBulkLatestDomainStats", {"domains": list(domains), "countryCode": country},
                       refs.page("/keyword/serp-analysis", domains[0]), f"stats of {len(domains)} domains"),
                 "bulk domain stats")


def fetch_primary_geo(domain, country):
    """How many keywords the domain ranks for in each of the 32 countries."""
    return _list(_get("/DomainStats/GetDomainPrimaryGeo", {"domain": domain, "countryCode": country},
                      refs.page("/overview/domain", domain), f"countries of {domain}"), "countries")


def fetch_top_competitors(domain, country):
    """The five closest organic and paid competitors; None for an unknown domain (204)."""
    return _get("/Competitors/GetPaidAndOrganicTopCompetitors", {"domain": domain, "countryCode": country},
                refs.page("/overview/domain", domain), f"competitors of {domain}", empty=(204,))


def fetch_paid_competitor_previews(domain, country):
    """The paid competitors with their size; None for a domain without any (204)."""
    return _get("/Competitors/GetPaidCompetitorPreviews", {"domain": domain, "countryCode": country},
                refs.page("/ppc/overview/domain", domain), f"paid competitors of {domain}", empty=(204,))


def fetch_organic_movement(domain, country):
    """How many keywords the domain newly ranks for, gained and lost ranks on."""
    return _list(_get("/Serp/GetOrganicDomainOverviewKeywordStats", {"query": domain, "countryCode": country},
                      refs.page("/overview/domain", domain), f"keyword movement of {domain}"), "keyword movement")


def fetch_organic_totals(domain, country):
    """The organic totals of the domain, with the change in clicks."""
    return _dict(_get("/Serp/GetSeoOverviewKeywordStats", {"query": domain, "countryCode": country},
                      refs.page("/seo/overview/domain", domain), f"organic totals of {domain}"), "organic totals")


def fetch_domain_search(query, country):
    """Up to 20 domains whose name matches the words of `query`."""
    return _list(_get("/DomainName/Search", {"query": query, "countryCode": country},
                      SITE + "/", f"domain search {query!r}"), "domain search")


def fetch_domain_suggestions(query):
    return _list(_get("/suggest/getdomainsuggestions", {"query": query}, SITE + "/",
                      f"domain suggestions {query!r}"), "domain suggestions")


# ---- domains: keyword lists ----------------------------------------------------------

def fetch_keyword_lists(target, country):
    """The eleven organic lists of a domain, five rows each, in one call."""
    return _list(_get("/Serp/GetAllOrganicKeywordLists", {"query": target, "countryCode": country},
                      refs.page("/seo/overview/domain", target), f"keyword lists of {target}"), "keyword lists")


def fetch_organic_keywords(call, target, country, starting_row, facets, sort_by=None, sort_order="descending",
                           exclude_homepage=False, adult="exclude"):
    """Five rows of one organic keyword list (`call` is the site's call
    name, refs.ORGANIC_TYPES), from `starting_row` on."""
    body = {
        "facets": facets,
        "competitors": [],
        "query": target,
        "sortOrder": sort_order,
        "startingRow": starting_row,
        "pageSize": 50,
        "adultFilter": adult == "exclude",
        "onlyAdultKeywords": adult == "only",
        "groups": [],
        "excludeHomepageKeywords": bool(exclude_homepage),
        "countryCode": country,
    }
    if sort_by:
        body["sortBy"] = sort_by
    label = f"organic keywords of {target}"
    return _rows(_post(f"/Serp/{call}", body, refs.page("/seo/keywords/domain", target), label), "keywords", label)


def fetch_paid_keywords(call, domain, country, starting_row, facets, sort_by=None, sort_order="descending"):
    """Five rows of a paid keyword list (refs.PAID_TYPES), from `starting_row` on."""
    body = {
        "query": domain,
        "facets": facets,
        "sortOrder": sort_order,
        "startingRow": starting_row,
        "pageSize": 50,
        "adultFilter": True,
        "onlyAdultKeywords": False,
        "groups": [],
        "isOverview": False,
        "countryCode": country,
    }
    if sort_by:
        body["sortBy"] = sort_by
    label = f"paid keywords of {domain}"
    return _rows(_post(f"/PaidKeyword/{call}", body, refs.page("/ppc/keywords/domain", domain), label),
                 "keywords", label)


def fetch_ranking_history(domain, country, starting_row, history_type, start, end, facets, sort_by=None,
                          sort_order="descending"):
    """Five keywords of a domain's ranking history between two months
    ("YYYYMM" texts: the site rejects numbers), from `starting_row` on."""
    body = {
        "domain": domain,
        "startDate": start,
        "endDate": end,
        "facets": facets,
        "queryType": history_type,
        "startingRow": starting_row,
        "pageSize": 50,
        "groups": [],
        "countryCode": country,
    }
    if sort_by:
        body.update({"sortBy": sort_by, "sortOrder": sort_order})
    label = f"ranking history of {domain}"
    return _rows(_post("/OrganicHistory/GetHistoricRankingsForDomain", body,
                       refs.page("/seo/ranking-history/domain", domain), label), "keywords", label)


def fetch_keyword_gap(search, included, excluded, is_overlap, questions, country, starting_row):
    """Five keywords the `included` domains rank for (all of them when
    `is_overlap`) and the `excluded` ones do not; search is "organic" or "paid"."""
    body = {"excludedDomains": list(excluded), "facets": refs.facets(), "groups": [], "includedDomains": list(included)}
    if search == "organic":
        body.update({"isContentIdeas": False, "isTransactionalIntent": False, "isOverlap": is_overlap,
                     "isQuestions": bool(questions)})
    else:
        body["isOverlap"] = is_overlap
    body.update({"pageSize": 50, "startingRow": starting_row, "sortBy": "", "sortOrder": "descending",
                 "adultFilter": True, "onlyAdultKeywords": False, "countryCode": country})
    call = "GetOrganicKombatKeywords" if search == "organic" else "GetPaidKombatKeywords"
    referer = refs.page("/seo/kombat" if search == "organic" else "/ppc/kombat", included[0])
    label = f"keyword gap of {', '.join(included)}"
    return _rows(_post(f"/KeywordKombat/{call}", body, referer, label), "keywords", label)


def fetch_ad_recommendations(domain, competitors, country, starting_row, page_size):
    """Keywords the competitors buy and the domain does not; this call
    honours pageSize."""
    body = {"competitorsCsv": ",".join(competitors), "query": domain, "pageSize": page_size,
            "startingRow": starting_row, "searchType": "Domain", "countryCode": country}
    label = f"ad recommendations for {domain}"
    return _rows(_post("/GoogleAdsAdvisor/GetBuyingRecommendations", body,
                       refs.page("/ppc/adwords-advisor/domain", domain), label), "recommendations", label)


# ---- backlinks -----------------------------------------------------------------------

def fetch_backlinks(query, country, starting_row, of_keyword=False, link_types=(), sort_by=None,
                    sort_order="descending", exclude_domains=(), words=(), links_to=(), not_links_to=()):
    """Five backlinks of a domain, or of the pages that rank for a keyword
    (`of_keyword`), from `starting_row` on. A keyword the site does not
    know answers no rows. `words` keeps the pages that have one of them in
    their link or text ("roster" also found pages without it in the link,
    "8165", a number of a link, found none; 2026-12-05)."""
    body = {
        "query": query,
        "pageSize": 20,
        "startingRow": starting_row,
        "filteredBacklinkDomainsCsv": list(exclude_domains),
        "filteredKeywordsCsv": list(words),
        "filteredUrlDomainsCsv": list(not_links_to),
        "linkTypesCsv": list(link_types),
        "requiredUrlDomainsCsv": list(links_to),
        "countryCode": country,
    }
    if sort_by:
        body.update({"sortBy": sort_by, "sortOrder": sort_order})
    call, path = ("GetKeywordSearch", "/keyword/backlinks") if of_keyword else ("GetUrlSearch", "/seo/backlinks/domain")
    label = f"backlinks of {query!r}"
    return _rows(_post(f"/Backlink/{call}", body, refs.page(path, query), label), "backlinks", label)


# ---- ads -----------------------------------------------------------------------------

def fetch_domain_ads(domain, country, starting_row, page_size, text=None):
    """The keywords a domain bought ads on, with the ads shown on each. A
    signed-out visitor can read the first three keywords of a call; the
    rest say "log in to see all results"."""
    params = {"adIds": "", "filter": text or "", "pageSize": page_size, "sort": "best",
              "startingRow": starting_row, "query": domain, "countryCode": country}
    label = f"ads of {domain}"
    return _rows(_get("/CloudAdHistory/GetDomainAdHistory", params, refs.page("/ppc/ad-history/domain", domain), label),
                 "keywords", label)


def fetch_paid_serps(term_id, country, keyword):
    """The ads seen on a keyword's result page (the term id comes from the
    keyword stats; id 0 would answer ads of other keywords)."""
    return _list(_get("/Serp/GetAllPaidSerpsByTermId", {"termId": term_id, "countryCode": country},
                      refs.page("/keyword/serp-analysis", keyword), f"ads of {keyword!r}"), "keyword ads")


def fetch_keyword_advertisers(keyword, country):
    """Every domain that bought the keyword (plain names); [] when none."""
    body = {"query": keyword, "pagesize": 10, "isOverview": False, "countryCode": country}
    return _list(_post("/RelatedKeyword/GetKeywordAdvertiserDomains", body,
                       refs.page("/keyword/serp-analysis", keyword), f"advertisers of {keyword!r}"), "advertisers")


# ---- keywords ------------------------------------------------------------------------

def fetch_keyword_stats(keyword, country):
    """One keyword's numbers; a keyword the site does not know answers
    termId "0" and nulls."""
    params = {"country": country, "query": keyword, "countryCode": country}
    return _dict(_get("/RelatedKeyword/GetKeywordStats", params, refs.page("/keyword/overview", keyword),
                      f"keyword {keyword!r}"), "keyword stats")


def fetch_keywords_bulk(keywords, country):
    """The numbers of many keywords in one call (it honours pageSize), with
    the list of those the site does not know."""
    body = {"keywords": list(keywords), "sortOrder": "descending", "startingRow": 1, "pageSize": 1000,
            "countryCode": country, "facets": refs.facets(), "includeAnyWord": False, "groups": [],
            "adultFilter": False}
    label = f"{len(keywords)} keywords"
    return _rows(_post("/RelatedKeyword/GetKeywordsByBulkSearch", body, SITE + "/keyword/bulk-upload", label),
                 "keywords", label)


def fetch_related_keywords(call, keyword, country, starting_row, facets, sort_by=None, sort_order="descending"):
    """Five rows of a related-keyword list (refs.RELATED_TYPES), from `starting_row` on."""
    body = {"facets": facets, "pageSize": 50, "query": keyword}
    if sort_by:
        body["sortBy"] = sort_by
    body.update({"sortOrder": sort_order, "startingRow": starting_row, "groups": [], "adultFilter": None,
                 "isOverview": False, "countryCode": country})
    label = f"keywords related to {keyword!r}"
    return _rows(_post(f"/RelatedKeyword/{call}", body, refs.page("/keyword/related-keywords", keyword), label),
                 "keywords", label)


def fetch_serp(term_id, country, keyword):
    """The organic result page of a keyword, by its term id (the call does
    not read a keyword text)."""
    label = f"result page of {keyword!r}"
    return _rows(_get("/Serp/GetSerpAnalysisOverview", {"termId": term_id, "countryCode": country},
                      refs.page("/keyword/serp-analysis", keyword), label), "serpAnalysisKeywords", label)


def fetch_keyword_history(keyword, domains, country):
    """The monthly rank of each domain on a keyword; a domain that never
    ranked is left out, an unknown keyword answers []."""
    body = {"keyword": keyword, "domains": list(domains), "countryCode": country}
    return _list(_post("/OrganicHistory/GetHistoricRankingsForDomainsOnKeyword", body,
                       refs.page("/keyword/ranking-history", keyword), f"ranking history of {keyword!r}"),
                 "keyword ranking history")


def fetch_keyword_suggestions(query):
    return _list(_get("/suggest/getkeywordsuggestions", {"query": query}, SITE + "/",
                      f"keyword suggestions {query!r}"), "keyword suggestions")
