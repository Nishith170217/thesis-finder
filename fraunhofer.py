
import requests
import re
import time

from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlsplit, parse_qs
from html import unescape
from datetime import datetime, timezone


FRAUNHOFER_SEARCH_URL = (
    "https://jobs.fraunhofer.de/search/"
    "?createNewAlert=false"
    "&q="
    "&locationsearch="
    "&optionsFacetsDD_customfield1=Thesis"
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )
}

REQUEST_DELAY = 2
REQUEST_TIMEOUT = 30


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def clean_text(text):

    if not text:
        return ""

    text = unescape(text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()


def extract_metadata(soup, property_name):

    element = soup.find(
        attrs={"itemprop": property_name}
    )

    if not element:
        return ""

    value = (
        element.get("content")
        or element.get_text(" ", strip=True)
    )

    return clean_text(value)


def extract_job_id(url):

    match = re.search(
        r"/(\d+)/?$",
        urlsplit(url).path
    )

    return match.group(1) if match else None


def parse_date(date_text):

    if not date_text:
        return None

    formats = [
        "%a %b %d %H:%M:%S UTC %Y",
        "%b %d, %Y",
        "%Y-%m-%d"
    ]

    for date_format in formats:

        try:
            parsed_date = datetime.strptime(
                date_text,
                date_format
            )

            return int(
                parsed_date.replace(
                    tzinfo=timezone.utc
                ).timestamp()
            )

        except ValueError:
            continue

    return None


def normalize_location(location):

    if not location:
        return ""

    location = re.sub(
        r"\bDE\b",
        "Germany",
        location
    )

    return clean_text(location)


def detect_remote(description):

    remote_patterns = [
        r"\bfully remote\b",
        r"\b100\s*%\s*remote\b",
        r"\bfully work from home\b",
        r"\b100\s*%\s*homeoffice\b"
    ]

    return any(
        re.search(pattern, description, re.IGNORECASE)
        for pattern in remote_patterns
    )


# ==========================================
# FETCH ALL JOB LISTING URLS
# ==========================================

def fetch_job_links(session, max_pages=None):

    jobs = {}
    visited_pages = set()

    next_url = FRAUNHOFER_SEARCH_URL
    page_number = 1

    while next_url:

        if max_pages and page_number > max_pages:
            break

        if next_url in visited_pages:
            break

        visited_pages.add(next_url)

        print(
            f"Fetching Fraunhofer search page "
            f"{page_number}..."
        )

        response = session.get(
            next_url,
            timeout=REQUEST_TIMEOUT
        )
        response.raise_for_status()

        soup = BeautifulSoup(
            response.text,
            "html.parser"
        )

        previous_count = len(jobs)

        for link in soup.find_all("a", href=True):

            url = urljoin(
                response.url,
                unescape(link["href"])
            )

            parsed_url = urlsplit(url)

            if parsed_url.hostname != "jobs.fraunhofer.de":
                continue

            if "/job/" not in parsed_url.path:
                continue

            title = clean_text(
                link.get_text(" ", strip=True)
            )

            job_id = extract_job_id(url)

            if not title or not job_id:
                continue

            if job_id not in jobs:

                jobs[job_id] = {
                    "title": title,
                    "url": url,
                    "job_id": job_id
                }

        new_jobs = len(jobs) - previous_count

        print(f"New listings found: {new_jobs}")

        # Stop if a page repeats the same listings
        if new_jobs == 0:
            break

        # Find the next pagination link
        next_url = None

        for link in soup.find_all("a", href=True):

            text = link.get_text(" ", strip=True)

            href = unescape(link["href"])

            candidate = urljoin(response.url, href)
            parsed_candidate = urlsplit(candidate)

            if (
                text == "»"
                and parsed_candidate.hostname
                == "jobs.fraunhofer.de"
                and "startrow" in parse_qs(
                    parsed_candidate.query
                )
            ):

                next_url = candidate
                break

        page_number += 1

        if next_url:
            time.sleep(REQUEST_DELAY)

    print(
        f"Total unique Fraunhofer listings: {len(jobs)}"
    )

    return list(jobs.values())


# ==========================================
# FETCH INDIVIDUAL JOB DETAILS
# ==========================================

def fetch_job_details(session, listing):

    url = listing["url"]

    response = session.get(
        url,
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()

    soup = BeautifulSoup(
        response.text,
        "html.parser"
    )

    title = (
        extract_metadata(soup, "title")
        or listing["title"]
    )

    company = (
        extract_metadata(soup, "hiringOrganization")
        or "Fraunhofer-Gesellschaft"
    )

    location = normalize_location(
        extract_metadata(soup, "streetAddress")
    )

    description = extract_metadata(
        soup,
        "description"
    )

    date_text = extract_metadata(
        soup,
        "datePosted"
    )

    industry = extract_metadata(
        soup,
        "industry"
    )

    tags = [
        clean_text(tag)
        for tag in industry.split(",")
        if tag.strip()
    ]

    if not description:

        print(f"Warning: Missing description: {title}")

        return None

    return {
        "title": title,
        "company_name": company,
        "location": location,
        "description": description,
        "tags": tags,
        "url": url,
        "created_at": parse_date(date_text),
        "remote": detect_remote(description),
        "source": "Fraunhofer",
        "job_id": listing["job_id"]
    }


# ==========================================
# MAIN FRAUNHOFER FETCH FUNCTION
# ==========================================

def fetch_fraunhofer_jobs(
    max_pages=None,
    max_jobs=None
):

    jobs = []

    print("\nConnecting to Fraunhofer job portal...")

    with requests.Session() as session:

        session.headers.update(HEADERS)

        try:

            listings = fetch_job_links(
                session,
                max_pages=max_pages
            )

        except requests.RequestException as error:

            print(f"Fraunhofer search failed: {error}")

            return jobs

        if max_jobs is not None:
            listings = listings[:max_jobs]

        total = len(listings)

        print(
            f"\nFetching details for {total} jobs..."
        )

        for index, listing in enumerate(
            listings,
            start=1
        ):

            print(
                f"[{index}/{total}] "
                f"{listing['title']}"
            )

            try:

                job = fetch_job_details(
                    session,
                    listing
                )

                if job:
                    jobs.append(job)

            except requests.RequestException as error:

                print(
                    f"Failed to fetch job details: "
                    f"{error}"
                )

            if index < total:
                time.sleep(REQUEST_DELAY)

    print(
        f"\nSuccessfully fetched "
        f"{len(jobs)} Fraunhofer jobs."
    )

    return jobs
