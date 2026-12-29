from main import analyse_relevance

test_cases = [
    {
        "title": "Master's thesis in Computer Vision",
        "description": "Develop a deep learning model.",
        "expected": "DIRECT_THESIS"
    },
    {
        "title": "Masterarbeit in Deep Learning",
        "description": "Work on machine learning applications.",
        "expected": "DIRECT_THESIS"
    },
    {
        "title": "Working Student",
        "description": "A thesis may be possible after joining our team.",
        "expected": "POTENTIAL_THESIS"
    },
    {
        "title": "Working Student in Machine Learning",
        "description": "Develop machine learning applications.",
        "expected": "RELEVANT_STUDENT_JOB"
    },
    {
        "title": "Werkstudent im Bereich KI",
        "description": "Möglichkeit zur Masterarbeit im Unternehmen.",
        "expected": "POTENTIAL_THESIS"
    },
    {
        "title": "Werkstudent Softwareentwicklung",
        "description": "Wir bieten Betreuung für deine Abschlussarbeit an.",
        "expected": "POTENTIAL_THESIS"
    },

    {
        "title": "Working Student in AI",
        "description": "We do not offer Master's thesis projects.",
        "expected": "RELEVANT_STUDENT_JOB"
    }
]

for test in test_cases:
    job = {
        "title": test["title"],
        "description": test["description"],
        "tags": [],
        "location": "Germany"
    }

    evaluation = {
        "category": "Relevant Student Job / Internship",
        "matching_interests": ["machine learning"]
    }

    result = analyse_relevance(job, evaluation)

    actual = result["thesis_classification"]

    if actual == test["expected"]:
        status = "PASS"
    else:
        status = "FAIL"

    print(f"{status}: {test['title']}")
    print(f"Expected: {test['expected']}")
    print(f"Actual:   {actual}")
    print("-" * 40)