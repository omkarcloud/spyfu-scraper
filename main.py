"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from spyfu import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # a domain's SEO and PPC snapshot: organic keywords, clicks, traffic value, ad budget, strength,
    # organic and paid competitors, and its keywords in each of Spyfu's 32 countries
    save("domains_overview.json", run(schemas.DomainSchema, api.domain_overview, domain='nike.com'))

    # the domains Spyfu tracks that start with a few typed letters
    save("domains_suggestions.json", run(schemas.SuggestionsSchema, api.domain_suggestions, query='nik'))

    # domains whose name holds the words, each with its organic and paid keyword counts
    save("domains_search.json", run(schemas.DomainSearchSchema, api.domain_search, query='nike'))
