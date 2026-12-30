from main import evaluate_opportunity


test_cases = [
    {
        "title": "Research Assistant in Computer Vision",
        "description": "Work on deep learning and image classification.",
        "expected": True
    },
    {
        "title": "Working Student in Machine Learning",
        "description": "Develop machine learning applications.",
        "expected": False
    },
    {
        "title": "Student Assistant - AI Research Project",
        "description": "Support academic research in NLP.",
        "expected": True
    },
    {
        "title": "Chief of Staff - AI Startup",
        "description": "Manage business operations and company strategy.",
        "expected": False
    },
    {
        "title": "Working Student - Customer Success",
        "description": "Help customers use our AI research platform.",
        "expected": False
    },
    {
        "title": "Studentische Hilfskraft - School Support",
        "description": "Support educational activities and administration.",
        "expected": False
    },
    {
        "title": "Research Intern - NLP",
        "description": "Work on natural language processing and LLMs.",
        "expected": True
    },
    {
        "title": "Praktikum im Growth Management",
        "description": "Support business growth and marketing.",
        "expected": False
    },
]


for test in test_cases:
    job = {
        "title": test["title"],
        "description": test["description"],
        "tags": [],
        "location": "Germany"
    }

    result = evaluate_opportunity(job)

    actual = result["research_match"]

    status = "PASS" if actual == test["expected"] else "FAIL"

    print(f"{status}: {test['title']}")
    print(f"Expected: {test['expected']}")
    print(f"Actual:   {actual}")
    print("-" * 40)