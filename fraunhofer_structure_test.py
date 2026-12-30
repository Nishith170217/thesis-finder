
import requests
import json
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from html import unescape

from fraunhofer import FRAUNHOFER_SEARCH_URL, HEADERS


def inspect_fraunhofer():

    session = requests.Session()
    session.headers.update(HEADERS)

    response = session.get(
        FRAUNHOFER_SEARCH_URL,
        timeout=30
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    # 1. Inspect pagination
    print("\n========== PAGINATION ==========")

    for link in soup.find_all("a", href=True):

        href = unescape(link["href"])
        text = link.get_text(" ", strip=True)

        if any(word in href.lower() for word in [
            "startrow", "page=", "offset="
        ]):
            print("Text:", text)
            print("URL:", urljoin(response.url, href))

    # 2. Find job listings
    print("\n========== JOB LISTINGS ==========")

    jobs = {}

    for link in soup.find_all("a", href=True):

        url = urljoin(
            response.url,
            unescape(link["href"])
        )

        title = link.get_text(" ", strip=True)

        if "/job/" in url.lower() and title:
            jobs[url] = title

    print("Total listings on first page:", len(jobs))

    if not jobs:
        print("No job listings found.")
        return

    # 3. Inspect the first job
    job_url = next(iter(jobs))

    print("\n========== DETAIL PAGE ==========")
    print("URL:", job_url)

    detail_response = session.get(job_url, timeout=30)
    detail_response.raise_for_status()

    detail_soup = BeautifulSoup(
        detail_response.text,
        "html.parser"
    )

    # 4. Inspect structured data
    print("\n========== JSON-LD DATA ==========")

    scripts = detail_soup.find_all(
        "script",
        type="application/ld+json"
    )

    if not scripts:
        print("No JSON-LD data found.")

    for script in scripts:
        try:
            data = json.loads(
                script.string or script.get_text()
            )
            print(json.dumps(
                data,
                indent=2,
                ensure_ascii=False
            )[:8000])

        except json.JSONDecodeError:
            print("Invalid JSON-LD data.")

    # 5. Inspect metadata
    print("\n========== METADATA ==========")

    for element in detail_soup.find_all(
        attrs={"itemprop": True}
    ):
        print(
            "Itemprop:", element.get("itemprop"),
            "| Value:",
            element.get("content")
            or element.get_text(" ", strip=True)[:200]
        )

    # 6. Inspect possible description containers
    print("\n========== DESCRIPTION CONTAINERS ==========")

    selectors = [
        ".jobdescription",
        ".job-description",
        ".jobDescription",
        ".jobdescription-container",
        "[itemprop='description']",
        "[data-careersite-propertyid='description']",
        "#jobDescription",
        "main",
        "article"
    ]

    for selector in selectors:

        elements = detail_soup.select(selector)

        for element in elements[:2]:

            text = element.get_text(" ", strip=True)

            print("\nSelector:", selector)
            print("Text length:", len(text))
            print("Preview:", text[:500])

    # 7. Inspect headings
    print("\n========== HEADINGS ==========")

    for heading in detail_soup.find_all(
        ["h1", "h2", "h3"]
    ):
        print(
            heading.name,
            heading.get_text(" ", strip=True)
        )

    session.close()

    print("\n========== INSPECTION COMPLETED ==========")


if __name__ == "__main__":
    inspect_fraunhofer()
