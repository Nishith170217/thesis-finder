import requests
import sqlite3
import csv
import re
from datetime import datetime
from html import unescape
from stellenwerk import fetch_stellenwerk_jobs

# --------------------------------
# 1. CONFIGURATION
# --------------------------------

API_URL = "https://www.arbeitnow.com/api/job-board-api"

THESIS_KEYWORDS = [
    "master thesis",
    "master's thesis",
    "masterarbeit",
    "master thesis project",
    "abschlussarbeit",
    "thesis"
]

RESEARCH_KEYWORDS = [
    "research assistant",
    "research intern",
    "research internship",
    "research scientist",
    "student researcher",
    "research student",
    "wissenschaftliche mitarbeiter",
    "wissenschaftlicher mitarbeiter"
]

STUDENT_JOB_KEYWORDS = [
    "werkstudent",
    "working student",
    "student assistant",
    "studentische hilfskraft",
    "studentische mitarbeiter",
    "studentische mitarbeiterin",
    "praktikum",
    "internship",
    "research intern",
    "student researcher"
]
EXCLUDED_TITLE_KEYWORDS = [
    "recruitment",
    "people & talent",
    "people and talent",
    "human resources",
    "hr ",
    "finance",
    "accounting",
    "sales",
    "marketing",
    "copywriting",
    "outreach",
    "public relations",
    "communications",
    "office management",
    "administration",
    "project management",
    "pmo",
    "legal",
    "lawyer",
    "buchhaltung"
]

INTEREST_KEYWORDS = [
    "computer vision",
    "deep learning",
    "machine learning",
    "natural language processing",
    "nlp",
    "large language model",
    "llm",
    "agentic ai",
    "multi-agent",
    "robotics",
    "reinforcement learning",
    "explainable ai",
    "xai",
    "quantum computing",
    "signal processing",
    "signalverarbeitung",
    "signalverarbeitung und -übertragung",
    "sensor systems",
    "embedded systems",
    "autonomous systems",
    "artificial intelligence",
    "pytorch",
    "tensorflow",
    "neural network",
    "data science",
    "data analytics",
    "ai development",
    "agentic engineering",
    "audio codec",
    "audio codecs",
    "audio coding",
    "software development",
    "robotics operator",
    "database systems",
    "query engine",
    "data engineering",
    "mlops",
    "computer science",
    "ki & softwareentwicklung"
]

HIGH_PRIORITY_INTERESTS = [
    "computer vision",
    "deep learning",
    "machine learning",
    "natural language processing",
    "nlp",
    "large language model",
    "llm",
    "agentic ai",
    "multi-agent",
    "reinforcement learning",
    "explainable ai",
    "xai",
    "artificial intelligence",
    "ai development",
    "pytorch",
    "tensorflow",
    "neural network"
]

MEDIUM_PRIORITY_INTERESTS = [
    "robotics",
    "autonomous systems",
    "data science",
    "data engineering",
    "mlops",
    "signal processing",
    "signalverarbeitung",
    "quantum computing"
]

MY_SKILLS = {
    "Python": r"\bpython\b",
    "PyTorch": r"\bpytorch\b",
    "TensorFlow": r"\btensorflow\b",
    "C++": r"(?<!\w)c\+\+",
    "Machine learning": r"\bmachine learning\b",
    "Deep learning": r"\bdeep learning\b",
    "Computer vision": r"\bcomputer vision\b",
    "NLP": r"\bnatural language processing\b|\bnlp\b",
    "LLMs": r"\blarge language models?\b|\bllms?\b",
    "Neural networks": r"\bneural networks?\b",
    "Experiments and evaluation": (
        r"\bexperiments?\b|\bevaluation\b|\bevaluate\b"
        r"|\bevaluating\b|\bbenchmarking\b"
    ),
    "Debugging": r"\bdebugging\b|\bdebug\b",
    "Documentation": r"\bdocumentation\b|\bdokumentation\b",
    "Robotics": r"\brobotics\b",
    "Reinforcement learning": r"\breinforcement learning\b",
    "Signal processing": r"\bsignal processing\b"
}

