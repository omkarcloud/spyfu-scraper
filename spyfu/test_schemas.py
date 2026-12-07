"""Offline tests for the /spyfu/* request schemas.

    python -m pytest spyfu/test_schemas.py -q
"""
import os
import sys
from datetime import date

import pytest
from marshmallow import ValidationError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spyfu import refs, schemas  # noqa: E402

ALL_SCHEMAS = [
    schemas.DomainSchema, schemas.DomainsBulkSchema, schemas.OrganicKeywordsSchema, schemas.PaidKeywordsSchema,
    schemas.BacklinksSchema, schemas.DomainAdsSchema, schemas.RankingHistorySchema, schemas.KeywordGapSchema,
    schemas.AdRecommendationsSchema, schemas.DomainSearchSchema, schemas.SuggestionsSchema, schemas.KeywordSchema,
    schemas.KeywordsBulkSchema, schemas.RelatedKeywordsSchema, schemas.KeywordHistorySchema,
    schemas.KeywordBacklinksSchema,
]


def refused(schema, params):
    """The names of the params a request is refused for."""
    with pytest.raises(ValidationError) as error:
        schema().load(params)
    return set(error.value.messages)


@pytest.mark.parametrize("schema", ALL_SCHEMAS)
def test_every_field_has_a_description(schema):
    for name, field in schema().fields.items():
        assert field.metadata.get("description"), f"{schema.__name__}.{name}"


@pytest.mark.parametrize("schema", ALL_SCHEMAS)
def test_unknown_param_is_refused(schema):
    assert "bogus" in refused(schema, {"bogus": "1"})


# ---- empty params (a form or an automation that sends every field) -------------------------

REQUIRED = {"domain": "nike.com", "domains": "adidas.com,puma.com", "keyword": "running shoes",
            "keywords": "running shoes,nike shoes", "query": "nike"}


@pytest.mark.parametrize("schema", ALL_SCHEMAS)
def test_an_empty_optional_param_is_the_absent_param(schema):
    fields = schema().fields
    base = {name: REQUIRED[name] for name, field in fields.items() if field.required}
    expected = schema().load(base)
    for name, field in fields.items():
        for empty in ("", "   "):
            if field.required:
                assert refused(schema, dict(base, **{name: empty})) == {name}
            else:
                assert schema().load(dict(base, **{name: empty})) == expected, name      # a crash here is a 500
    assert schema().load(dict(base, **{name: "" for name in fields if name not in base})) == expected


def test_the_empty_params_that_went_wrong():
    # `filter=` was a TypeError (a 500): the length check got None.
    assert schemas.DomainAdsSchema().load({"domain": "nike.com", "filter": "", "page": ""}) == \
        {"domain": "nike.com", "country": "US", "filter": None, "page": 1}
    # `country=` gave the calls no country (the site answers 400), `adult=` let the adult keywords in.
    loaded = schemas.OrganicKeywordsSchema().load({"domain": "nike.com", "country": "", "type": "", "adult": ""})
    assert (loaded["country"], loaded["type"], loaded["adult"]) == ("US", "GetMostValuableKeywords", "exclude")
    # `match=` and `search=` turned the comparison into "any" and "paid"; `questions=` was refused with search=paid.
    loaded = schemas.KeywordGapSchema().load({"domains": "adidas.com,puma.com", "match": "", "search": ""})
    assert (loaded["match"], loaded["search"]) == ("all", "organic")
    assert schemas.KeywordGapSchema().load(
        {"domains": "adidas.com,puma.com", "search": "paid", "questions": ""})["questions"] is None
    # An option a route adds to a schema (website_contacts_crawl_mode) takes its default as well.
    with_option = type("DomainSchema", (schemas.DomainSchema,),
                       {"mode": schemas.ChoiceField(["off", "homepage"], load_default="off")})
    assert with_option().load({"domain": "nike.com", "mode": ""}) == {"domain": "nike.com", "country": "US", "mode": "off"}


def test_limits_follow_the_site():
    assert schemas.ROWS_PER_PAGE == 25 and schemas.MAX_LIST_PAGE == 400
    assert schemas.AD_KEYWORDS_PER_PAGE == 15 and schemas.MAX_ADS_PAGE == 667
    assert (schemas.MAX_ADS_PAGE - 1) * schemas.AD_KEYWORDS_PER_PAGE < schemas.MAX_ROWS
    assert schemas.RECOMMENDATIONS_PER_PAGE * schemas.MAX_RECOMMENDATIONS_PAGE == schemas.MAX_ROWS


