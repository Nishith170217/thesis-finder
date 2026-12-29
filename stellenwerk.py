
import requests
import json
import time
import re
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from datetime import datetime


STELLENWERK_URL = "https://www.stellenwerk.de/erlangen-nuernberg"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; ThesisFinder/1.0)"
}


def extract_job_posting(soup):
    """Extract JobPosting structured data from a page."""

    for script in soup.find_all(
        "script",
        type="application/ld+json"
    ):

        try:
            data = json.loads(
                script.string or script.get_text()
            )

        except json.JSONDecodeError:
            continue

        items = data if isinstance(data, list) else [data]

        for item in items:

            if not isinstance(item, dict):
                continue

            # Also support JSON-LD graphs
            if "@graph" in item:
                items.extend(item["@graph"])
                continue

            if item.get("@type") == "JobPosting":
                return item

    return None


def get_job_links(soup):
    """Find individual job listing URLs."""

    keywords = [
        "masterarbeit",
        "thesis",
        "werkstudent",
        "praktikum",
        "student",
        "research",
        "job"
    ]

    job_urls = []

    for link in soup.find_all("a", href=True):

        title = link.get_text(" ", strip=True)
        url = urljoin(STELLENWERK_URL + "/", link["href"])

        if not title:
            continue

        if not url.startswith(STELLENWERK_URL + "/"):
            continue

        if any(keyword in title.lower() for keyword in keywords):

            if url not in job_urls:
                job_urls.append(url)

    return job_urls


def fetch_stellenwerk_jobs():

    print("\nConnecting to Stellenwerk...")

    session = requests.Session()
    session.headers.update(HEADERS)

    jobs = []

    try:
        response = session.get(
            STELLENWERK_URL,
            timeout=30
        )

        response.raise_for_status()

        response.encoding = "utf-8"

        soup = BeautifulSoup(
            response.text,
            "html.parser"
        )

    except requests.RequestException as error:

        print("Stellenwerk connection failed:", error)
        return jobs

    job_urls = get_job_links(soup)

    print("Potential listings found:", len(job_urls))

    for index, url in enumerate(job_urls, start=1):

        print(f"Reading listing {index}/{len(job_urls)}...")

        try:
            job_response = session.get(
                url,
                timeout=30
            )

            job_response.raise_for_status()
            job_response.encoding = "utf-8"

            job_soup = BeautifulSoup(
                job_response.text,
                "html.parser"
            )

            posting = extract_job_posting(job_soup)

            if not posting:
                print("No structured job data found.")
                continue

            title = posting.get("title", "")

            description = posting.get("description", "")

            # Remove HTML from description
            description_soup = BeautifulSoup(
                description,
                "html.parser"
            )

            clean_description = description_soup.get_text(
                " ",
                strip=True
            )

            company_data = posting.get(
                "hiringOrganization", {}
            )

            company = company_data.get("name", "")

            location_data = posting.get(
                "jobLocation", {}
            )

            if isinstance(location_data, list):
                location_data = location_data[0] if location_data else {}

            address_data = location_data.get(
                "address", {}
            )

            location = address_data.get(
                "addressLocality", ""
            )

            country = address_data.get(
                "addressCountry", ""
            )

            if isinstance(country, dict):
                country = country.get("name", "")

            if country == "DE":
                location += ", Germany"

            date_posted = posting.get("datePosted", "")

            try:
                created_at = int(
                    datetime.fromisoformat(
                        date_posted.replace("Z", "+00:00")
                    ).timestamp()
                )
            except (ValueError, AttributeError):
                created_at = 0

            full_description_lower = clean_description.lower()

            remote_keywords = [
                "100% remote",
                "100 % remote",
                "fully remote",
                "fully distributed",
                "completely remote",
                "ausschließlich remote",
                "ausschliesslich remote",
                "vollständig remote",
                "vollstaendig remote"
            ]

            remote = any(
                keyword in description.lower()
                for keyword in remote_keywords
            )

            job = {
                "title": title,
                "company_name": company,
                "location": location,
                "description": clean_description,
                "tags": [],
                "url": url,
                "created_at": created_at,
                "remote": remote,
                "source": "Stellenwerk"
            }

            jobs.append(job)

            print("Found:", title)

        except requests.RequestException as error:

            print("Could not retrieve listing:", error)

        time.sleep(2)

    session.close()

    print("\nStellenwerk jobs successfully extracted:", len(jobs))

    return jobs
