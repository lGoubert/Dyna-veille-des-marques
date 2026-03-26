"""INPI API client for trademark search."""

import logging
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

import requests
import urllib3

from cache import TrademarkCache
from config import INPI_GATEWAY, INPI_PASSWORD, INPI_USERNAME

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logger = logging.getLogger(__name__)


class INPIClient:
    """Client for the INPI API (Propriété Industrielle).

    Authentication follows the official INPI doc (cookie/XSRF flow):
    1. GET /services/uaa/api/authenticate → returns XSRF-TOKEN cookie (with 401, this is normal)
    2. POST /auth/login with credentials → returns access_token + refresh_token cookies
    3. All subsequent calls pass XSRF-TOKEN + access_token + refresh_token via cookies
    """

    def __init__(self):
        self.session = requests.Session()
        self.session.verify = False
        self.authenticated = False
        self._xsrf_token = ""
        self._access_token = ""
        self._refresh_token = ""
        self.cache = TrademarkCache()

    def authenticate(self) -> bool:
        """Authenticate with the INPI API using cookie/XSRF flow."""
        try:
            # Step 1: Get XSRF token (401 is expected — the token is in the cookies)
            self.session.get(
                f"{INPI_GATEWAY}/services/uaa/api/authenticate",
                timeout=30,
            )

            self._xsrf_token = self.session.cookies.get("XSRF-TOKEN", "")
            if not self._xsrf_token:
                logger.error("No XSRF-TOKEN received from INPI")
                return False

            logger.info("XSRF token obtained")

            # Step 2: Login with credentials
            resp = self.session.post(
                f"{INPI_GATEWAY}/auth/login",
                json={
                    "username": INPI_USERNAME,
                    "password": INPI_PASSWORD,
                    "rememberMe": True,
                },
                headers={
                    "Accept": "application/json, text/plain, */*",
                    "Content-Type": "application/json",
                    "Connection": "keep-alive",
                    "X-XSRF-TOKEN": self._xsrf_token,
                    "Cookie": f"XSRF-TOKEN={self._xsrf_token}",
                },
                timeout=30,
            )
            resp.raise_for_status()

            # Step 3: Extract access_token and refresh_token from cookies
            self._access_token = self.session.cookies.get("access_token", "")
            self._refresh_token = self.session.cookies.get("refresh_token", "")

            if not self._access_token:
                logger.error("No access_token received after login")
                return False

            self.authenticated = True
            logger.info("Successfully authenticated with INPI API")
            return True

        except requests.RequestException as e:
            logger.error("INPI authentication failed: %s", e)
            return False

    def _ensure_auth(self):
        """Ensure we are authenticated before making API calls."""
        if not self.authenticated:
            if not self.authenticate():
                raise RuntimeError("Failed to authenticate with INPI API")

    def _auth_headers(self) -> dict:
        """Build authentication headers as per INPI doc."""
        return {
            "X-XSRF-TOKEN": self._xsrf_token,
            "Cookie": (
                f"XSRF-TOKEN={self._xsrf_token}; "
                f"access_token={self._access_token}; "
                f"session_token={self._refresh_token}"
            ),
        }

    def _request_with_retry(self, method: str, url: str, max_retries: int = 3, **kwargs) -> requests.Response:
        """Make an HTTP request with retry on 429 (rate limit) and throttling."""
        for attempt in range(max_retries):
            # Throttle: wait between requests to avoid 429
            time.sleep(1)

            resp = self.session.request(method, url, **kwargs)

            if resp.status_code != 429:
                return resp

            # Use server-provided retry delay if available
            retry_after = resp.headers.get("X-Rate-Limit-Retry-After-Seconds")
            if retry_after:
                wait = int(retry_after) + 1
            else:
                wait = 2 ** attempt * 3

            try:
                msg = resp.json().get("message", "")
            except Exception:
                msg = resp.text[:100]

            logger.warning(
                "Rate limited (429), retry in %ds (%d/%d) — %s",
                wait, attempt + 1, max_retries, msg,
            )
            time.sleep(wait)

        return resp  # Return last response even if still 429

    def search_recent_trademarks(
        self,
        days_back: int = 30,
        max_results: int = 200,
        nice_classes: list[int] | None = None,
    ) -> list[dict]:
        """Search for trademarks filed in the last N days.

        Args:
            days_back: Number of days to look back.
            max_results: Maximum number of results to return.
            nice_classes: If set, filter to these Nice classes only (e.g. [36, 37, 43]).

        Returns normalized dicts with keys: name, registration_number, applicant,
        filing_date, status, image_href, notice_href.
        """
        self._ensure_auth()

        date_from = (datetime.now() - timedelta(days=days_back)).strftime("%Y%m%d")
        date_to = datetime.now().strftime("%Y%m%d")

        # Build INPI query with optional Nice class filter
        query = f"[ApplicationDate={date_from}:{date_to}]"
        if nice_classes:
            classes_str = " OU ".join(str(c) for c in nice_classes)
            query += f" ET [ClassNumber=({classes_str})]"

        payload = {
            "collections": ["FR"],
            "query": query,
            "size": min(max_results, 200),
            "position": 0,
        }

        all_results = []
        position = 0

        while position < max_results:
            payload["position"] = position

            try:
                resp = self._request_with_retry(
                    "POST",
                    f"{INPI_GATEWAY}/services/apidiffusion/api/marques/search",
                    json=payload,
                    headers={
                        "Accept": "application/json",
                        "Content-Type": "application/json",
                        **self._auth_headers(),
                    },
                    timeout=60,
                )
                resp.raise_for_status()
                data = resp.json()

                # INPI API returns results under "results" key
                results = data.get("results", data.get("result", []))
                if isinstance(results, dict):
                    results = results.get("hits", [])
                if not isinstance(results, list):
                    results = []

                total_count = data.get("metadata", {}).get("count", 0)
                if position == 0:
                    logger.info("INPI search: %d total matches for query", total_count)

                if not results:
                    break

                # Normalize each result from the fields array format
                for raw in results:
                    normalized = self._normalize_search_result(raw)
                    all_results.append(normalized)

                position += len(results)

                if len(results) < payload["size"]:
                    break

            except requests.RequestException as e:
                logger.error("INPI search failed: %s", e)
                break

        logger.info(
            "Found %d trademarks filed between %s and %s",
            len(all_results),
            date_from,
            date_to,
        )
        return all_results

    def _normalize_search_result(self, raw: dict) -> dict:
        """Normalize a search result from the INPI fields array format.

        INPI search returns: {documentId, xml: {href}, image: {href}, fields: [{name, value}]}
        """
        fields = {}
        for f in raw.get("fields", []):
            fields[f.get("name", "")] = f.get("value", "")

        doc_id = raw.get("documentId", "")

        return {
            "name": fields.get("Mark", ""),
            "registration_number": f"FR{fields.get('ApplicationNumber', doc_id)}",
            "applicant": fields.get("DEPOSANT", ""),
            "status": fields.get("MarkCurrentStatusCode", ""),
            "filing_date": "",  # Not in search results, enriched via notice
            "nice_classes": [],  # Not in search results, enriched via notice
            "is_figurative": False,  # Not in search results, enriched via notice
            "image_href": raw.get("image", {}).get("href", ""),
            "notice_href": raw.get("xml", {}).get("href", ""),
            "raw_fields": fields,
        }

    def enrich_from_notice(self, trademark: dict) -> dict:
        """Enrich a search result with data from the XML notice (Nice classes, mark type, dates)."""
        reg_number = trademark.get("registration_number", "")
        if not reg_number:
            return trademark

        xml_data = self._get_notice_xml(reg_number)
        if not xml_data:
            return trademark

        try:
            root = ET.fromstring(xml_data)

            # Filing date
            app_date = root.findtext("ApplicationDate", "")
            if app_date:
                trademark["filing_date"] = app_date

            # Mark type (Word, Figurative, etc.)
            mark_feature = root.findtext("MarkFeature", "")
            trademark["is_figurative"] = mark_feature.lower() in (
                "figurative", "semi-figurative", "combined",
            )
            trademark["mark_feature"] = mark_feature

            # Nice classes
            nice_classes = []
            for class_desc in root.iter("ClassDescription"):
                class_num = class_desc.findtext("ClassNumber", "")
                if class_num:
                    nice_classes.append(int(class_num))
            trademark["nice_classes"] = nice_classes

            # Vienna classification codes (figurative elements)
            vienna_codes = []
            for vc in root.iter("ViennaClassification"):
                code = vc.text or vc.findtext("ViennaCode", "")
                if code and code.strip():
                    vienna_codes.append(code.strip())
            # Alternative XML structure
            if not vienna_codes:
                for vc in root.iter("ViennaCodeEntry"):
                    code = vc.text or vc.findtext("Code", "")
                    if code and code.strip():
                        vienna_codes.append(code.strip())
            trademark["vienna_codes"] = vienna_codes

            # Name fallback from notice
            if not trademark.get("name"):
                trademark["name"] = root.findtext(".//MarkVerbalElementText", "")

        except ET.ParseError as e:
            logger.error("Failed to parse notice XML for %s: %s", reg_number, e)

        return trademark

    def _get_notice_xml(self, registration_number: str) -> str | None:
        """Get the XML notice for a trademark (cached)."""
        # Check cache first
        if self.cache:
            cached = self.cache.get_notice(registration_number)
            if cached:
                logger.debug("Cache hit for notice %s", registration_number)
                return cached

        self._ensure_auth()

        try:
            resp = self._request_with_retry(
                "GET",
                f"{INPI_GATEWAY}/services/apidiffusion/api/marques/notice/{registration_number}",
                headers={
                    "Accept": "application/xml",
                    **self._auth_headers(),
                },
                timeout=30,
            )
            if resp.status_code == 404:
                return None
            resp.raise_for_status()

            # Validate that we got XML, not an error page
            text = resp.text.strip()
            if not text or not text.startswith("<?xml") and not text.startswith("<TradeMark"):
                logger.warning("Non-XML response for %s (status %d): %s", registration_number, resp.status_code, text[:100])
                return None

            # Store in cache
            if self.cache:
                self.cache.put_notice(registration_number, text)
            return text

        except requests.RequestException as e:
            logger.error("Failed to get notice for %s: %s", registration_number, e)
            return None

    def get_trademark_image(self, registration_number: str) -> bytes | None:
        """Download the logo/image of a trademark (cached)."""
        # Check cache first
        if self.cache:
            in_cache, cached_image = self.cache.get_image(registration_number)
            if in_cache:
                logger.debug("Cache hit for image %s", registration_number)
                return cached_image

        self._ensure_auth()

        try:
            resp = self._request_with_retry(
                "GET",
                f"{INPI_GATEWAY}/services/apidiffusion/api/marques/image/{registration_number}/std",
                headers={
                    "Accept": "image/png",
                    **self._auth_headers(),
                },
                timeout=30,
            )
            if resp.status_code == 404:
                if self.cache:
                    self.cache.put_image(registration_number, None)
                return None
            resp.raise_for_status()

            if self.cache:
                self.cache.put_image(registration_number, resp.content)
            return resp.content

        except requests.RequestException as e:
            logger.error("Failed to get image for %s: %s", registration_number, e)
            return None