TECHNOLOGIES_TO_CHECK = {
    "Rust": r"\brust\b",
    "Java": r"\bjava\b",
    "SQL": r"\bsql\b",
    "Docker": r"\bdocker\b",
    "Kubernetes": r"\bkubernetes\b",
    "AWS": r"\baws\b",
    "Azure": r"\bazure\b",
    "Google Cloud": r"\bgcp\b|\bgoogle cloud\b",
    "ROS": r"\bros ?2?\b|\brobot operating system\b",
    "MATLAB": r"\bmatlab\b",
    "Audio coding": r"\baudio[ -]?cod"
}

TECHNICAL_TITLE_KEYWORDS = [
    "computer vision",
    "deep learning",
    "machine learning",
    "data science",
    "data engineering",
    "mlops",
    "artificial intelligence",
    "ai development",
    "software & ki",
    "software development",
    "robotics",
    "robot operator",
    "robot remote operator",
    "query engine",
    "database systems",
    "audio codec",
    "audio codecs",
    "signal processing",
    "signalverarbeitung",
    "embedded systems",
    "nlp",
    "natural language processing",
    "large language model",
    "llm",
    "multi-agent",
    "agentic ai",
    "agentic engineering",
    "quantum computing"
]

GERMANY_KEYWORDS = [
    "germany",
    "deutschland",
    "bavaria",
    "bayern",
    "baden-württemberg",
    "baden-wurttemberg",
    "north rhine-westphalia",
    "nordrhein-westfalen",
    "hesse",
    "hessen",
    "berlin",
    "hamburg",
    "saxony",
    "sachsen",
    "lower saxony",
    "niedersachsen",
    "brandenburg",
    "thuringia",
    "thüringen",
    "schleswig-holstein",
    "saarland",
    "mecklenburg-vorpommern",
    "rhineland-palatinate",
    "rheinland-pfalz",
    "saxony-anhalt",
    "sachsen-anhalt",
    "bremen"
]

GERMAN_CITIES = [
    "munich", "münchen",
    "nuremberg", "nürnberg",
    "erlangen",
    "berlin",
    "hamburg",
    "aachen",
    "heidelberg",
    "stuttgart",
    "frankfurt",
    "cologne", "köln",
    "düsseldorf", "dusseldorf",
    "darmstadt",
    "karlsruhe",
    "mannheim",
    "freiburg",
    "augsburg",
    "regensburg",
    "würzburg", "wurzburg",
    "ingolstadt",
    "ulm",
    "bonn",
    "leipzig",
    "dresden",
    "hannover",
    "bremen",
    "essen",
    "bochum",
    "bielefeld",
    "mainz",
    "jena",
    "potsdam",
    "göttingen", "gottingen",
    "bayreuth",
    "passau",
    "rostock",
    "lübeck", "lubeck",
    "wolfsburg",
    "tübingen", "tubingen",
    "gilching"
]

BAVARIA_CITIES = [
    "munich", "münchen", "nuremberg", "nürnberg",
    "erlangen", "ingolstadt", "augsburg", "regensburg",
    "würzburg", "wurzburg", "bamberg", "bayreuth",
    "passau", "landshut", "freising", "gilching",
    "rosenheim", "memmingen", "kempten", "aschaffenburg"
]

KOBLENZ_REGION_CITIES = [
    "koblenz", "bonn", "essen", "cologne", "köln",
    "düsseldorf", "dusseldorf", "aachen", "bochum",
    "dortmund", "duisburg", "wuppertal", "leverkusen",
    "mainz", "wiesbaden", "trier", "neuwied",
    "andernach", "limburg", "siegen", "bielefeld"
]

FRANKFURT_REGION_CITIES = [
    "frankfurt", "darmstadt", "offenbach", "hanau",
    "wiesbaden", "mainz", "aschaffenburg",
    "bad homburg", "fulda", "gießen", "giessen",
    "marburg", "limburg"
]

