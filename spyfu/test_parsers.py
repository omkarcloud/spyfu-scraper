"""Offline tests for the SpyFu parsers, reference resolvers and value helpers.

    python -m pytest spyfu/test_parsers.py -q

Fixtures are www.spyfu.com's raw JSON answers captured 2026-12-05, signed
out (spyfu/fixtures/): a large domain (nike.com), a small one (omkar.cloud),
a domain and a keyword the site does not know, a list asked past its end,
and the keyword "running shoes". No network.
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spyfu import parsers as P, refs  # noqa: E402

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
KEYWORD_LINK = "https://www.spyfu.com/keyword/overview?query="
DOMAIN_LINK = "https://www.spyfu.com/overview/domain?query="


def fixture(name):
    opener = gzip.open if name.endswith(".gz") else open
    with opener(os.path.join(FX, name), "rt", encoding="utf-8") as f:
        return json.load(f)


def keys_of(rows):
    """The key set every row of a list shares (a parser gives every row every key)."""
    sets = {frozenset(row) for row in rows}
    assert len(sets) == 1, sets
    return set(next(iter(sets)))


# ---- refs -------------------------------------------------------------------------------

@pytest.mark.parametrize("value,expected", [
    ("nike.com", "nike.com"),
    ("NIKE.com", "nike.com"),
    ("www.nike.com", "nike.com"),
    ("https://www.nike.com/w/shoes-y7ok?x=1", "nike.com"),
    ("http://shop.nike.com", "shop.nike.com"),
    ("https://www.spyfu.com/overview/domain?query=nike.com", "nike.com"),
    ("https://www.spyfu.com/seo/keywords/domain?query=omkar.cloud&c=US", "omkar.cloud"),
])
def test_resolve_domain(value, expected):
    assert refs.resolve_domain(value) == expected


@pytest.mark.parametrize("value", ["", "nike", "not a domain", "a b.com", "-nike.com", "nike.c", "x" * 301,
                                   "https://www.spyfu.com/overview/domain?c=US"])
def test_resolve_domain_rejects(value):
    with pytest.raises(ValueError):
        refs.resolve_domain(value)


@pytest.mark.parametrize("value,expected", [
    ("Running  Shoes", "running shoes"),
    ("  nike ", "nike"),
    ("https://www.spyfu.com/keyword/overview?query=running%20shoes", "running shoes"),
])
def test_resolve_keyword(value, expected):
    assert refs.resolve_keyword(value) == expected


@pytest.mark.parametrize("value", ["", "   ", "x" * 201, "https://www.nike.com/w/shoes",
                                   "https://www.spyfu.com/keyword/overview"])
def test_resolve_keyword_rejects(value):
    with pytest.raises(ValueError):
        refs.resolve_keyword(value)


def test_resolve_target_keeps_a_page_or_path():
    assert refs.resolve_target("nike.com") == "nike.com"
    assert refs.resolve_target("https://www.nike.com/") == "nike.com"
    assert refs.resolve_target("about.nike.com") == "about.nike.com"
    assert refs.resolve_target("https://www.nike.com/w/shoes-y7ok") == "www.nike.com/w/shoes-y7ok"
    assert refs.resolve_target("nike.com/jordan") == "nike.com/jordan"
    assert refs.resolve_target("https://www.spyfu.com/seo/keywords/domain?query=nike.com") == "nike.com"
    assert refs.target_domain("www.nike.com/w/shoes-y7ok") == "nike.com"
    assert refs.target_domain("about.nike.com") == "about.nike.com"
    # A link without a path keeps its query: the domain ends where the query starts.
    assert refs.target_domain(refs.resolve_target("https://www.nike.com?utm_source=x")) == "nike.com"
    assert refs.target_domain("nike.com?x=1") == "nike.com"
    with pytest.raises(ValueError):
        refs.resolve_target("not a domain")


def test_links():
    assert refs.domain_link("nike.com") == DOMAIN_LINK + "nike.com"
    assert refs.keyword_link("running shoes") == KEYWORD_LINK + "running%20shoes"
    assert refs.website_of("nike.com") == "https://nike.com"
    assert refs.is_same_site("nike.com", "nike.com") and refs.is_same_site("nike.com", "about.nike.com")
    assert not refs.is_same_site("about.nike.com", "nike.com")
    assert not refs.is_same_site("nike.com", "adidas.com")


def test_countries_and_currency():
    assert len(refs.COUNTRIES) == 32
    assert refs.COUNTRY_CHOICES["us"] == "US"
    assert refs.COUNTRY_CHOICES["uk"] == "UK" and refs.COUNTRY_CHOICES["gb"] == "UK"
    assert refs.currency_of("US") == "USD"
    assert refs.currency_of("DE") is None


def test_month_tokens():
    assert refs.month_token("2026-11") == "202611"
    assert refs.months_before("2026-11", 12) == "2025-11"
    assert refs.months_before("2026-01", 1) == "2025-12"


def test_range_facets_send_whole_bounds_as_ints():
    built = refs.range_facets(refs.ORGANIC_RANGES, {"min_search_volume": 1000.0, "max_search_volume": None,
                                                    "min_cost_per_click": 0.5, "max_cost_per_click": 2.0})
    assert built == [{"field": "searchVolume", "min": 1000}, {"field": "broadCostPerClick", "min": 0.5, "max": 2}]
    assert isinstance(built[0]["min"], int)
    assert refs.range_facets(refs.ORGANIC_RANGES, {}) == []


def test_term_facets():
    assert refs.term_facets(refs.INCLUDE_FIELD) == []
    assert refs.term_facets(refs.ORGANIC_INCLUDE_FIELD, ["shoes", "run"], True, ["kids"], ["/w/"]) == [
        {"field": "keyword", "excluded": ["kids"]},
        {"field": "porter", "included": ["shoes", "run"], "includeAnyTerm": False},
        {"field": "topRankedUrl", "included": ["/w/"], "includeAnyTerm": True}]
    assert refs.facets() == {"ranges": [], "terms": []}


# ---- value helpers ----------------------------------------------------------------------

def test_month_of():
    assert P.month_of({"dateString": "202611", "month": 11, "year": 2026}) == "2026-11"
    assert P.month_of("20261001") == "2026-10-01"
    assert P.month_of("202611") == "2026-11"
    assert P.month_of(None) is None
    assert P.month_of({"dateString": ""}) is None
    assert P.month_of("0") is None


def test_iso_time():
    assert P.iso_time("2020-10-06T05:27:58.5425191Z") == "2020-10-06T05:27:58Z"
    assert P.iso_time("2020-10-06T05:27:58") == "2020-10-06T05:27:58"
    assert P.iso_time("0001-01-01T00:00:00") is None
    assert P.iso_time(None) is None


def test_decimal_and_share():
    assert P.decimal(32.0) == 32 and isinstance(P.decimal(32.0), int)
    assert P.decimal(14.507) == 14.51
    assert P.decimal(None) is None
    assert P.share(0.47821) == 0.4782
    assert P.share(None) is None


def test_text_list():
    assert P.text_list("Images,People Also Ask") == ["Images", "People Also Ask"]
    assert P.text_list("") == [] and P.text_list(None) == []


def test_ad_text_unescapes_the_site_markdown():
    assert P.ad_text("Running \\& Fitness") == "Running & Fitness"
    assert P.ad_text("Line one\\nLine two") == "Line one\nLine two"
    assert P.ad_text("[Shop New Arrivals](#) · [Deals](#)") == "Shop New Arrivals · Deals"
    assert P.ad_text(None) is None


# ---- domain stats -----------------------------------------------------------------------

def test_domain_history_large_domain():
    raw = fixture("domain_stats_nike.json")
    assert P.stats_domain(raw) == "nike.com"
    months = P.parse_domain_history(raw)
    assert len(months) == 246
    assert months[0] == {
        "month": "2006-06",
        "organic": {"keywords": 9283, "monthly_clicks": 19610, "monthly_value": 4409.68, "average_rank": 17.1},
        "paid": {"keywords": 6961, "monthly_clicks": 156417, "monthly_budget": 189742.16, "average_ad_rank": 11.3},
        "domain_strength": 39, "has_data": True}
    assert [m["month"] for m in months] == sorted(m["month"] for m in months)
    latest = P.latest_month(months)
    assert latest["month"] == "2026-11"
    assert latest["organic"]["keywords"] == 3729000 and latest["paid"]["monthly_budget"] == 1362000
    assert latest["domain_strength"] == 70
    keys_of(months)


def test_domain_history_small_domain():
    raw = fixture("domain_stats_small_domain.json")
    assert P.stats_domain(raw) == "omkar.cloud"
    months = P.parse_domain_history(raw)
    assert len(months) == 44 and months[0]["month"] == "2023-04"
    latest = P.latest_month(months)
    assert latest["organic"] == {"keywords": 52, "monthly_clicks": 20, "monthly_value": 962.7, "average_rank": 33.2}
    assert latest["paid"] == {"keywords": 2, "monthly_clicks": 0, "monthly_budget": 13.47, "average_ad_rank": 2}


def test_domain_history_unknown_domain():
    raw = fixture("domain_stats_unknown.json")
    assert P.stats_domain(raw) is None
    assert P.parse_domain_history(raw) == []
    assert P.latest_month([]) is None
    assert P.stats_domain(None) is None and P.parse_domain_history(None) == []


def test_latest_month_skips_months_without_data():
    months = [P.parse_month_stats({"searchDate": {"dateString": "202610"}, "hasData": True}),
              P.parse_month_stats({"searchDate": {"dateString": "202611"}, "hasData": False})]
    assert P.latest_month(months)["month"] == "2026-10"
    assert P.latest_month(months[1:])["month"] == "2026-11"
    empty = P.parse_month_stats({})
    assert empty["month"] is None and empty["organic"]["keywords"] is None and empty["has_data"] is None


def test_competitors_large_domain():
    previews = fixture("paid_competitor_previews_nike.json")
    out = P.parse_competitors(fixture("top_competitors_nike.json"), previews, "nike.com")
    assert len(out["organic_competitors"]) == 5 and len(out["paid_competitors"]) == 5
    assert out["organic_competitors"][0] == {
        "domain": "footlocker.com", "link": DOMAIN_LINK + "footlocker.com", "common_keywords": 23877,
        "overlap_score": 0.019991}
    assert out["paid_competitors"][0]["domain"] == "dickssportinggoods.com"
    # The previews hold the domain itself as one of their five rows: it is left out.
    assert len(previews) == 5 and len(out["largest_paid_competitors"]) == 4
    assert out["largest_paid_competitors"][0] == {
        "domain": "amazon.com", "link": DOMAIN_LINK + "amazon.com", "common_keywords": 17756,
        "overlap_score": 0.000132, "paid_keywords": 9007000, "monthly_budget": 80270000, "monthly_clicks": 166300000}
    for rows in out.values():
        assert all(row["domain"] != "nike.com" for row in rows)
    # The calls read a subdomain as its root domain: asked for shop.nike.com, the nike.com row is the domain itself.
    sub = P.parse_competitors(fixture("top_competitors_nike.json"), previews, "shop.nike.com")
    assert [row["domain"] for row in sub["largest_paid_competitors"]] == [
        "amazon.com", "kohls.com", "dickssportinggoods.com", "dsw.com"]
    # A domain that only ends the same way is another site.
    other = P.parse_competitors(None, [{"domain": "nike.com"}, {"domain": "shop.nike.com"}], "notnike.com")
    assert [row["domain"] for row in other["largest_paid_competitors"]] == ["nike.com", "shop.nike.com"]


def test_competitors_small_and_unknown_domain():
    small = P.parse_competitors(fixture("top_competitors_small_domain.json"), None, "omkar.cloud")
    assert len(small["organic_competitors"]) == 5 and small["largest_paid_competitors"] == []
    keys_of(small["organic_competitors"])
    # A domain the calls do not know answers HTTP 204: fetch gives None.
    assert P.parse_competitors(None, None, "x.com") == {
        "organic_competitors": [], "paid_competitors": [], "largest_paid_competitors": []}


def test_countries():
    rows = P.parse_countries(fixture("countries_nike.json"))
    assert len(rows) == 32
    assert rows[0] == {"country": "US", "organic_keywords": 3729000, "is_primary": True}
    assert sum(1 for row in rows if row["is_primary"]) == 1
    assert {row["country"] for row in rows} == set(refs.COUNTRIES)
    assert P.parse_countries(fixture("countries_unknown.json")) == []
    assert P.parse_countries(None) == []


def test_organic_movement_and_totals():
    assert P.parse_organic_movement(fixture("organic_movement_nike.json")) == {
        "newly_ranked_keywords": 1009010, "gained_ranks_keywords": 353583, "lost_ranks_keywords": 342084}
    assert P.parse_organic_movement(fixture("organic_movement_unknown.json")) == {
        "newly_ranked_keywords": 0, "gained_ranks_keywords": 0, "lost_ranks_keywords": 0}
    assert P.parse_organic_movement(None) == {
        "newly_ranked_keywords": None, "gained_ranks_keywords": None, "lost_ranks_keywords": None}
    assert P.parse_organic_totals(fixture("organic_totals_nike.json")) == {
        "keywords": 3746314, "monthly_clicks": 6829071, "monthly_clicks_change": -35572835,
        "monthly_value": 9038769.77}
    assert P.parse_organic_totals(None) == {
        "keywords": None, "monthly_clicks": None, "monthly_clicks_change": None, "monthly_value": None}


def test_bulk_domains_leaves_out_the_unknown_one():
    raw = fixture("bulk_domains_mixed.json")
    rows = P.parse_bulk_domains(raw)
    assert len(raw) == 4 and [row["domain"] for row in rows] == ["nike.com", "adidas.com", "apple.com"]
    assert rows[0]["link"] == DOMAIN_LINK + "nike.com"
    assert rows[0]["month"] == "2026-11" and rows[0]["domain_strength"] == 70
    assert rows[0]["organic"]["keywords"] == 3729000
    keys_of(rows)
    assert P.parse_bulk_domains(None) == []


def test_domain_search_and_suggestions():
    rows = P.parse_domain_search(fixture("domain_search_nike.json"))
    assert len(rows) == 20
    assert rows[0] == {"domain": "nike.com", "link": DOMAIN_LINK + "nike.com", "organic_keywords": 51017,
                       "paid_keywords": 46607}
    assert rows[1]["domain"] == "niketalk.com" and rows[1]["paid_keywords"] == 0
    assert P.parse_domain_search(None) == []
    assert P.parse_suggestions(fixture("domain_suggestions_nik.json")) == [
        "nike.com", "nikonusa.com", "nikkei.com", "nikon.com", "nikonevents.com"]
    assert P.parse_suggestions(fixture("keyword_suggestions_running.json"))[0] == "running shoes"
    assert P.parse_suggestions(fixture("suggestions_none.json")) == []
    assert P.parse_suggestions(None) == []


# ---- keyword lists ----------------------------------------------------------------------

ORGANIC_KEYS = {"keyword", "link", "rank", "rank_change", "ranking_link", "search_volume", "ranking_difficulty",
                "seo_clicks", "seo_clicks_change", "total_monthly_clicks", "searches", "clicks", "cost_per_click",
                "monthly_cost", "paid_competitors", "ranking_homepages"}


def test_keyword_lists():
    lists = P.parse_keyword_lists(fixture("keyword_lists_nike.json"))
    assert [(entry["type"], entry["total_count"]) for entry in lists] == [
        ("just_fell_off_first_page", 32855), ("just_made_first_page", 239420), ("newly_ranked", 1009010),
        ("gained_ranks", 353583), ("lost_ranks", 342084), ("most_valuable", 3746481), ("almost_first_page", 307133),
        ("first_page", 898555), ("past_first_page", 2847926), ("gained_clicks", 41093), ("lost_clicks", 1100791)]
    assert all(len(entry["keywords"]) == 5 for entry in lists)
    assert keys_of([row for entry in lists for row in entry["keywords"]]) == ORGANIC_KEYS
    unknown = P.parse_keyword_lists(fixture("keyword_lists_unknown.json"))
    assert len(unknown) == 11
    assert all(entry["total_count"] == 0 and entry["keywords"] == [] for entry in unknown)
    assert P.parse_keyword_lists(None) == []


def test_organic_keywords_large_domain():
    out = P.parse_organic_keywords(fixture("organic_keywords_nike.json"))
    assert out["summary"] == {
        "total_count": 3746160, "unfiltered_total_count": 3746402, "adult_keywords_count": 242,
        "total_search_volume": 343342404, "total_seo_clicks": 6829066, "total_seo_clicks_change": -35572737}
    assert len(out["keywords"]) == 5 and keys_of(out["keywords"]) == ORGANIC_KEYS
    assert out["keywords"][0] == {
        "keyword": "nike shoes", "link": KEYWORD_LINK + "nike%20shoes", "rank": 1, "rank_change": 0,
        "ranking_link": "https://www.nike.com/w/shoes-y7ok", "search_volume": 225000, "ranking_difficulty": 7,
        "seo_clicks": 36900, "seo_clicks_change": 0, "total_monthly_clicks": 143000,
        "searches": {"mobile_share": 0.5333, "desktop_share": 0.4667, "not_clicked_share": 0.3655},
        "clicks": {"paid_share": 0.5515, "organic_share": 0.4485},
        "cost_per_click": {"broad": 8.01, "phrase": 5.61, "exact": 6.58},
        "monthly_cost": {"broad": 669514.2, "phrase": 44057.38, "exact": 227860.04},
        "paid_competitors": 209, "ranking_homepages": 0}


def test_organic_keywords_small_domain_keeps_nulls():
    out = P.parse_organic_keywords(fixture("organic_keywords_small_domain.json"))
    assert out["summary"]["total_count"] == 62
    row = out["keywords"][0]
    assert row["keyword"] == "google extractor" and row["rank"] == 7 and row["rank_change"] == 5
    assert row["ranking_link"] == "https://www.omkar.cloud/tools/google-maps-extractor"
    assert row["clicks"] == {"paid_share": None, "organic_share": None}
    assert row["cost_per_click"] == {"broad": None, "phrase": None, "exact": None}
    assert row["monthly_cost"] == {"broad": 0, "phrase": None, "exact": 0}


def test_organic_keywords_unknown_and_past_the_end():
    unknown = P.parse_organic_keywords(fixture("organic_keywords_unknown.json"))
    assert unknown["summary"]["total_count"] == 0 and unknown["keywords"] == []
    past = P.parse_organic_keywords(fixture("organic_keywords_past_end.json"))
    assert past["summary"]["total_count"] == -1 and past["keywords"] == []       # the site's "past the end"
    assert P.parse_organic_keywords(None)["keywords"] == []


KEYWORD_KEYS = {"keyword", "link", "search_volume", "live_search_volume", "ranking_difficulty",
                "total_monthly_clicks", "searches", "clicks", "cost_per_click", "monthly_clicks", "monthly_cost",
                "paid_competitors", "ranking_homepages", "serp_features", "top_result_domain",
                "is_question", "is_transactional", "is_nsfw", "advertisers_by_month"}


def test_paid_keywords_large_domain():
    out = P.parse_keywords(fixture("paid_keywords_nike.json"))
    assert out["summary"] == {
        "total_count": 84019, "unfiltered_total_count": 84021, "adult_keywords_count": 2,
        "total_search_volume": 39766236, "total_monthly_clicks": 0, "total_monthly_budget": 0}
    assert len(out["keywords"]) == 5 and keys_of(out["keywords"]) == KEYWORD_KEYS
    row = out["keywords"][0]
    assert row["keyword"] == "black friday deals" and row["search_volume"] == 705000
    assert row["live_search_volume"] == 53800
    assert row["cost_per_click"] == {"broad": 0.59, "phrase": 0.62, "exact": 0.57}
    assert row["monthly_clicks"] == {"broad": 135, "phrase": 21, "exact": 14}
    assert row["serp_features"] == ["Images"] and row["top_result_domain"] == "walmart.com"
    assert row["is_transactional"] is True and row["is_question"] is False and row["is_nsfw"] is False
    first_month = row["advertisers_by_month"][0]
    assert first_month["month"] == "2026-12" and first_month["advertisers_count"] == 38
    assert first_month["advertisers"][0] == "moonpalace.com" and len(first_month["advertisers"]) == 38


def test_paid_keywords_small_and_unknown_domain():
    small = P.parse_keywords(fixture("paid_keywords_small_domain.json"))
    assert small["summary"]["total_count"] == 2 and len(small["keywords"]) == 2
    assert keys_of(small["keywords"]) == KEYWORD_KEYS
    unknown = P.parse_keywords(fixture("paid_keywords_unknown.json"))
    assert unknown["summary"]["total_count"] == 0 and unknown["keywords"] == []
    assert P.parse_keywords(None)["keywords"] == []


def test_keyword_gap():
    shared = P.parse_keywords(fixture("keyword_gap_shared.json"))
    assert shared["summary"]["total_count"] == 15497 and shared["summary"]["total_search_volume"] == 1235232
    assert len(shared["keywords"]) == 5 and keys_of(shared["keywords"]) == KEYWORD_KEYS
    paid = P.parse_keywords(fixture("keyword_gap_paid.json"))
    assert paid["summary"]["total_count"] == 155 and paid["summary"]["total_monthly_clicks"] == 5337791
    assert len(paid["keywords"]) == 5


def test_related_keywords():
    out = P.parse_keywords(fixture("related_keywords_running_shoes.json"))
    assert out["summary"]["total_count"] == 207644 and out["summary"]["adult_keywords_count"] == 65
    row = out["keywords"][0]
    assert row["keyword"] == "running shoes"
    assert row["advertisers_by_month"][0]["month"] == "2026-12"
    assert row["advertisers_by_month"][0]["advertisers_count"] == 21
    questions = P.parse_keywords(fixture("related_keywords_questions.json"))
    assert questions["summary"]["total_count"] == 16771
    assert questions["keywords"][0]["keyword"] == "where to buy running shoes near me"
    none = P.parse_keywords(fixture("related_keywords_none.json"))
    assert none["summary"]["total_count"] == 0 and none["keywords"] == []


# ---- keyword stats ----------------------------------------------------------------------

def test_keyword_overview():
    raw = fixture("keyword_stats_running_shoes.json")
    assert P.is_known_keyword(raw) and P.term_id_of(raw) == "1329705"
    out = P.parse_keyword_overview(raw)
    assert "advertisers_by_month" not in out
    assert out["keyword"] == "running shoes" and out["link"] == KEYWORD_LINK + "running%20shoes"
    assert out["search_volume"] == 73200 and out["live_search_volume"] == 82900
    assert out["ranking_difficulty"] == 43 and out["total_monthly_clicks"] == 38300
    assert out["searches"] == {"mobile_share": 0.4782, "desktop_share": 0.5218, "not_clicked_share": 0.4762}
    assert out["clicks"] == {"paid_share": 0.3095, "organic_share": 0.6905}
    assert out["cost_per_click"] == {"broad": 1.61, "phrase": 1.79, "exact": 1.96}
    assert out["monthly_cost"] == {"broad": 106485.3, "phrase": 81103.5, "exact": 15297.6}
    assert out["paid_competitors"] == 127 and out["top_result_domain"] == "runnersworld.com"
    assert out["serp_features"] == ["Images", "Maps", "Local Teaser Pack"]
    assert out["exact_local_search_volume"] == 246000 and out["exact_global_search_volume"] == 673000
    assert out["result_page"] == {"has_images": True, "has_map": True, "has_news": False, "has_shopping": False,
                                  "has_videos": False}


def test_keyword_overview_unknown_keyword():
    raw = fixture("keyword_stats_unknown.json")
    assert not P.is_known_keyword(raw) and P.term_id_of(raw) == "0"
    out = P.parse_keyword_overview(raw)
    assert out["search_volume"] is None and out["serp_features"] == []
    assert out["cost_per_click"] == {"broad": None, "phrase": None, "exact": None}
    assert not P.is_known_keyword(None) and P.term_id_of(None) == "0"


def test_keywords_bulk_dedupes_twin_rows():
    raw = fixture("keywords_bulk.json.gz")
    out = P.parse_keywords_bulk(raw)
    assert len(raw["keywords"]) == 17 and len(out["keywords"]) == 11
    assert [(row["keyword"], row["search_volume"]) for row in out["keywords"]][:4] == [
        ("cheap flights", 621000), ("nike shoes", 225000), ("car insurance", 173000), ("running shoes", 73200)]
    assert out["keywords"][-1]["keyword"] == "project management software"
    assert out["keywords"][-1]["search_volume"] is None        # known to the site, without numbers
    assert out["not_found"] == ["asdkjhqwezxc qwpoeiu"]
    assert keys_of(out["keywords"]) == KEYWORD_KEYS
    assert P.parse_keywords_bulk(None) == {"keywords": [], "not_found": []}


# ---- backlinks --------------------------------------------------------------------------

BACKLINK_KEYS = {"link", "domain", "domain_strength", "domain_monthly_organic_clicks",
                 "page_monthly_organic_clicks", "ranked_keywords", "outbound_links_count", "outbound_domains_count",
                 "outbound_domains"}


def test_backlinks_of_a_domain():
    out = P.parse_backlinks(fixture("backlinks_nike.json"))
    assert out["total_count"] == 180124
    assert out["backlink_types"] == [
        {"type": "affiliate", "count": 1014}, {"type": "blog", "count": 1472}, {"type": "forum", "count": 158},
        {"type": "news", "count": 2598}, {"type": "other", "count": 167779}, {"type": "gov_edu", "count": 7197}]
    assert len(out["backlinks"]) == 5 and keys_of(out["backlinks"]) == BACKLINK_KEYS
    row = out["backlinks"][0]
    assert row["link"] == "https://denisonbigred.com/sports/womens-basketball/roster/hannah-wynn/8165"
    assert row["domain"] == "denisonbigred.com" and row["domain_strength"] == 39
    assert row["domain_monthly_organic_clicks"] == 465000 and row["page_monthly_organic_clicks"] == 1
    assert row["outbound_links_count"] == 12 and row["outbound_domains_count"] == 8
    assert row["outbound_domains"][:2] == ["denison.kindful.com", "denisonathleticsphotos.smugmug.com"]


def test_backlinks_long_outbound_list_is_capped():
    out = P.parse_backlinks(fixture("backlinks_long_outbound_list.json.gz"))
    assert out["total_count"] == 13477
    last = out["backlinks"][-1]
    assert last["outbound_domains_count"] == 8618 and last["outbound_links_count"] == 15237
    assert len(last["outbound_domains"]) == P.MAX_OUTBOUND_DOMAINS == 100
    assert [len(row["outbound_domains"]) for row in out["backlinks"][:4]] == [4, 20, 8, 7]


def test_backlinks_unknown_domain():
    out = P.parse_backlinks(fixture("backlinks_unknown.json"))
    assert out["total_count"] == 0 and out["backlinks"] == []
    assert all(entry["count"] == 0 for entry in out["backlink_types"]) and len(out["backlink_types"]) == 6
    assert P.parse_backlinks(None) == {"total_count": None, "backlink_types": [], "backlinks": []}


def test_backlinks_of_a_keyword():
    out = P.parse_backlinks(fixture("keyword_backlinks_running_shoes.json"))
    assert out["total_count"] == 393231 and len(out["backlinks"]) == 5
    assert keys_of(out["backlinks"]) == BACKLINK_KEYS and len(out["backlink_types"]) == 6
    unknown = P.parse_backlinks(fixture("keyword_backlinks_unknown.json"))
    assert unknown == {"total_count": 0, "backlink_types": [], "backlinks": []}


# ---- ads --------------------------------------------------------------------------------

def test_domain_ads_keeps_what_a_signed_out_visitor_reads():
    raw = fixture("domain_ads_nike.json.gz")
    out = P.parse_domain_ads(raw)
    assert out["total_count"] == 235126
    # 14 top ads in the call, 3 readable; the rest say "log in to see all results".
    assert len(raw["topAds"]) == 14 and len(out["top_ads"]) == 3
    assert [(k["keyword"], k["sightings_count"], k["readable_sightings_count"]) for k in out["keywords"]] == [
        ("nike shoes", 157, 3), ("jobs near me", 3, 3), ("nike", 159, 3)]
    keyword = out["keywords"][0]
    assert keyword["link"] == KEYWORD_LINK + "nike%20shoes"
    assert keyword["monthly_clicks"] == 143000 and keyword["cost_per_click"] == 8.01
    assert keyword["months_seen"] == 13 and keyword["months_checked"] == 12 and keyword["coverage"] == 1.0833
    assert keyword["sightings"][0] == {
        "ad_id": -615017562, "date": "2017-10-01", "position": 3, "title": "Nike Official Site - Shop Nike.com",
        "body": "The Latest Nike Shoes for Running, Training & All-Day at Nike.com. Shop Now.",
        "domain": "nike.com", "link": "http://nike.com/", "ads_on_page": 2, "is_leaderboard_ad": False}
    top = out["top_ads"][0]
    assert top["title"] == "Nike® Official Site" and top["link"] == "https://www.nike.com/"
    assert top["average_position"] == 1 and top["average_ads_on_page"] == 1.55
    assert top["leaderboard_share"] == 0.7 and top["ads_served_share"] == 0.5172
    assert "\\" not in top["body"] and "](#)" not in top["body"] and "\n" in top["body"]
    text = json.dumps(out)
    assert P.REDACTED not in text


def test_domain_ads_small_unknown_and_past_the_end():
    small = P.parse_domain_ads(fixture("domain_ads_small_domain.json"))
    assert small["total_count"] == 2 and len(small["top_ads"]) == 1
    assert [(k["keyword"], k["readable_sightings_count"]) for k in small["keywords"]] == [
        ("zillow scraper", 1), ("zillow scraping", 1)]
    assert P.parse_domain_ads(fixture("domain_ads_unknown.json")) == {"total_count": 0, "top_ads": [], "keywords": []}
    # Past the end the site writes keywordCount -1.
    assert P.parse_domain_ads(fixture("domain_ads_past_end.json")) == {"total_count": 0, "top_ads": [], "keywords": []}
    assert P.parse_domain_ads(None) == {"total_count": 0, "top_ads": [], "keywords": []}


def test_hidden_ad_rows_are_left_out():
    assert P.parse_ad_sighting({"title": P.REDACTED, "body": P.REDACTED}) is None
    assert P.parse_ad_sighting({"title": "A", "isThrottled": True}) is None
    assert P.parse_ad_keyword({"term": P.REDACTED, "ads": []}) is None
    assert P.parse_ad_keyword({"term": "nike", "isThrottled": True}) is None
    assert P.parse_top_ad({"title": P.REDACTED}) is None


def test_keyword_ads_newest_first():
    ads = P.parse_keyword_ads(fixture("keyword_ads_running_shoes.json.gz"))
    assert len(ads) == 55
    assert keys_of(ads) == {"position", "ads_on_page", "searched_at", "title", "body", "domain", "link",
                            "display_link", "search_volume"}
    times = [ad["searched_at"] for ad in ads]
    assert times == sorted(times, reverse=True)
    assert ads[0]["searched_at"] == "2022-12-26T02:17:40Z" and ads[0]["domain"] == "lululemon.com"
    assert ads[0]["title"] == "Meet Blissfeel Running Shoe - Made for Runners" and ads[0]["display_link"] is None
    oldest = ads[-1]
    assert oldest["searched_at"] == "2020-10-06T05:27:58Z" and oldest["ads_on_page"] == 3
    assert oldest["display_link"] == "www.buyersguide.org/10-best-guide/running-shoes"
    assert oldest["body"].startswith("Read Expert Reviews & Find Best Sellers.")
    assert all("<" not in (ad["body"] or "") for ad in ads)
    assert P.parse_keyword_ads([]) == [] and P.parse_keyword_ads(None) == []


def test_keyword_advertisers_are_a_plain_list():
    advertisers = P.parse_suggestions(fixture("keyword_advertisers_running_shoes.json"))
    assert len(advertisers) == 398 and advertisers[:3] == ["google.com", "lowa.com", "camper.com"]
    assert P.parse_suggestions(fixture("keyword_advertisers_unknown.json")) == []


def test_advertisers_by_month():
    # "0.32" and "0.10" are entries of the site's own lists that are no domain.
    months = P.parse_advertisers_by_month([{"monthId": 202612, "domains": ["a.com", "", None, "0.32", "0.10", "b.co.uk"]}])
    assert months == [{"month": "2026-12", "advertisers_count": 2, "advertisers": ["a.com", "b.co.uk"]}]
    assert P.parse_advertisers_by_month(None) == []


# ---- ranking history --------------------------------------------------------------------

def test_ranking_history_of_a_domain():
    out = P.parse_ranking_history(fixture("ranking_history_nike.json"))
    assert out["summary"] == {
        "total_count": 194749, "total_search_volume": 15187324, "total_clicks": 59160, "total_clicks_change": 59160,
        "total_rank_change": 17176533, "average_rank": 14.51, "average_rank_change": -14.51}
    assert len(out["graph"]) == 13
    assert out["graph"][0] == {"month": "2025-12", "keywords": 0, "clicks": 0, "average_rank": 0}
    assert len(out["keywords"]) == 5
    row = out["keywords"][0]
    assert row["keyword"] == "nike shoes" and row["start_rank"] is None and row["end_rank"] == 1
    assert row["end_clicks"] == 36900 and row["search_volume"] == 225000
    assert len(row["ranks"]) == 9 and row["ranks"][:2] == [{"month": "2026-01", "rank": 1},
                                                             {"month": "2026-03", "rank": 2}]


def test_ranking_history_without_keywords():
    out = P.parse_ranking_history(fixture("ranking_history_no_keywords.json"))
    assert out["summary"]["total_count"] == 0 and out["keywords"] == [] and len(out["graph"]) == 12
    empty = P.parse_ranking_history(None)
    assert empty["keywords"] == [] and empty["graph"] == [] and empty["summary"]["total_count"] is None


def test_keyword_history():
    rows = P.parse_keyword_history(fixture("keyword_history_running_shoes.json"))
    assert [(row["domain"], len(row["ranks"])) for row in rows][:3] == [
        ("runnersworld.com", 16), ("nike.com", 15), ("roadrunnersports.com", 16)]
    assert len(rows) == 10
    assert rows[0]["link"] == DOMAIN_LINK + "runnersworld.com"
    assert rows[0]["ranks"][:2] == [{"month": "2024-12", "rank": 1}, {"month": "2025-01", "rank": 1}]
    assert P.parse_keyword_history(fixture("keyword_history_unknown.json")) == []
    assert P.parse_keyword_history(None) == []


# ---- ad recommendations -----------------------------------------------------------------

def test_ad_recommendations():
    out = P.parse_ad_recommendations(fixture("ad_recommendations_nike.json"))
    assert out["total_count"] == 14614 and len(out["recommendations"]) == 20
    assert out["recommendations"][0] == {
        "keyword": "adidas", "link": KEYWORD_LINK + "adidas", "search_volume": 1600000, "monthly_clicks": 811000,
        "cost_per_click": 0.09, "monthly_cost": 74767.2, "competitors_count": 1, "competitors": ["adidas.com"],
        "average_weight": 0.5}
    keys_of(out["recommendations"])
    none = P.parse_ad_recommendations(fixture("ad_recommendations_no_competitors.json"))
    assert none == {"total_count": 0, "recommendations": []}
    assert P.parse_ad_recommendations(None) == {"total_count": 0, "recommendations": []}


# ---- the organic result page ------------------------------------------------------------

def test_serp():
    out = P.parse_serp(fixture("serp_running_shoes.json"))
    assert out["search_volume"] == 73200 and out["total_monthly_clicks"] == 38300
    assert out["ranking_difficulty"] == 43 and out["click_value"] == 1.31
    assert out["max_organic_monthly_clicks"] == 12000 and out["max_organic_monthly_value"] == 15720
    assert out["top_100"] == {
        "homepages_count": 1, "gov_edu_mil_domains_count": 0, "titles_with_keyword_count": 1,
        "links_with_keyword_count": 43, "domain_diversity": 0.5765, "has_wikipedia": False, "has_facebook": False,
        "has_twitter": False, "has_youtube": True, "has_pinterest": False, "has_tumblr": False,
        "has_linkedin": False}
    assert len(out["results"]) == 85
    assert out["results"][0] == {
        "position": 1, "position_change": 0, "title": "The 15 Best Running Shoes of 2026 - Runner's World",
        "link": "https://www.runnersworld.com/gear/a19663621/best-running-shoes/", "domain": "runnersworld.com",
        "domain_link": DOMAIN_LINK + "runnersworld.com", "domain_results_count": 1,
        "estimated_monthly_clicks": 12000}
    assert out["results"][-1]["position"] == 85 and out["results"][-1]["domain"] == "youtube.com"
    keys_of(out["results"])


def test_serp_unknown_keyword():
    out = P.parse_serp(fixture("serp_unknown.json"))
    assert out["results"] == [] and out["search_volume"] is None and out["ranking_difficulty"] is None
    assert P.parse_serp(None)["results"] == []
