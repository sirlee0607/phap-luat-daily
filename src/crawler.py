
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

RSS_URLS = [
    "https://congbao.chinhphu.vn/cac-van-ban-moi-ban-hanh.rss",
]

HTML_URL = "https://vanban.chinhphu.vn/he-thong-van-ban?classid=1"
BASE_URL = "https://vanban.chinhphu.vn"
TIMEOUT = 25
MAX_RETRIES = 2

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; PhapLuatDaily/1.0)",
    "Accept": "application/rss+xml, application/xml, text/xml, text/html, */*",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}


def vietnam_today():
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()


def parse_date(value):
    if not value:
        return None

    value = str(value).strip()

    for fmt in (
        "%d/%m/%Y",
        "%Y-%m-%d",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%SZ",
    ):
        try:
            return datetime.strptime(value[:19], fmt).date()
        except ValueError:
            pass

    try:
        parsed = parsedate_to_datetime(value)
        return parsed.date() if parsed else None
    except (TypeError, ValueError, OverflowError):
        return None


def extract_document_number(text):
    if not text:
        return ""

    patterns = [
        r"\b\d+/\d{4}/VBHN-[A-ZĐ-]+\b",
        r"\b\d+/\d{4}/NĐ-CP\b",
        r"\b\d+/\d{4}/NQ-CP\b",
        r"\b\d+/\d{4}/QĐ-TTg\b",
        r"\b\d+/\d{4}/TT-[A-ZĐ-]+\b",
        r"\b\d+/\d{4}/QH\d+\b",
        r"\b\d+/\d{4}/CT-[A-ZĐ-]+\b",
        r"\b\d+/\d{4}/CĐ-[A-ZĐ-]+\b",
        r"\b\d+/\d{4}/[A-ZĐ-]+\b",
    ]

    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return match.group(0)

    return ""


def detect_document_type(so_hieu):
    value = (so_hieu or "").upper()

    types = {
        "VBHN": "Văn bản hợp nhất",
        "/NĐ-CP": "Nghị định",
        "/NQ-CP": "Nghị quyết",
        "/QĐ-TTG": "Quyết định",
        "/TT-": "Thông tư",
        "/QH": "Luật/Nghị quyết Quốc hội",
        "/CT-": "Chỉ thị",
        "/CĐ-": "Công điện",
    }

    for marker, name in types.items():
        if marker in value:
            return name

    return "Văn bản pháp luật"


def local_name(tag):
    return tag.rsplit("}", 1)[-1].lower()


def xml_value(element, names):
    for child in element.iter():
        if local_name(child.tag) not in names:
            continue

        value = (child.text or "").strip()

        if value:
            return value

        href = child.attrib.get("href")

        if href:
            return href.strip()

    return ""