FINANCIAL_KEYWORDS = [
    "stipend",
    "scholarship",
    "paid thesis",
    "paid master thesis",
    "remuneration",
    "salary",
    "compensation",
    "monthly allowance",
    "financial support",
    "relocation assistance",
    "relocation support",
    "moving allowance",
    "vergütung",
    "verguetung",
    "bezahlt",
    "aufwandsentschädigung",
    "aufwandsentschaedigung"
]


def analyse_german_requirement(text):
    text = text.lower()

    # Strong indications that German is expected.
    mandatory_patterns = [
        r"\bfluent in german\b",
        r"\bfluent german\b",
        r"\bgerman fluency\b",
        r"\bexcellent german\b",
        r"\bvery good german\b",
        r"\bgood command of german\b",
        r"\bgerman.{0,25}\bc1\b",
        r"\bgerman.{0,25}\bc2\b",
        r"\bdeutsch.{0,25}\bc1\b",
        r"\bdeutsch.{0,25}\bc2\b",
        r"\bverhandlungssicher(?:es)? deutsch\b",
        r"\bfließend deutsch\b",
        r"\bfliessend deutsch\b",
        r"\bsehr gute deutschkenntnisse\b",
        r"\bgute deutschkenntnisse\b",
        r"\bdeutschkenntnisse.{0,30}\b(c1|c2|fließend|fliessend)\b"
    ]

    preferred_patterns = [
        r"\bgerman is an advantage\b",
        r"\bgerman language skills are an advantage\b",
        r"\bgerman is a plus\b",
        r"\bgerman would be an advantage\b",
        r"\bgerman desirable\b",
        r"\bknowledge of german is preferred\b",
        r"\bdeutsch ist von vorteil\b",
        r"\bdeutschkenntnisse von vorteil\b",
        r"\bdeutschkenntnisse.{0,30}\bwünschenswert\b",
        r"\bdeutschkenntnisse.{0,30}\bwuenschenswert\b"
    ]

    english_sufficient_patterns = [
        r"\bno german required\b",
        r"\bgerman is not required\b",
        r"\benglish only\b",
        r"\benglish is sufficient\b",
        r"\benglish is the working language\b",
        r"\benglish is our working language\b",
        r"\bworking language is english\b"
    ]

    # Check explicit German expectations first. "Fluent English" alone
    # does not prove that German is unnecessary.
    if any(re.search(pattern, text) for pattern in mandatory_patterns):
        return "German requirement mentioned"

    if any(re.search(pattern, text) for pattern in preferred_patterns):
        return "German preferred"

    if any(re.search(pattern, text) for pattern in english_sufficient_patterns):
        return "English sufficient / German not required"

    return "Not clearly specified"


