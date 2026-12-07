"""Configuration for the Spyfu Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT          port the API listens on (default 8000)
    SPYFU_PROXY   proxy URL for every request, e.g. http://user:pass@host:port
                  (default: none, requests go out from your own connection).
                  Spyfu answers your own connection: no proxy needed. Every
                  endpoint answered from a home connection in our tests.
    CACHE         0 fetches anew on every call (default 1: an answer is kept in memory for
                  a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

SPYFU_PROXY = os.environ.get("SPYFU_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
MAX_RETRIES = 3
RETRY_BACKOFF = 2
SPYFU_AD_KEYWORDS_PER_CALL = 3
SPYFU_EXIT = SPYFU_PROXY      # the exit every session leaves through: your proxy, or direct
SPYFU_MAX_ROWS = 10000
SPYFU_ROWS_PER_CALL = 5
SPYFU_TIMEOUT = 40
SPYFU_WORKERS = 16