# ---- domain, country ----------------------------------------------------------------------

def test_domain_schema_accepts_a_domain_or_a_link():
    assert schemas.DomainSchema().load({"domain": "https://www.Nike.com/w/shoes"}) == \
        {"domain": "nike.com", "country": "US"}
    assert schemas.DomainSchema().load({"domain": "https://www.spyfu.com/overview/domain?query=nike.com"}) == \
        {"domain": "nike.com", "country": "US"}


@pytest.mark.parametrize("value,expected", [("us", "US"), ("UK", "UK"), ("gb", "UK"), ("GB", "UK"), ("de", "DE")])
def test_country(value, expected):
    assert schemas.DomainSchema().load({"domain": "nike.com", "country": value})["country"] == expected


def test_domain_schema_refuses():
    assert refused(schemas.DomainSchema, {}) == {"domain"}
    assert refused(schemas.DomainSchema, {"domain": "nike"}) == {"domain"}
    assert refused(schemas.DomainSchema, {"domain": ""}) == {"domain"}
    assert refused(schemas.DomainSchema, {"domain": "nike.com", "country": "xx"}) == {"country"}
    assert refused(schemas.DomainSchema, {"domain": "nike.com", "url": "https://nike.com"}) == {"url"}


def test_domains_bulk():
    loaded = schemas.DomainsBulkSchema().load({"domains": "nike.com, https://www.adidas.com/us ,nike.com"})
    assert loaded == {"domains": ["nike.com", "adidas.com"], "country": "US"}
    assert refused(schemas.DomainsBulkSchema, {}) == {"domains"}
    assert refused(schemas.DomainsBulkSchema, {"domains": ""}) == {"domains"}
    assert refused(schemas.DomainsBulkSchema, {"domains": "nike.com,bad"}) == {"domains"}
    many = ",".join(f"d{i}.com" for i in range(schemas.MAX_BULK + 1))
    assert refused(schemas.DomainsBulkSchema, {"domains": many}) == {"domains"}
    assert len(schemas.DomainsBulkSchema().load({"domains": many.rsplit(",", 1)[0]})["domains"]) == schemas.MAX_BULK


# ---- keyword lists ------------------------------------------------------------------------

def test_organic_keywords_defaults():
    loaded = schemas.OrganicKeywordsSchema().load({"domain": "nike.com"})
    assert loaded["type"] == "GetMostValuableKeywords" and loaded["adult"] == "exclude" and loaded["page"] == 1
    assert loaded["sort_by"] is None and loaded["sort_order"] is None and loaded["include"] is None
    assert all(loaded[f"{bound}_{name}"] is None for name in refs.ORGANIC_RANGES for bound in ("min", "max"))


def test_organic_keywords_every_param():
    loaded = schemas.OrganicKeywordsSchema().load({
        "domain": "https://www.nike.com/w/shoes-y7ok", "type": "newly_ranked", "sort_by": "cost_per_click",
        "sort_order": "asc", "min_search_volume": "1000", "max_rank": "10", "include": "Jordan, retro",
        "include_match": "all", "exclude": "kids", "url_contains": "/w/", "exclude_homepage": "true",
        "adult": "only", "page": "400"})
    assert loaded["domain"] == "www.nike.com/w/shoes-y7ok"
    assert loaded["type"] == "GetNewlyRankedKeywords"
    assert loaded["sort_by"] == "broadCostPerClick" and loaded["sort_order"] == "ascending"
    assert loaded["min_search_volume"] == 1000 and loaded["max_rank"] == 10
    assert loaded["include"] == ["jordan", "retro"] and loaded["include_match"] == "all"
    assert loaded["exclude"] == ["kids"] and loaded["url_contains"] == ["/w/"]
    assert loaded["exclude_homepage"] is True and loaded["adult"] == "only" and loaded["page"] == 400


@pytest.mark.parametrize("name", list(refs.ORGANIC_TYPES))
def test_organic_keywords_types(name):
    loaded = schemas.OrganicKeywordsSchema().load({"domain": "nike.com", "type": name})
    assert loaded["type"] == refs.ORGANIC_TYPES[name]


