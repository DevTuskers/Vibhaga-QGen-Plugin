import re
from urllib.parse import urlsplit

SIGNAL_FIELDS = ("signal_source_url", "signal_key")
SIGNAL_KEY = re.compile(r"[a-z0-9][a-z0-9-]{1,79}")


def signal_metadata(row):
    url, key = (row.get(field) for field in SIGNAL_FIELDS)
    if (not isinstance(url, str) or len(url.encode("utf-16-le", errors="surrogatepass")) > 4096
            or not re.match(r"^https?://", url, re.I)):
        raise ValueError("signal_source_url must be an HTTP(S) URL of at most 2048 characters")
    try:
        parsed = urlsplit(url)
        valid = parsed.hostname and not re.search(r"[\s%\\<>^|`]", parsed.hostname)
        parsed.port
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("signal_source_url must be an HTTP(S) URL of at most 2048 characters")
    if not isinstance(key, str) or not SIGNAL_KEY.fullmatch(key):
        raise ValueError("signal_key must match ^[a-z0-9][a-z0-9-]{1,79}$")
    return dict(zip(SIGNAL_FIELDS, (url, key)))
