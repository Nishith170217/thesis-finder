
import requests
from bs4 import BeautifulSoup
import csv
from urllib.parse import urljoin

# --------------------------------------------------
# 1. Fraunhofer thesis search URL
# --------------------------------------------------

URL = (
    "https://jobs.fraunhofer.de/search/"
    "?createNewAlert=false"
    "&q="
    "&locationsearch="
    "&optionsFacetsDD_customfield1=Thesis"
)

# --------------------------------------------------
# 2. Request the webpage
# --------------------------------------------------

headers = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )
}

print("Connecting to Fraunhofer job portal...")

try:
    response = requests.get(
        URL,
        headers=headers,
        timeout=30
    )

    print("Status code:", response.status_code)
    print("Final URL:", response.url)

    response.raise_for_status()

except requests.RequestException as error:
    print("Error connecting to Fraunhofer:", error)
    raise SystemExit(1)

# --------------------------------------------------
# 3. Parse HTML
# --------------------------------------------------

soup = BeautifulSoup(response.text, "html.parser")

print("HTML length:", len(response.text))
print("Page title:", soup.title.get_text(strip=True) if soup.title else "Not found")

# --------------------------------------------------
# 4. Extract job listings
# --------------------------------------------------

jobs = []
seen_urls = set()

print("\nSearching for job listings...\n")

for link in soup.find_all("a", href=True):

    title = link.get_text(" ", strip=True)
    job_url = urljoin(response.url, link["href"])

    if not title:
        continue

    # Skip navigation and unrelated links
    if "/job/" not in job_url.lower():
        continue

    if job_url in seen_urls:
        continue

    seen_urls.add(job_url)

    jobs.append({
        "title": title,
        "url": job_url
    })

# --------------------------------------------------
# 5. Display results
# --------------------------------------------------

print("=" * 70)
print("FRAUNHOFER THESIS LISTINGS")
print("=" * 70)

if jobs:

    for index, job in enumerate(jobs, start=1):

        print(f"\n{index}. {job['title']}")
        print("URL:", job["url"])

else:
    print("No job listings found using the current URL pattern.")

print("\nTotal listings found:", len(jobs))

# --------------------------------------------------
# 6. Save results to CSV
# --------------------------------------------------

if jobs:

    filename = "fraunhofer_jobs_test.csv"

    with open(filename, "w", newline="", encoding="utf-8-sig") as file:

        writer = csv.DictWriter(
            file,
            fieldnames=["title", "url"]
        )

        writer.writeheader()
        writer.writerows(jobs)

    print(f"\nListings saved to: {filename}")

print("\nFraunhofer test completed.")


from html import unescape

if jobs:
    print("\n" + "=" * 70)
    print("INSPECTING FIRST JOB DETAIL PAGE")
    print("=" * 70)

    job_url = unescape(jobs[0]["url"])

    detail_response = requests.get(
        job_url,
        headers=headers,
        timeout=30
    )

    print("Detail page status:", detail_response.status_code)

    detail_response.raise_for_status()

    detail_soup = BeautifulSoup(
        detail_response.text,
        "html.parser"
    )

    print("\nPage title:")
    print(
        detail_soup.title.get_text(strip=True)
        if detail_soup.title else "Not found"
    )

    # Remove scripts and styles
    for element in detail_soup(["script", "style", "noscript"]):
        element.decompose()

    page_text = detail_soup.get_text(
        separator="\n",
        strip=True
    )

    print("\nJob description preview:")
    print(page_text[:5000])