def test_organic_keywords_refuses():
    schema = schemas.OrganicKeywordsSchema
    assert refused(schema, {"domain": "nike.com", "page": "401"}) == {"page"}
    assert refused(schema, {"domain": "nike.com", "page": "0"}) == {"page"}
    assert refused(schema, {"domain": "nike.com", "type": "bogus"}) == {"type"}
    assert refused(schema, {"domain": "nike.com", "sort_by": "bogus"}) == {"sort_by"}
    assert refused(schema, {"domain": "nike.com", "sort_order": "up"}) == {"sort_order"}
    assert refused(schema, {"domain": "nike.com", "min_rank": "20", "max_rank": "10"}) == {"min_rank"}
    assert refused(schema, {"domain": "nike.com", "min_search_volume": "-1"}) == {"min_search_volume"}
    assert refused(schema, {"domain": "nike.com", "min_search_volume": "many"}) == {"min_search_volume"}
    assert refused(schema, {"domain": "nike.com", "include_match": "all"}) == {"include_match"}
    assert refused(schema, {"domain": "nike.com", "adult": "yes"}) == {"adult"}
    assert refused(schema, {"domain": "nike.com", "exclude_homepage": "maybe"}) == {"exclude_homepage"}


def test_organic_keywords_sort_order_alone_is_allowed():
    # The organic list has an order of its own (seo clicks), which the site turns on sortOrder alone.
    loaded = schemas.OrganicKeywordsSchema().load({"domain": "nike.com", "sort_order": "asc"})
    assert loaded["sort_order"] == "ascending" and loaded["sort_by"] is None


def test_paid_keywords():
    loaded = schemas.PaidKeywordsSchema().load({"domain": "nike.com", "type": "new", "sort_by": "monthly_cost",
                                                "min_cost_per_click": "0.5", "include": "shoes"})
    assert loaded["type"] == "GetNewKeywords" and loaded["sort_by"] == "broadMonthlyCost"
    assert loaded["min_cost_per_click"] == 0.5 and loaded["include"] == ["shoes"]
    assert schemas.PaidKeywordsSchema().load({"domain": "nike.com"})["type"] == "GetMostSuccessfulKeywords"
    assert refused(schemas.PaidKeywordsSchema, {"domain": "nike.com", "sort_by": "rank"}) == {"sort_by"}
    assert refused(schemas.PaidKeywordsSchema, {"domain": "nike.com", "min_monthly_cost": "9",
                                                "max_monthly_cost": "1"}) == {"min_monthly_cost"}


def test_related_keywords():
    loaded = schemas.RelatedKeywordsSchema().load({"keyword": "Running  Shoes", "type": "questions",
                                                   "sort_by": "mobile_share", "min_word_count": "3"})
    assert loaded["keyword"] == "running shoes" and loaded["type"] == "GetQuestionKeywords"
    assert loaded["sort_by"] == "percentMobileSearches" and loaded["min_word_count"] == 3
    assert schemas.RelatedKeywordsSchema().load({"keyword": "x"})["type"] == "GetPhraseMatchedKeywords"
    assert refused(schemas.RelatedKeywordsSchema, {"keyword": "x", "type": "bogus"}) == {"type"}
    assert refused(schemas.RelatedKeywordsSchema, {"keyword": "x", "min_word_count": "3",
                                                   "max_word_count": "2"}) == {"min_word_count"}


# ---- backlinks, ads -----------------------------------------------------------------------

def test_backlinks():
    loaded = schemas.BacklinksSchema().load({
        "domain": "nike.com", "types": "news,gov_edu", "sort_by": "domain_strength", "sort_order": "asc",
        "exclude_domains": "https://www.youtube.com/", "include": "Basketball", "links_to": "adidas.com",
        "not_links_to": "puma.com"})
    assert loaded == {
        "domain": "nike.com", "country": "US", "types": ["news", "govedu"], "sort_by": "domainStrength",
        "sort_order": "ascending", "exclude_domains": ["youtube.com"], "include": ["basketball"],
        "links_to": ["adidas.com"], "not_links_to": ["puma.com"], "page": 1}
    assert refused(schemas.BacklinksSchema, {"domain": "nike.com", "sort_order": "asc"}) == {"sort_order"}
    assert refused(schemas.BacklinksSchema, {"domain": "nike.com", "types": "bogus"}) == {"types"}
    # The site's filter list: "other" (its uncategorized pages) is a count only, no filter reads it.
    assert schemas.BacklinksSchema().load({"domain": "nike.com", "types": "directory,affiliate"})["types"] == \
        ["directory", "affiliate"]
    assert refused(schemas.BacklinksSchema, {"domain": "nike.com", "types": "other"}) == {"types"}
    assert refused(schemas.BacklinksSchema, {"domain": "nike.com", "links_to": "bad"}) == {"links_to"}
    assert refused(schemas.BacklinksSchema, {"domain": "nike.com", "page": "401"}) == {"page"}