def analyse_relevance(job, evaluation):
    title = str(job.get("title") or "")
    description = clean_html(job.get("description") or "")
    text = (title + " " + description).lower()

    # Use the same matched interests as the main evaluation function.
    # This avoids reporting interests that did not contribute to selection.
    matched_interests = evaluation.get("matching_interests", [])

    high_priority_matches = [
        keyword for keyword in HIGH_PRIORITY_INTERESTS
        if keyword in matched_interests
    ]

    medium_priority_matches = [
        keyword for keyword in MEDIUM_PRIORITY_INTERESTS
        if keyword in matched_interests
    ]

    matching_profile_skills = [
        skill
        for skill, pattern in MY_SKILLS.items()
        if re.search(pattern, text)
    ]

    # These are technologies mentioned in the advert, not confirmed skill gaps.
    technologies_to_check = [
        technology
        for technology, pattern in TECHNOLOGIES_TO_CHECK.items()
        if re.search(pattern, text)
    ]

    german_requirement = analyse_german_requirement(text)

    category = evaluation.get("category", "Not relevant")

    # Assess alignment using multiple signals rather than one keyword.
    high_count = len(high_priority_matches)
    medium_count = len(medium_priority_matches)
    skill_count = len(matching_profile_skills)

    if high_count >= 2 or (high_count >= 1 and skill_count >= 2):
        strength = "Strong match"
        alignment_level = "strong"

    elif high_count >= 1 or medium_count >= 2 or skill_count >= 3:
        strength = "Good potential match"
        alignment_level = "good"

    else:
        strength = "Possible match - review manually"
        alignment_level = "possible"

    # Stage 6: classify the actual thesis pathway.
    # Direct thesis signals must be explicit; ordinary student jobs are not
    # automatically promoted to thesis opportunities.
    direct_thesis_patterns = [
        # English
        r"\bmaster'?s thesis\b",
        r"\bmaster thesis\b",
        r"\bthesis project\b",
        r"\bthesis position\b",
        r"\bthesis opportunity\b",
        r"\bwrite.{0,35}(your|a|the)?\s*thesis\b",

        # German: specific thesis titles or projects
        r"\bmasterarbeit\s+in\b",
        r"\bmasterarbeit\s+(zum|zur|über|mit)\b",
        r"\babschlussarbeit\s+in\b",
        r"\babschlussarbeit\s+(zum|zur|über|mit)\b"
    ]

    potential_thesis_patterns = [
        # English expressions
        r"\b(thesis|masterarbeit|abschlussarbeit).{0,45}(possible|possibility|opportunity|support|supervision|collaboration)\b",
        r"\b(possible|possibility|opportunity|support|supervision|collaboration).{0,45}(thesis|masterarbeit|abschlussarbeit)\b",
        r"\b(can|could|may)\s+(write|complete|conduct|do).{0,35}(thesis|masterarbeit)\b",
        r"\b(thesis|masterarbeit).{0,35}(in cooperation|in collaboration|with us)\b",

        # German expressions
        r"\bmöglichkeit.{0,50}(masterarbeit|abschlussarbeit)\b",
        r"\b(masterarbeit|abschlussarbeit).{0,50}möglich\b",
        r"\bbetreuung.{0,50}(masterarbeit|abschlussarbeit)\b",
        r"\b(masterarbeit|abschlussarbeit).{0,50}(betreuung|unternehmen|zusammenarbeit)\b",
        r"\babschlussarbeit.{0,50}(angeboten|schreiben|durchführen)\b",
        r"\b(kooperation|zusammenarbeit).{0,50}(masterarbeit|abschlussarbeit)\b"
    ]

    negative_thesis_patterns = [
        r"\b(?:do|does|did)\s+not\s+(?:offer|provide|support|supervise).{0,50}\b(thesis|masterarbeit|abschlussarbeit)",
        r"\bno\s+(?:master'?s\s+)?thesis\s+(?:projects?|positions?|opportunities?)\b",
        r"\b(?:thesis|masterarbeit|abschlussarbeit).{0,30}\b(?:not available|not offered|unavailable)\b"
    ]

    thesis_explicitly_unavailable = any(
        re.search(pattern, text)
        for pattern in negative_thesis_patterns
    )

    if not thesis_explicitly_unavailable and (
            category == "Relevant Master's Thesis" or any(
        re.search(pattern, text) for pattern in direct_thesis_patterns
        )
    ):
        thesis_classification = "DIRECT_THESIS"
        thesis_potential = "Explicit thesis opportunity"
        thesis_evidence = "Explicit thesis wording found in the advert or thesis category."

    elif any(
            re.search(pattern, text) for pattern in potential_thesis_patterns
    ) or category == "Potential Research Opportunity":
        thesis_classification = "POTENTIAL_THESIS"
        thesis_potential = "Potential thesis pathway - confirm with employer"
        thesis_evidence = "The advert suggests thesis cooperation, or it is a relevant research opportunity."

    elif category == "Relevant Student Job / Internship":
        thesis_classification = "RELEVANT_STUDENT_JOB"
        thesis_potential = "No thesis pathway confirmed"
        thesis_evidence = "Relevant student position, but no explicit thesis signal was detected."

    else:
        thesis_classification = "NOT_CLASSIFIED"
        thesis_potential = "No thesis indication found"
        thesis_evidence = "No thesis or relevant student/research pathway detected."

    # Set application priority separately from the original numerical score.
    if category == "Relevant Master's Thesis":
        application_priority = "High"

    elif category == "Potential Research Opportunity":
        application_priority = (
            "High" if alignment_level == "strong" else "Medium"
        )

    elif category == "Relevant Student Job / Internship":
        application_priority = (
            "High" if alignment_level == "strong" else "Medium"
        )

    else:
        application_priority = "Low"

    # Language uncertainty should trigger a check, not an automatic rejection.
    if german_requirement == "German requirement mentioned":
        language_note = "Check the required German level before applying."
    elif german_requirement == "German preferred":
        language_note = "German is preferred; check whether B1 is sufficient."
    elif german_requirement == "English sufficient / German not required":
        language_note = "Good language fit for an English-speaking application."
    else:
        language_note = "Check the advert or ask the employer about language expectations."

    if category == "Relevant Master's Thesis":
        recommendation = (
            "Prioritise this thesis opportunity. Check the research topic, "
            "supervision, language requirements and whether it is paid."
        )
    elif category == "Potential Research Opportunity":
        recommendation = (
            "Consider contacting the organisation and asking whether a "
            "Master's thesis can be arranged."
        )
    elif category == "Relevant Student Job / Internship":
        recommendation = (
            "Consider applying if the tasks, working hours and language "
            "requirements fit your situation."
        )
        if thesis_potential != "Explicit thesis opportunity":
            recommendation += " You can also ask whether a thesis is possible."
    else:
        recommendation = "Low priority based on the current matching rules."

    return {
        "strength": strength,
        "application_priority": application_priority,
        "high_priority_matches": high_priority_matches,
        "medium_priority_matches": medium_priority_matches,
        "matching_profile_skills": matching_profile_skills,
        "technologies_to_check": technologies_to_check,
        "german_requirement": german_requirement,
        "language_note": language_note,
        "thesis_classification": thesis_classification,
        "thesis_potential": thesis_potential,
        "thesis_evidence": thesis_evidence,
        "recommendation": recommendation
    }


