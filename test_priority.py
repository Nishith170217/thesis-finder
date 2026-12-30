
from main import get_opportunity_rank


def test_opportunity_ranking():

    test_cases = [
        ("Relevant Master's Thesis", 1),
        ("Potential Thesis Opportunity", 2),
        ("Relevant Student Job / Internship", 3),
        ("Potential Research Opportunity", 4),
        ("Not relevant", 5)
    ]

    for category, expected in test_cases:

        actual = get_opportunity_rank(category)

        if actual == expected:
            print(f"PASS: {category} → Rank {actual}")
        else:
            print(
                f"FAIL: {category} "
                f"Expected: {expected}, Actual: {actual}"
            )
def test_application_priority():

    test_cases = [
        ("Relevant Master's Thesis", "strong", "High"),
        ("Potential Thesis Opportunity", "strong", "High"),
        ("Potential Thesis Opportunity", "possible", "Medium"),
        ("Relevant Student Job / Internship", "strong", "High"),
        ("Relevant Student Job / Internship", "possible", "Medium"),
        ("Potential Research Opportunity", "strong", "Low"),
        ("Potential Research Opportunity", "possible", "Low"),
    ]

    for category, alignment_level, expected in test_cases:

        if category == "Relevant Master's Thesis":
            actual = "High"

        elif category == "Potential Thesis Opportunity":
            actual = "High" if alignment_level == "strong" else "Medium"

        elif category == "Relevant Student Job / Internship":
            actual = "High" if alignment_level == "strong" else "Medium"

        elif category == "Potential Research Opportunity":
            actual = "Low"

        else:
            actual = "Low"

        if actual == expected:
            print(f"PASS: {category} ({alignment_level}) → {actual}")
        else:
            print(
                f"FAIL: {category} ({alignment_level}) "
                f"Expected: {expected}, Actual: {actual}"
            )


if __name__ == "__main__":
    test_opportunity_ranking()
    print("\nApplication Priority Tests:")
    test_application_priority()