def test_keyword_backlinks():
    assert schemas.KeywordBacklinksSchema().load({"keyword": "running shoes", "page": "2"}) == \
        {"keyword": "running shoes", "country": "US", "page": 2}
    assert refused(schemas.KeywordBacklinksSchema, {"keyword": "running shoes", "sort_by": "domain_strength"}) == \
        {"sort_by"}


def test_domain_ads():
    assert schemas.DomainAdsSchema().load({"domain": "nike.com", "filter": " jordan ", "page": "667"}) == \
        {"domain": "nike.com", "country": "US", "filter": "jordan", "page": 667}
    assert schemas.DomainAdsSchema().load({"domain": "nike.com"})["filter"] is None
    assert refused(schemas.DomainAdsSchema, {"domain": "nike.com", "page": "668"}) == {"page"}
    assert refused(schemas.DomainAdsSchema, {"domain": "nike.com", "filter": "x" * 81}) == {"filter"}


# ---- ranking history ----------------------------------------------------------------------

def test_ranking_history_fills_the_months():
    today = date.today()
    this_month = f"{today.year:04d}-{today.month:02d}"
    loaded = schemas.RankingHistorySchema().load({"domain": "nike.com"})
    assert loaded["end"] == this_month
    assert loaded["start"] == refs.months_before(this_month, schemas.DEFAULT_HISTORY_MONTHS)
    assert loaded["type"] == "MostValuable"
    only_end = schemas.RankingHistorySchema().load({"domain": "nike.com", "end": "2025-06"})
    assert (only_end["start"], only_end["end"]) == ("2024-06", "2025-06")


def test_ranking_history_every_param():
    loaded = schemas.RankingHistorySchema().load({
        "domain": "nike.com", "start": "2025-01", "end": "2025-06", "type": "new", "sort_by": "end_rank",
        "sort_order": "asc", "min_search_volume": "100", "max_end_rank": "10", "include": "shoes"})
    assert (loaded["start"], loaded["end"], loaded["type"]) == ("2025-01", "2025-06", "NewKeywords")
    assert loaded["sort_by"] == "endRank" and loaded["sort_order"] == "ascending"
    assert loaded["min_search_volume"] == 100 and loaded["max_end_rank"] == 10 and loaded["include"] == ["shoes"]
    longest = schemas.RankingHistorySchema().load({"domain": "nike.com", "start": "2020-06", "end": "2025-06"})
    assert longest["start"] == "2020-06"


def test_ranking_history_refuses():
    schema = schemas.RankingHistorySchema
    assert refused(schema, {"domain": "nike.com", "start": "2025-07", "end": "2025-06"}) == {"start"}
    assert refused(schema, {"domain": "nike.com", "start": "2020-05", "end": "2025-06"}) == {"start"}
    assert refused(schema, {"domain": "nike.com", "end": "2999-01"}) == {"end"}
    assert refused(schema, {"domain": "nike.com", "start": "2025-13"}) == {"start"}
    assert refused(schema, {"domain": "nike.com", "start": "June 2025"}) == {"start"}
    assert refused(schema, {"domain": "nike.com", "sort_order": "asc"}) == {"sort_order"}
    assert refused(schema, {"domain": "nike.com", "sort_by": "keyword"}) == {"sort_by"}
    assert refused(schema, {"domain": "nike.com", "type": "bogus"}) == {"type"}
    assert refused(schema, {"domain": "nike.com", "min_end_rank": "9", "max_end_rank": "3"}) == {"min_end_rank"}


def test_keyword_history():
    assert schemas.KeywordHistorySchema().load({"keyword": "running shoes", "domains": "nike.com,adidas.com"}) == \
        {"keyword": "running shoes", "domains": ["nike.com", "adidas.com"], "country": "US"}
    assert schemas.KeywordHistorySchema().load({"keyword": "running shoes"})["domains"] is None
    many = ",".join(f"d{i}.com" for i in range(schemas.MAX_HISTORY_DOMAINS + 1))
    assert refused(schemas.KeywordHistorySchema, {"keyword": "x", "domains": many}) == {"domains"}