def get_response(url):
    last_error = None

    for attempt in range(MAX_RETRIES + 1):
        try:
            response = requests.get(
                url,
                headers=HEADERS,
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            return response

        except requests.RequestException as exc:
            last_error = exc

            if attempt < MAX_RETRIES:
                time.sleep(1.5 * (attempt + 1))

    raise last_error


def fetch_document_details(url):
    response = get_response(url)
    soup = BeautifulSoup(response.text, "html.parser")

    page_title = (
        soup.title.get_text(" ", strip=True)
        if soup.title else ""
    )

    page_text = soup.get_text(" ", strip=True)

    number = extract_document_number(
        page_title + " " + page_text
    )

    def labelled_date(label):
        match = re.search(
            label + r"\s*:?\s*(\d{2}/\d{2}/\d{4})",
            page_text,
            flags=re.IGNORECASE,
        )
        return match.group(1) if match else ""

    title = re.sub(r"\s*[-|].*$", "", page_title).strip()

    return {
        "title": title,
        "so_hieu": number,
        "ngay_ban_hanh": labelled_date("Ban hành"),
        "ngay_hieu_luc": labelled_date("Hiệu lực"),
    }


def fetch_rss(days=3, max_items=30):
    if days < 0 or max_items < 1:
        raise ValueError("days phải >= 0 và max_items phải >= 1")

    from_date = vietnam_today() - timedelta(days=days)

    errors = []

    for feed_url in RSS_URLS:
        try:
            response = get_response(feed_url)
            root = ET.fromstring(response.content)

            items = [
                node for node in root.iter()
                if local_name(node.tag) in ("item", "entry")
            ]

            if not items:
                raise ValueError("RSS không có item hoặc entry")

            documents = []
            seen = set()

            for item in items:
                title = xml_value(item, {"title"})
                link = xml_value(item, {"link"})

                description = xml_value(
                    item,
                    {"description", "summary", "content"},
                )

                pub_date_text = xml_value(
                    item,
                    {"pubdate", "published", "updated", "date"},
                )

                if not link:
                    continue

                url = urljoin(feed_url, link)

                if url in seen:
                    continue

                seen.add(url)

                published_date = parse_date(pub_date_text)

                if published_date and published_date < from_date:
                    continue

                number = extract_document_number(
                    title + " " + description
                )

                detail = {}

                if not title or not number:
                    try:
                        detail = fetch_document_details(url)
                    except (
                        requests.RequestException,
                        ValueError,
                    ) as exc:
                        print(
                            f"Không đọc được trang chi tiết {url}: {exc}"
                        )

                title = (
                    title
                    or detail.get("title")
                    or description
                    or number
                    or "Văn bản mới"
                )

                number = number or detail.get("so_hieu", "")

                documents.append({
                    "title": title,
                    "url": url,
                    "so_hieu": number,
                    "loai": detect_document_type(number),
                    "ngay_ban_hanh": detail.get(
                        "ngay_ban_hanh", ""
                    ),
                    "ngay_hieu_luc": detail.get(
                        "ngay_hieu_luc", ""
                    ),
                    "co_quan": "",
                })

                if len(documents) >= max_items:
                    break

            print(
                f"RSS hợp lệ; tìm thấy {len(documents)} văn bản."
            )

            return documents

        except (
            requests.RequestException,
            ET.ParseError,
            ValueError,
        ) as exc:
            errors.append(
                f"{feed_url}: {type(exc).__name__}: {exc}"
            )
            print(errors[-1])

    raise RuntimeError(
        "Không đọc được nguồn RSS: " + " | ".join(errors)
    )


def fetch_html(days=3, max_items=30):
    from_date = vietnam_today() - timedelta(days=days)

    response = get_response(HTML_URL)

    soup = BeautifulSoup(response.text, "html.parser")

    documents = []
    seen = set()

    for link in soup.find_all("a", href=True):
        text = link.get_text(" ", strip=True)

        match = re.search(
            r"(.+?)\s+(\d{2}/\d{2}/\d{4})$",
            text,
        )

        if not match:
            continue

        number = match.group(1).strip()
        issue_date = match.group(2)

        document_date = parse_date(issue_date)

        if not document_date or document_date < from_date:
            continue

        url = urljoin(BASE_URL, link.get("href"))

        if url in seen:
            continue

        seen.add(url)

        parent = link.parent

        title = (
            parent.get_text(" ", strip=True).replace(text, "", 1).strip()
            if parent else ""
        )

        documents.append({
            "title": title or number,
            "url": url,
            "so_hieu": number,
            "loai": detect_document_type(number),
            "ngay_ban_hanh": issue_date,
            "ngay_hieu_luc": "",
            "co_quan": "",
        })

        if len(documents) >= max_items:
            break

    print(
        f"HTML hợp lệ; tìm thấy {len(documents)} văn bản."
    )

    return documents


def get_new_documents(days=3, max_items=30):
    try:
        return fetch_rss(
            days=days,
            max_items=max_items,
        )

    except RuntimeError as rss_error:
        print(
            "RSS gặp lỗi, thử nguồn HTML dự phòng: "
            f"{rss_error}"
        )

    try:
        return fetch_html(
            days=days,
            max_items=max_items,
        )

    except requests.RequestException as html_error:
        raise RuntimeError(
            "Cả RSS và HTML đều không lấy được dữ liệu. "
            f"RSS: {rss_error}; "
            f"HTML: {type(html_error).__name__}: {html_error}"
        ) from html_error


if __name__ == "__main__":
    documents = get_new_documents(
        days=3,
        max_items=30,
    )

    for index, document in enumerate(documents, 1):
        print("=" * 70)
        print(f"{index}. {document['so_hieu']}")
        print(document["title"])
        print(document["ngay_ban_hanh"])
        print(document["url"])
