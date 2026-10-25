import hashlib
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode

# Standard tracking parameters that do not define resource identity
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", 
    "utm_term", "utm_content", "ref", "fbclid", "gclid"
}

def normalize_url(url: str) -> str:
    """
    Normalizes a URL by lowercasing scheme/host, stripping trailing slashes,
    sorting query parameters, and removing standard tracking parameters.
    """
    url = url.strip()
    parsed = urlparse(url)
    
    # 1. Lowercase scheme and netloc (domain)
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    
    # 2. Strip trailing slash on path (unless it's just the root '/')
    path = parsed.path.rstrip("/")
    
    # 3. Filter out tracking parameters and sort remaining queries
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    filtered_pairs = [
        (k, v) for k, v in query_pairs 
        if k.lower() not in TRACKING_PARAMS
    ]
    filtered_pairs.sort(key=lambda x: x[0])
    
    clean_query = urlencode(filtered_pairs)
    
    # Reassemble without fragments (e.g. #section-1)
    normalized = urlunparse((scheme, netloc, path, "", clean_query, ""))
    return normalized

def generate_opportunity_id(canonical_url: str) -> str:
    """Generates a deterministic 16-character hex hash from a canonical URL."""
    return hashlib.sha256(canonical_url.encode("utf-8")).hexdigest()[:16]
