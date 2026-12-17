"""Thin client for the public BZP read API of ezamowienia.gov.pl (no auth)."""
from datetime import date
from html.parser import HTMLParser
import re
import threading
import time

import httpx

BASE_URL = "https://ezamowienia.gov.pl/mo-board/api/v1"
MAX_PAGE = 500  # server-side limit for PageSize
MIN_INTERVAL = 2.0  # seconds between requests (max 30/min)

NOTICE_TYPES = [
    "ContractNotice", "TenderResultNotice", "NoticeUpdateNotice", "ContractPerformingNotice",
    "AgreementUpdateNotice", "AgreementIntentionNotice", "SmallContractNotice",
    "CircumstancesFulfillmentNotice", "CompetitionNotice", "CompetitionResultNotice",
    "ConcessionNotice", "ConcessionAgreementNotice", "ConcessionUpdateAgreementNotice",
    "ConcessionIntentionAgreementNotice", "NoticeUpdateConcession",
]


class ApiError(RuntimeError):
    pass


class BzpClient:
    def __init__(self, base_url=BASE_URL, http=None, min_interval=MIN_INTERVAL):
        self.base_url = base_url
        self.http = http or httpx.Client(timeout=60, headers={"Accept": "application/json"})
        self.min_interval = min_interval
        self._last = float("-inf")
        self._lock = threading.Lock()

    def close(self):
        self.http.close()

    def _throttle(self):
        """Keep at least min_interval seconds between the starts of consecutive requests."""
        with self._lock:
            wait = self._last + self.min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()

    def _get(self, path, params=None):
        params = {k: v for k, v in (params or {}).items() if v not in (None, "")}
        self._throttle()
        r = self.http.get(f"{self.base_url}{path}", params=params)
        if r.status_code == 400:
            try:
                errors = r.json().get("errors", r.text)
            except ValueError:
                errors = r.text
            raise ApiError(f"Błąd walidacji API: {errors}")
        r.raise_for_status()
        return r.json()

    def stats(self):
        return self._get("/notice/stats")

    def notices(self, *, notice_type, date_from, date_to, page_size=100, search_after=None,
                cpv_code=None, province=None, organization_name=None, organization_city=None,
                order_type=None, notice_number=None):
        return self._get("/notice", {
            "NoticeType": notice_type,
            "PublicationDateFrom": str(date_from),
            "PublicationDateTo": str(date_to),
            "PageSize": min(max(page_size, 1), MAX_PAGE),
            "SearchAfter": search_after,
            "CpvCode": cpv_code,
            "OrganizationProvince": province,
            "OrganizationName": organization_name,
            "OrganizationCity": organization_city,
            "OrderType": order_type,
            "NoticeNumber": notice_number,
        })

    def find_notice(self, notice_number, notice_type=None):
        """Look up one notice by number, e.g. '2026/BZP 00594142/01'."""
        m = re.match(r"(\d{4})/BZP", notice_number.strip())
        if not m:
            raise ApiError("Numer ogłoszenia musi mieć postać 'RRRR/BZP NNNNNNNN/NN'.")
        # The year is that of the procedure; later notices (updates, results) may be published afterwards.
        date_from, date_to = f"{m.group(1)}-01-01", date.today().isoformat()
        for t in [notice_type] if notice_type else NOTICE_TYPES:
            found = self.notices(notice_type=t, date_from=date_from, date_to=date_to,
                                 page_size=1, notice_number=notice_number.strip())
            if found:
                return found[0]
        return None


def summarize(n):
    """Compact record without the heavy HTML body."""
    contractors = []
    for c in n.get("contractors") or []:
        if c.get("contractorName") and c not in contractors:
            contractors.append(c)
    out = {
        "noticeNumber": n.get("noticeNumber"),
        "noticeType": n.get("noticeType"),
        "publicationDate": n.get("publicationDate"),
        "orderObject": (n.get("orderObject") or "").strip() or None,
        "orderType": n.get("orderType"),
        "cpvCode": n.get("cpvCode"),
        "submittingOffersDate": n.get("submittingOffersDate"),
        "procedureResult": n.get("procedureResult"),
        "organizationName": n.get("organizationName"),
        "organizationCity": n.get("organizationCity"),
        "organizationProvince": n.get("organizationProvince"),
        "organizationNationalId": n.get("organizationNationalId"),
        "tenderId": n.get("tenderId"),
        "contractors": [
            {"name": c.get("contractorName"), "city": c.get("contractorCity"),
             "nationalId": c.get("contractorNationalId")} for c in contractors
        ] or None,
    }
    return {k: v for k, v in out.items() if v is not None}


class _TextExtractor(HTMLParser):
    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section"}

    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head"):
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head"):
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(html):
    if not html:
        return ""
    p = _TextExtractor()
    p.feed(html)
    text = "".join(p.parts).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *(\| )?", "\n", "\n" + text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
