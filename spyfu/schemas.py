"""Marshmallow request schemas for every /spyfu/* route.

ONE param per input (tripadvisor QueryOrIdField convention, never a sibling
`url` / `id` pair):

    domain     a domain (nike.com), any link of that website, or a
               spyfu.com page link of the domain. On domains/organic-keywords
               it may also be a subdomain, a page link or a path prefix
    keyword    the keyword, or a spyfu.com page link of it
    domains / keywords / competitors / exclude
               the same values, comma-separated
    country    one of the site's 32 countries (refs.COUNTRIES), default us;
               "gb" is read as "uk", the site's code for the United Kingdom

A value the site would answer with its error page (an unknown sort, a
country it does not track) or silently ignore (a sort order on a list that
was given no sort, a month range longer than the site reads) is refused
here with a 400 that names the param.
"""
from datetime import date

from marshmallow import ValidationError, missing, post_load, pre_load, validates_schema

import config
from schema_fields import BaseSchema as _SharedBaseSchema
from schema_fields import (ChoiceField, CommaListField, Flag, NonNegativeNumber, PageField, QueryField, RefField,
                           YearMonthField)
from spyfu import refs

CALLS_PER_PAGE = 5              # the site's calls one page of ours is made of, side by side
MAX_ROWS = config.SPYFU_MAX_ROWS    # the deepest row a signed-out visitor can page to
ROWS_PER_PAGE = CALLS_PER_PAGE * config.SPYFU_ROWS_PER_CALL
MAX_LIST_PAGE = MAX_ROWS // ROWS_PER_PAGE
AD_KEYWORDS_PER_PAGE = CALLS_PER_PAGE * config.SPYFU_AD_KEYWORDS_PER_CALL
MAX_ADS_PAGE = -(-MAX_ROWS // AD_KEYWORDS_PER_PAGE)   # the last page starts at row 9,991
RECOMMENDATIONS_PER_PAGE = 1000  # the ad recommendations honour the page size (5,000 answered in one call)
MAX_RECOMMENDATIONS_PAGE = MAX_ROWS // RECOMMENDATIONS_PER_PAGE
MAX_BULK = 100                  # a GET query stays well under every proxy's line limit
MAX_GAP_DOMAINS = 5             # the site compares up to five domains
MAX_HISTORY_DOMAINS = 10        # the site's own page asks for the ten top results
MAX_HISTORY_MONTHS = 60         # 5 years answered rows, 20 years answered the graph alone (2026-12-05)
DEFAULT_HISTORY_MONTHS = 12     # what the site's page asks for
MAX_WORDS = 10


class BaseSchema(_SharedBaseSchema):
    """The base of every /spyfu/* schema."""

    @pre_load
    def empty_is_absent(self, data, **kwargs):
        """An optional param sent empty (`filter=`, `country=`, `page=`: a form
        or an automation that sends every field) is the absent param. Left
        in, `filter=` was a 500 (its length check got None), `country=`,
        `type=`, `adult=`, `match=` and `search=` lost their defaults and
        `page=` was refused as not a valid integer. A required param sent
        empty is still refused."""
        required = {field.data_key or name for name, field in self.fields.items() if field.required}
        return {key: value for key, value in data.items()
                if key in required or not (isinstance(value, str) and not value.strip())}


class DomainField(RefField):
    resolver = staticmethod(refs.resolve_domain)


class TargetField(RefField):
    resolver = staticmethod(refs.resolve_target)


class KeywordField(RefField):
    resolver = staticmethod(refs.resolve_keyword)


class _ResolvedListField(CommaListField):
    """A comma-separated list whose items each go through a resolver."""
    resolver = None

    def __init__(self, **kwargs):
        kwargs.setdefault("upper", False)
        if kwargs.get("required"):
            kwargs.setdefault("load_default", missing)      # CommaListField defaults to None, which a required field may not have
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        items = super()._deserialize(value, attr, data, **kwargs)
        if not items and self.required:
            raise ValidationError("Must not be empty.")
        resolved = []
        for item in items or []:
            try:
                item = type(self).resolver(item)
            except ValueError as e:
                raise ValidationError(f"'{item}': {e}")
            if item not in resolved:
                resolved.append(item)
        return resolved or None


class DomainListField(_ResolvedListField):
    resolver = staticmethod(refs.resolve_domain)


class KeywordListField(_ResolvedListField):
    resolver = staticmethod(refs.resolve_keyword)


class WordListField(CommaListField):
    """Comma-separated words, lower-cased ('Jordan, retro' -> ['jordan', 'retro'])."""

    def __init__(self, **kwargs):
        kwargs.setdefault("upper", False)
        kwargs.setdefault("max_items", MAX_WORDS)
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        items = super()._deserialize(value, attr, data, **kwargs)
        return list(dict.fromkeys(item.lower() for item in items)) if items else None


# ---- field factories -----------------------------------------------------------------

DOMAIN_HELP = "domain (nike.com), a link of the website, or a spyfu.com page link of the domain"


def _domain():
    return DomainField(metadata={"description": DOMAIN_HELP})


def _keyword():
    return KeywordField(metadata={"description": "the keyword (running shoes), or a spyfu.com page link of it"})


def _country():
    return ChoiceField(refs.COUNTRY_CHOICES, load_default=refs.COUNTRY_CHOICES[refs.DEFAULT_COUNTRY], metadata={
        "description": "country of the Google data, default us: " + ", ".join(c.lower() for c in refs.COUNTRIES)})


def _page(max_page, per_page, what):
    return PageField(max_page=max_page, metadata={
        "description": f"page of {per_page} {what}, 1-{max_page} (the site shows a signed-out visitor "
                       f"the first {MAX_ROWS:,})"})


def _sort_by(sorts, default_text):
    return ChoiceField(dict(sorts), metadata={
        "description": "sort the list by: " + ", ".join(sorts) + f" (default: {default_text})"})


def _sort_order():
    return ChoiceField(dict(refs.SORT_ORDERS), metadata={"description": "desc (default) or asc"})


def _min(what):
    return NonNegativeNumber(metadata={"description": f"only keywords with at least this {what}"})


def _max(what):
    return NonNegativeNumber(metadata={"description": f"only keywords with at most this {what}"})


def _include():
    return WordListField(metadata={"description": "only keywords with one of these words, comma-separated (jordan,retro)"})


def _exclude():
    return WordListField(metadata={"description": "leave out keywords with one of these words, comma-separated"})


def _check_ranges(data, names):
    for name in names:
        low, high = data.get(f"min_{name}"), data.get(f"max_{name}")
        if low is not None and high is not None and low > high:
            raise ValidationError(f"min_{name} is above max_{name}.", f"min_{name}")


# ---- domains -------------------------------------------------------------------------

class DomainSchema(BaseSchema):
    domain = _domain()
    country = _country()


class DomainsBulkSchema(BaseSchema):
    domains = DomainListField(required=True, max_items=MAX_BULK, metadata={
        "description": f"up to {MAX_BULK} domains or website links, comma-separated (nike.com,adidas.com)"})
    country = _country()


class OrganicKeywordsSchema(BaseSchema):
    domain = TargetField(metadata={
        "description": "domain (nike.com), subdomain (about.nike.com), page link (www.nike.com/w/shoes-y7ok) "
                       "or path prefix (nike.com/jordan) whose rankings to list"})
    country = _country()
    type = ChoiceField(dict(refs.ORGANIC_TYPES), load_default=refs.ORGANIC_TYPES["most_valuable"], metadata={
        "description": "which list: " + ", ".join(refs.ORGANIC_TYPES) + " (default most_valuable)"})
    sort_by = _sort_by(refs.ORGANIC_SORTS, "seo_clicks")
    sort_order = _sort_order()
    min_search_volume = _min("monthly search volume")
    max_search_volume = _max("monthly search volume")
    min_rank = _min("rank (1 is the top result)")
    max_rank = _max("rank (10 keeps the first page)")
    min_ranking_difficulty = _min("ranking difficulty (0-100)")
    max_ranking_difficulty = _max("ranking difficulty (0-100)")
    min_cost_per_click = _min("cost per click (broad match)")
    max_cost_per_click = _max("cost per click (broad match)")
    min_seo_clicks = _min("monthly organic clicks the domain gets from the keyword")
    max_seo_clicks = _max("monthly organic clicks the domain gets from the keyword")
    include = _include()
    include_match = ChoiceField(["any", "all"], metadata={
        "description": "with `include`: any (default) keeps keywords with one of the words, all needs every word"})
    exclude = _exclude()
    url_contains = WordListField(metadata={
        "description": "only keywords whose ranking page link contains one of these texts, comma-separated (help)"})
    exclude_homepage = Flag(metadata={"description": "true leaves out the keywords the home page ranks for"})
    adult = ChoiceField(["exclude", "include", "only"], load_default="exclude", metadata={
        "description": "adult keywords: exclude (default), include, only"})
    page = _page(MAX_LIST_PAGE, ROWS_PER_PAGE, "keywords")

    @validates_schema
    def _check(self, data, **kwargs):
        _check_ranges(data, refs.ORGANIC_RANGES)
        if data.get("include_match") and not data.get("include"):
            raise ValidationError("include_match needs `include`.", "include_match")


class PaidKeywordsSchema(BaseSchema):
    domain = _domain()
    country = _country()
    type = ChoiceField(dict(refs.PAID_TYPES), load_default=refs.PAID_TYPES["top"], metadata={
        "description": "top (default): the keywords the domain buys; new: the ones it started buying"})
    sort_by = _sort_by(refs.PAID_SORTS, "search_volume")
    sort_order = _sort_order()
    min_search_volume = _min("monthly search volume")
    max_search_volume = _max("monthly search volume")
    min_ranking_difficulty = _min("ranking difficulty (0-100)")
    max_ranking_difficulty = _max("ranking difficulty (0-100)")
    min_cost_per_click = _min("cost per click (broad match)")
    max_cost_per_click = _max("cost per click (broad match)")
    min_monthly_cost = _min("monthly cost (broad match)")
    max_monthly_cost = _max("monthly cost (broad match)")
    include = _include()
    exclude = _exclude()
    page = _page(MAX_LIST_PAGE, ROWS_PER_PAGE, "keywords")

    @validates_schema
    def _check(self, data, **kwargs):
        _check_ranges(data, refs.PAID_RANGES)


class BacklinksSchema(BaseSchema):
    domain = _domain()
    country = _country()
    types = CommaListField(value_map=dict(refs.BACKLINK_TYPES), max_items=len(refs.BACKLINK_TYPES), metadata={
        "description": "only backlinks from these kinds of pages, comma-separated: " + ", ".join(refs.BACKLINK_TYPES)})
    sort_by = _sort_by(refs.BACKLINK_SORTS, "the site's own order")
    sort_order = _sort_order()
    exclude_domains = DomainListField(max_items=MAX_WORDS, metadata={
        "description": "leave out backlinks from these domains, comma-separated"})
    include = WordListField(metadata={
        "description": "only backlinks from pages with one of these words in their link or text, comma-separated "
                       "(basketball)"})
    links_to = DomainListField(max_items=MAX_WORDS, metadata={
        "description": "only pages that also link to one of these domains, comma-separated (adidas.com)"})
    not_links_to = DomainListField(max_items=MAX_WORDS, metadata={
        "description": "leave out pages that also link to one of these domains, comma-separated (youtube.com)"})
    page = _page(MAX_LIST_PAGE, ROWS_PER_PAGE, "backlinks")

    @validates_schema
    def _check(self, data, **kwargs):
        if data.get("sort_order") and not data.get("sort_by"):
            raise ValidationError("sort_order needs `sort_by` (this list has no order of its own to turn).", "sort_order")


class DomainAdsSchema(BaseSchema):
    domain = _domain()
    country = _country()
    filter = QueryField(required=False, load_default=None, max_length=80, metadata={
        "description": "only the bought keywords that contain this text (jordan)"})
    page = _page(MAX_ADS_PAGE, AD_KEYWORDS_PER_PAGE, "keywords with their ads")


def _this_month():
    today = date.today()
    return f"{today.year:04d}-{today.month:02d}"


class RankingHistorySchema(BaseSchema):
    domain = _domain()
    country = _country()
    type = ChoiceField(dict(refs.HISTORY_TYPES), load_default=refs.HISTORY_TYPES["most_valuable"], metadata={
        "description": "which keywords: " + ", ".join(refs.HISTORY_TYPES) + " (default most_valuable)"})
    start = YearMonthField(bound="past", metadata={
        "description": f"first month, YYYY-MM (default: {DEFAULT_HISTORY_MONTHS} months before `end`)"})
    end = YearMonthField(bound="past", metadata={
        "description": f"last month, YYYY-MM (default: this month); at most {MAX_HISTORY_MONTHS} months after `start`"})
    sort_by = _sort_by(refs.HISTORY_SORTS, "the list's own order")
    sort_order = _sort_order()
    min_search_volume = _min("monthly search volume")
    max_search_volume = _max("monthly search volume")
    min_end_rank = _min("rank in the last month")
    max_end_rank = _max("rank in the last month")
    include = _include()
    page = _page(MAX_LIST_PAGE, ROWS_PER_PAGE, "keywords")

    @validates_schema
    def _check(self, data, **kwargs):
        _check_ranges(data, refs.HISTORY_RANGES)
        if data.get("sort_order") and not data.get("sort_by"):
            raise ValidationError("sort_order needs `sort_by` (this list has no order of its own to turn).", "sort_order")
        start, end = self._months(data)
        if start > end:
            raise ValidationError("start is after `end`.", "start")
        if start < refs.months_before(end, MAX_HISTORY_MONTHS):
            raise ValidationError(f"start is more than {MAX_HISTORY_MONTHS} months before `end`: "
                                  "the site answers no keywords for a longer range.", "start")

    @staticmethod
    def _months(data):
        end = data.get("end") or _this_month()
        return data.get("start") or refs.months_before(end, DEFAULT_HISTORY_MONTHS), end

    @post_load
    def _fill_months(self, data, **kwargs):
        """The months asked for are part of the answer's cache key."""
        data["start"], data["end"] = self._months(data)
        return data


class KeywordGapSchema(BaseSchema):
    domains = DomainListField(required=True, max_items=MAX_GAP_DOMAINS, metadata={
        "description": f"1-{MAX_GAP_DOMAINS} domains whose keywords to list, comma-separated (adidas.com,puma.com)"})
    exclude = DomainListField(max_items=MAX_GAP_DOMAINS, metadata={
        "description": "leave out the keywords these domains have, comma-separated: domains=adidas.com,puma.com with "
                       "exclude=nike.com lists what nike.com is missing"})
    match = ChoiceField(["all", "any"], load_default="all", metadata={
        "description": "all (default): keywords every one of `domains` has; any: keywords at least one has"})
    search = ChoiceField(["organic", "paid"], load_default="organic", metadata={
        "description": "organic (default): keywords the domains rank for; paid: keywords they buy ads on"})
    questions = Flag(metadata={"description": "true keeps only keywords that are questions (organic search only)"})
    country = _country()
    page = _page(MAX_LIST_PAGE, ROWS_PER_PAGE, "keywords")

    @validates_schema
    def _check(self, data, **kwargs):
        domains, exclude = data.get("domains") or [], data.get("exclude") or []
        if len(domains) + len(exclude) < 2:
            raise ValidationError("A comparison needs two domains: give two in `domains`, or one more in `exclude`.",
                                  "domains")
        both = [d for d in domains if d in exclude]
        if both:
            raise ValidationError(f"{both[0]} is in `domains` and in `exclude`.", "exclude")
        if data.get("questions") is not None and data.get("search") == "paid":
            raise ValidationError("questions works with search=organic only.", "questions")


class AdRecommendationsSchema(BaseSchema):
    domain = _domain()
    competitors = DomainListField(max_items=MAX_GAP_DOMAINS, metadata={
        "description": "the competitors whose keywords to recommend, comma-separated "
                       "(default: the paid competitors the site finds for the domain)"})
    country = _country()
    page = _page(MAX_RECOMMENDATIONS_PAGE, f"{RECOMMENDATIONS_PER_PAGE:,}", "keywords")


class DomainSearchSchema(BaseSchema):
    query = QueryField(max_length=100, metadata={"description": "words of the domain name to look for (nike)"})
    country = _country()


class SuggestionsSchema(BaseSchema):
    query = QueryField(max_length=100, metadata={"description": "the first letters typed (nik, running sh)"})


# ---- keywords ------------------------------------------------------------------------

class KeywordSchema(BaseSchema):
    keyword = _keyword()
    country = _country()


class KeywordsBulkSchema(BaseSchema):
    keywords = KeywordListField(required=True, max_items=MAX_BULK, metadata={
        "description": f"up to {MAX_BULK} keywords, comma-separated (running shoes,nike shoes)"})
    country = _country()


class RelatedKeywordsSchema(BaseSchema):
    keyword = _keyword()
    country = _country()
    type = ChoiceField(dict(refs.RELATED_TYPES), load_default=refs.RELATED_TYPES["similar"], metadata={
        "description": "which list: " + ", ".join(refs.RELATED_TYPES) + " (default similar)"})
    # Without a sort each list keeps its own order: similar and questions come by search volume, the
    # other three do not (transactional opened with keywords of 12 and 28 searches, 2026-12-07).
    sort_by = _sort_by(refs.RELATED_SORTS, "the list's own order")
    sort_order = _sort_order()
    min_search_volume = _min("monthly search volume")
    max_search_volume = _max("monthly search volume")
    min_word_count = _min("number of words")
    max_word_count = _max("number of words")
    include = _include()
    exclude = _exclude()
    page = _page(MAX_LIST_PAGE, ROWS_PER_PAGE, "keywords")

    @validates_schema
    def _check(self, data, **kwargs):
        _check_ranges(data, refs.RELATED_RANGES)


class KeywordHistorySchema(BaseSchema):
    keyword = _keyword()
    domains = DomainListField(max_items=MAX_HISTORY_DOMAINS, metadata={
        "description": f"up to {MAX_HISTORY_DOMAINS} domains whose rank to follow, comma-separated "
                       "(default: the ten top results of the keyword)"})
    country = _country()


class KeywordBacklinksSchema(BaseSchema):
    keyword = _keyword()
    country = _country()
    page = _page(MAX_LIST_PAGE, ROWS_PER_PAGE, "backlinks")