# ---- keyword gap, ad recommendations ------------------------------------------------------

def test_keyword_gap():
    assert schemas.KeywordGapSchema().load({"domains": "adidas.com,puma.com", "exclude": "nike.com"}) == {
        "domains": ["adidas.com", "puma.com"], "exclude": ["nike.com"], "match": "all", "search": "organic",
        "questions": None, "country": "US", "page": 1}
    loaded = schemas.KeywordGapSchema().load({"domains": "adidas.com,puma.com", "match": "any", "questions": "true",
                                              "country": "uk"})
    assert loaded["match"] == "any" and loaded["questions"] is True and loaded["country"] == "UK"
    one = schemas.KeywordGapSchema().load({"domains": "adidas.com", "exclude": "nike.com", "search": "paid"})
    assert one["domains"] == ["adidas.com"] and one["search"] == "paid"


def test_keyword_gap_refuses():
    schema = schemas.KeywordGapSchema
    assert refused(schema, {}) == {"domains"}
    assert refused(schema, {"domains": "adidas.com"}) == {"domains"}
    assert refused(schema, {"domains": "adidas.com", "exclude": "adidas.com,nike.com"}) == {"exclude"}
    assert refused(schema, {"domains": "adidas.com,puma.com", "search": "paid", "questions": "true"}) == {"questions"}
    assert refused(schema, {"domains": "a.com,b.com,c.com,d.com,e.com,f.com"}) == {"domains"}
    assert refused(schema, {"domains": "adidas.com,puma.com", "match": "some"}) == {"match"}
    assert refused(schema, {"domains": "adidas.com,puma.com", "search": "both"}) == {"search"}


def test_ad_recommendations():
    assert schemas.AdRecommendationsSchema().load({"domain": "nike.com", "competitors": "adidas.com", "page": "10"}) \
        == {"domain": "nike.com", "competitors": ["adidas.com"], "country": "US", "page": 10}
    assert schemas.AdRecommendationsSchema().load({"domain": "nike.com"})["competitors"] is None
    assert refused(schemas.AdRecommendationsSchema, {"domain": "nike.com", "page": "11"}) == {"page"}
    assert refused(schemas.AdRecommendationsSchema, {"domain": "nike.com", "competitors": "bad"}) == {"competitors"}


# ---- search, suggestions, keywords --------------------------------------------------------

def test_search_and_suggestions():
    assert schemas.DomainSearchSchema().load({"query": " nike "}) == {"query": "nike", "country": "US"}
    assert schemas.SuggestionsSchema().load({"query": "running sh"}) == {"query": "running sh"}
    assert refused(schemas.DomainSearchSchema, {}) == {"query"}
    assert refused(schemas.SuggestionsSchema, {"query": ""}) == {"query"}
    assert refused(schemas.SuggestionsSchema, {"query": "x" * 101}) == {"query"}
    assert refused(schemas.SuggestionsSchema, {"query": "nik", "country": "us"}) == {"country"}


def test_keyword_schema():
    assert schemas.KeywordSchema().load({"keyword": "Running  Shoes", "country": "uk"}) == \
        {"keyword": "running shoes", "country": "UK"}
    assert schemas.KeywordSchema().load(
        {"keyword": "https://www.spyfu.com/keyword/overview?query=running%20shoes"})["keyword"] == "running shoes"
    assert refused(schemas.KeywordSchema, {}) == {"keyword"}
    assert refused(schemas.KeywordSchema, {"keyword": ""}) == {"keyword"}
    assert refused(schemas.KeywordSchema, {"keyword": "x" * 201}) == {"keyword"}
    assert refused(schemas.KeywordSchema, {"keyword": "https://www.nike.com/w/shoes"}) == {"keyword"}


def test_keywords_bulk():
    assert schemas.KeywordsBulkSchema().load({"keywords": "Running Shoes, nike shoes,running shoes"}) == \
        {"keywords": ["running shoes", "nike shoes"], "country": "US"}
    assert refused(schemas.KeywordsBulkSchema, {}) == {"keywords"}
    assert refused(schemas.KeywordsBulkSchema, {"keywords": " , "}) == {"keywords"}
    many = ",".join(f"keyword {i}" for i in range(schemas.MAX_BULK + 1))
    assert refused(schemas.KeywordsBulkSchema, {"keywords": many}) == {"keywords"}