def is_germany_location(location):
    location = (location or "").lower()

    if any(keyword in location for keyword in GERMANY_KEYWORDS):
        return True

    if any(city in location for city in GERMAN_CITIES):
        return True

    return False


# --------------------------------
# 2. CLEAN JOB DESCRIPTION
# --------------------------------

def clean_html(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = unescape(text)

    return " ".join(text.split()).lower()


# --------------------------------
# 3. EVALUATE OPPORTUNITY
# --------------------------------


def evaluate_opportunity(job):
    title = str(job.get("title") or "")
    description = clean_html(job.get("description") or "")
    tags = " ".join(job.get("tags") or [])
    location = str(job.get("location") or "")

    title_lower = title.lower()
    location_lower = location.lower()

    full_text = (
            title_lower + " " +
            description + " " +
            tags.lower()
    )

    # 1. Check Germany eligibility
    germany_match = is_germany_location(location)

    # Check whether remote work is actually offered
    remote_flag = job.get("remote") in [
        True, 1, "true", "True", "yes"
    ]

    # "Remote Operator" describes the job function,
    # not necessarily the employee's work location.
    if "remote operator" in title_lower:
        remote_flag = False

    remote_match = (
            remote_flag
            and germany_match
    )

    if not germany_match:
        return {
            "relevant": False,
            "score": 0,
            "category": "Outside Germany",
            "matching_interests": [],
            "location_priority": "Not eligible",
            "financial_support": []
        }

    # 2. Identify thesis opportunities
    thesis_match = any(
        keyword in title_lower
        for keyword in THESIS_KEYWORDS
    )

    # 3. Identify research opportunities
    research_match = any(
        keyword in title_lower
        for keyword in RESEARCH_KEYWORDS
    )
    # 3.1 Identify student and internship opportunities
    student_job_match = any(
        keyword in title_lower
        for keyword in STUDENT_JOB_KEYWORDS
    )

    # 4. Identify matching AI interests
    # Identify technical interests mentioned in the listing
    matching_interests = [
        keyword
        for keyword in INTEREST_KEYWORDS
        if keyword in full_text
    ]

    # Check whether the job title describes an unrelated function
    excluded_job = any(
        keyword in title_lower
        for keyword in EXCLUDED_TITLE_KEYWORDS
    )

    # Remove irrelevant matches from excluded job functions
    if excluded_job:
        matching_interests = []

    title_matches = [
        keyword
        for keyword in INTEREST_KEYWORDS
        if keyword in title_lower
    ]

    # 5. Determine regional priority
    location_priority = "Other Germany"

    if any(city in location_lower for city in BAVARIA_CITIES):
        location_priority = "Bavaria"

    elif any(city in location_lower for city in KOBLENZ_REGION_CITIES):
        location_priority = "Koblenz region"

    elif any(city in location_lower for city in FRANKFURT_REGION_CITIES):
        location_priority = "Frankfurt region"

    elif remote_match:
        location_priority = "Remote Germany"

    # Equal location bonus for all preferred regions
    location_bonus = 0

    if location_priority in [
        "Bavaria",
        "Koblenz region",
        "Frankfurt region",
        "Remote Germany"
    ]:
        location_bonus = 5

    # 6. Detect financial support
    financial_support = [
        keyword
        for keyword in FINANCIAL_KEYWORDS
        if keyword in full_text
    ]

    financial_bonus = 3 if financial_support else 0

    # 7. Calculate score
    score = 0

    if thesis_match:
        score += 10

    if research_match:
        score += 2

    if student_job_match:
        score += 5

    # Give higher weight to directly relevant AI topics
    for keyword in matching_interests:

        if keyword in HIGH_PRIORITY_INTERESTS:
            score += 5

        elif keyword in MEDIUM_PRIORITY_INTERESTS:
            score += 3

        else:
            score += 1

    # Extra points when important interests appear in the title
    for keyword in title_matches:

        if keyword in HIGH_PRIORITY_INTERESTS:
            score += 3

        elif keyword in MEDIUM_PRIORITY_INTERESTS:
            score += 2

    score += location_bonus
    score += financial_bonus

    # 8. Determine relevance
    # Require stronger technical evidence
    technical_matches = [
        keyword
        for keyword in matching_interests
        if keyword not in [
            "nlp",
            "llm",
            "large language model"
        ]
    ]

    # A title match is strong evidence.
    # Otherwise, require at least two technical matches.
    strong_technical_match = (
            len(title_matches) > 0
            or len(technical_matches) >= 2
    )

    # Determine relevance
    # Check whether the job title is technically relevant
    technical_title_match = any(
        keyword in title_lower
        for keyword in TECHNICAL_TITLE_KEYWORDS
    )

    # Determine relevance
    relevant = (
                       thesis_match and len(matching_interests) > 0
               ) or (
                       (research_match or student_job_match)
                       and technical_title_match
                       and len(matching_interests) > 0
               )

    # 9. Categorise opportunities
    if thesis_match and matching_interests:
        category = "Relevant Master's Thesis"

    elif research_match and matching_interests:
        category = "Potential Research Opportunity"

    elif student_job_match and matching_interests:
        category = "Relevant Student Job / Internship"

    else:
        category = "Not relevant"

    return {
        "relevant": relevant,
        "score": score,
        "category": category,
        "matching_interests": matching_interests,
        "location_priority": location_priority,
        "location_bonus": location_bonus,
        "financial_support": financial_support,
        "financial_bonus": financial_bonus,
        "remote": remote_match
    }


# --------------------------------
# 4. FETCH JOBS
# --------------------------------


import time


def fetch_jobs():
    print("Connecting to Arbeitnow...")

    jobs = []
    next_url = API_URL
    page = 1

    while next_url:

        print(f"\nRetrieving page {page}...")

        success = False

        for attempt in range(3):

            try:
                response = requests.get(next_url, timeout=30)

                if response.status_code == 429:
                    wait_time = 10 * (attempt + 1)

                    print(
                        f"Rate limit reached. "
                        f"Waiting {wait_time} seconds..."
                    )

                    time.sleep(wait_time)
                    continue

                response.raise_for_status()

                data = response.json()
                success = True
                break

            except requests.RequestException as error:
                print("Request failed:", error)

                time.sleep(5)

        if not success:
            print("Could not retrieve this page.")
            print("Stopping pagination and keeping collected jobs.")
            break

        page_jobs = data.get("data", [])
        jobs.extend(page_jobs)

        print("Jobs retrieved:", len(page_jobs))

        next_url = data.get("links", {}).get("next")

        page += 1

        if next_url:
            time.sleep(2)

    # Remove duplicates
    unique_jobs = {}

    for job in jobs:
        job_url = job.get("url")

        if job_url:
            unique_jobs[job_url] = job

    jobs = list(unique_jobs.values())

    print("\nTotal unique jobs retrieved:", len(jobs))

    return jobs


# --------------------------------
# 5. SAVE RESULTS TO DATABASE
# --------------------------------

def save_to_database(job, evaluation):
    connection = sqlite3.connect("thesis_finder.db")

    connection.execute("""
        CREATE TABLE IF NOT EXISTS opportunities (
            url TEXT PRIMARY KEY,
            title TEXT,
            company TEXT,
            location TEXT,
            category TEXT,
            score INTEGER,
            matching_interests TEXT,
            created_at TEXT,
            found_at TEXT
        )
    """)

    connection.execute("""
        INSERT OR IGNORE INTO opportunities
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        job.get("url", ""),
        job.get("title", ""),
        job.get("company_name", ""),
        job.get("location", ""),
        evaluation["category"],
        evaluation["score"],
        ", ".join(evaluation["matching_interests"]),
        datetime.fromtimestamp(
            job.get("created_at", 0)
        ).isoformat() if job.get("created_at") else "",
        datetime.now().isoformat()
    ))

    connection.commit()
    connection.close()


# --------------------------------
# 6. EXPORT RESULTS
# --------------------------------


def export_results(current_results):
    columns = [
        "title",
        "company",
        "location",
        "category",
        "score",
        "matching_interests",
        "location_priority",
        "location_bonus",
        "financial_support",
        "financial_bonus",
        "remote",
        "application_priority",
        "opportunity_strength",
        "high_priority_interests",
        "medium_priority_interests",
        "profile_skill_overlap",
        "technologies_to_check",
        "german_requirement",
        "language_note",
        "thesis_classification",
        "thesis_potential",
        "thesis_evidence",
        "recommendation",
        "url",
        "created_at"
    ]

    rows = []

    for job, evaluation in current_results:

        analysis = analyse_relevance(job, evaluation)

        created_at = ""
        if job.get("created_at"):
            try:
                created_at = datetime.fromtimestamp(
                    int(job["created_at"])
                ).isoformat()
            except (TypeError, ValueError, OSError, OverflowError):
                created_at = str(job.get("created_at", ""))

        rows.append([
            job.get("title", ""),
            job.get("company_name", ""),
            job.get("location", ""),
            evaluation.get("category", ""),
            evaluation.get("score", 0),
            ", ".join(evaluation.get("matching_interests", [])),
            evaluation.get("location_priority", ""),
            evaluation.get("location_bonus", 0),
            ", ".join(evaluation.get("financial_support", [])),
            evaluation.get("financial_bonus", 0),
            evaluation.get("remote", False),
            analysis["application_priority"],
            analysis["strength"],
            ", ".join(analysis["high_priority_matches"]),
            ", ".join(analysis["medium_priority_matches"]),
            ", ".join(analysis["matching_profile_skills"]),
            ", ".join(analysis["technologies_to_check"]),
            analysis["german_requirement"],
            analysis["language_note"],
            analysis["thesis_classification"],
            analysis["thesis_potential"],
            analysis["thesis_evidence"],
            analysis["recommendation"],
            job.get("url", ""),
            created_at
        ])

    # Keep the same category-first ordering used in the terminal output.
    rows.sort(
        key=lambda row: (
            get_opportunity_rank(row[3]),
            -row[4]
        )
    )

    with open(
            "thesis_opportunities.csv",
            "w",
            newline="",
            encoding="utf-8-sig"
    ) as file:

        writer = csv.writer(file)
        writer.writerow(columns)
        writer.writerows(rows)

    print("\nCSV report created: thesis_opportunities.csv")
    print("Opportunities found in this run:", len(rows))


# --------------------------------
def get_opportunity_rank(category):
    if category == "Relevant Master's Thesis":
        return 1

    elif category == "Potential Research Opportunity":
        return 2

    elif category == "Relevant Student Job / Internship":
        return 3

    else:
        return 4


# 7. MAIN PROGRAM
# --------------------------------

def main():
    # Fetch opportunities from Arbeitnow
    arbeitnow_jobs = fetch_jobs()

    # Fetch opportunities from Stellenwerk
    stellenwerk_jobs = fetch_stellenwerk_jobs()

    # Combine all opportunities
    jobs = arbeitnow_jobs + stellenwerk_jobs

    print("\n========== SOURCE SUMMARY ==========")
    print("Arbeitnow listings:", len(arbeitnow_jobs))
    print("Stellenwerk listings:", len(stellenwerk_jobs))
    print("Total listings:", len(jobs))
    print("====================================")

    print("\n========== SAMPLE JOB LISTINGS ==========")

    for job in jobs[:30]:
        print("\nTitle:", job.get("title"))
        print("Company:", job.get("company_name"))
        print("Location:", job.get("location"))
        print("Tags:", job.get("tags"))
        print("Description:", (job.get("description") or "")[:250])

    print("\n==========================================\n")

    relevant_count = 0
    current_results = []

    print("\nSearching for relevant opportunities...\n")

    for job in jobs:

        evaluation = evaluate_opportunity(job)

        if evaluation["relevant"]:
            relevant_count += 1
            current_results.append((job, evaluation))

            save_to_database(job, evaluation)
    # Sort opportunities by category and score
    # Sort opportunities by category and score
    current_results.sort(
        key=lambda item: (
            get_opportunity_rank(item[1]["category"]),
            -item[1]["score"]
        )
    )

    print("\n========== RANKED OPPORTUNITIES ==========")

    for job, evaluation in current_results:
        print("\n--------------------------------")
        print("Title:", job.get("title"))
        print("Company:", job.get("company_name"))
        print("Location:", job.get("location"))
        print("Category:", evaluation["category"])
        print("Score:", evaluation["score"])
        print("Interests:", evaluation["matching_interests"])
        print("Location Priority:", evaluation["location_priority"])
        print("Financial Support:", evaluation["financial_support"])
        print("Remote:", evaluation["remote"])
        print("URL:", job.get("url"))
        # Stage 5: Detailed relevance analysis
        analysis = analyse_relevance(job, evaluation)

        print("\n--- RELEVANCE ANALYSIS ---")
        print("Opportunity Strength:", analysis["strength"])
        print("Application Priority:", analysis["application_priority"])
        print("High-Priority Interests:", analysis["high_priority_matches"])
        print("Medium-Priority Interests:", analysis["medium_priority_matches"])
        print("Profile Skill Overlap:", analysis["matching_profile_skills"])
        print("Technologies to Check:", analysis["technologies_to_check"])
        print("German Requirement:", analysis["german_requirement"])
        print("Language Note:", analysis["language_note"])
        print("Thesis Classification:", analysis["thesis_classification"])
        print("Thesis Potential:", analysis["thesis_potential"])
        print("Thesis Evidence:", analysis["thesis_evidence"])
        print("Recommendation:", analysis["recommendation"])

    export_results(current_results)

    print("\n================================")
    print("SEARCH COMPLETED")
    print("Relevant listings found:", relevant_count)
    print("================================")


if __name__ == "__main__":
    main()
