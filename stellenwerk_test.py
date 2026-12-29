
import requests
import json
import time
from bs4 import BeautifulSoup
from urllib.parse import urljoin

BASE_URL = "https://www.stellenwerk.de/erlangen-nuernberg"

headers = {
    "User-Agent": "Mozilla/5.0"
}

response = requests.get(BASE_URL, headers=headers, timeout=30)
response.raise_for_status()
response.encoding = "utf-8"

soup = BeautifulSoup(response.text, "html.parser")

keywords = [
    "masterarbeit",
    "thesis",
    "werkstudent",
    "praktikum",
    "student",
    "research"
]

job_urls = []

for link in soup.find_all("a", href=True):

    title = link.get_text(" ", strip=True)
    href = urljoin(BASE_URL + "/", link["href"])

    if (
        any(word in title.lower() for word in keywords)
        and href.startswith(BASE_URL + "/")
        and href not in job_urls
    ):
        job_urls.append(href)

print("Listings found:", len(job_urls))

for url in job_urls[:5]:

    print("\n" + "=" * 60)
    print("JOB URL:", url)

    try:
        job_response = requests.get(
            url,
            headers=headers,
            timeout=30
        )
        job_response.raise_for_status()
        job_response.encoding = "utf-8"

        job_soup = BeautifulSoup(
            job_response.text,
            "html.parser"
        )

        # Look for structured JobPosting data
        found_structured_data = False

        for script in job_soup.find_all(
            "script",
            type="application/ld+json"
        ):

            try:
                data = json.loads(script.string or script.get_text())

                items = data if isinstance(data, list) else [data]

                for item in items:
                    if isinstance(item, dict):
                        print("\nSTRUCTURED DATA:")
                        print(json.dumps(
                            item,
                            indent=2,
                            ensure_ascii=False
                        )[:5000])

                        found_structured_data = True

            except json.JSONDecodeError:
                continue

        if not found_structured_data:
            print("No structured JobPosting data found.")

        print("\nPAGE TITLE:")
        print(
            job_soup.title.get_text(strip=True)
            if job_soup.title else "Not found"
        )

        print("\nH1:")
        h1 = job_soup.find("h1")
        print(h1.get_text(" ", strip=True) if h1 else "Not found")

    except requests.RequestException as error:
        print("Error:", error)

    time.sleep(2)

print("\nINSPECTION FINISHED")
