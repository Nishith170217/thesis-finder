
from stellenwerk import fetch_stellenwerk_jobs

jobs = fetch_stellenwerk_jobs()

print("\n========== STELLENWERK RESULTS ==========")

for job in jobs:

    print("\n------------------------------")
    print("Title:", job["title"])
    print("Company:", job["company_name"])
    print("Location:", job["location"])
    print("Remote:", job["remote"])
    print("Published:", job["created_at"])
    print("Description:", job["description"][:300])
    print("URL:", job["url"])

print("\nTotal jobs:", len(jobs))
