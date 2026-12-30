
from fraunhofer import fetch_fraunhofer_jobs
from datetime import datetime, timezone


def main():

    jobs = fetch_fraunhofer_jobs(
        max_pages=2,
        max_jobs=5
    )

    print("\n" + "=" * 70)
    print("FRAUNHOFER INTEGRATION TEST")
    print("=" * 70)

    print(f"\nTotal jobs fetched: {len(jobs)}")

    for index, job in enumerate(jobs, start=1):

        print("\n" + "-" * 70)
        print(f"JOB {index}")
        print("-" * 70)

        print("Title:", job["title"])
        print("Company:", job["company_name"])
        print("Location:", job["location"])
        print("Source:", job["source"])
        print("Job ID:", job["job_id"])
        print("Remote:", job["remote"])
        print("Tags:", job["tags"])
        print("URL:", job["url"])

        if job["created_at"] is not None:

            date = datetime.fromtimestamp(
                job["created_at"],
                tz=timezone.utc
            )

            print("Published:", date)

        else:

            print("Published: Unknown")

        print(
            "Description length:",
            len(job["description"])
        )

        print(
            "Description preview:",
            job["description"][:700]
        )

    print("\nIntegration test completed.")


if __name__ == "__main__":
    main()
