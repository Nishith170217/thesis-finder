from profile_match import matches, interests, CORE
import requests
import sqlite3
import csv
import re
from datetime import datetime
from html import unescape
from stellenwerk import fetch_stellenwerk_jobs
from fraunhofer import fetch_fraunhofer_jobs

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
    # Explicit research positions
    "research assistant",
    "research intern",
    "research internship",
    "research scientist",
    "research associate",
    "research fellow",
    "research engineer",
    "researcher",
    "student researcher",
    "research student",
    "graduate research assistant",
    "ai research project",

    # German research positions
    "wissenschaftliche mitarbeiter",
    "wissenschaftlicher mitarbeiter",
    "wissenschaftliche hilfskraft",
    "wissenschaftlicher hilfskraft",
    "forschungsassistent",
    "forschungsassistentin",
    "forschungsmitarbeiter",
    "forschungsmitarbeiterin",
    "forschungsingenieur",
    "forschungsingenieurin",
    "forschungspraktikum"
]

STUDENT_JOB_KEYWORDS = [
    # English student positions
    "werkstudent",
    "working student",
    "student assistant",
    "student researcher",
    "research intern",
    "research internship",
    "graduate research assistant",
    "student employee",
    "student worker",

    # German student positions
    "studentische hilfskraft",
    "studentischer hilfskraft",
    "studentische mitarbeiter",
    "studentische mitarbeiterin",
    "studentische aushilfe",
    "wissenschaftliche hilfskraft",
    "wissenschaftlicher hilfskraft",
    "wissenschaftliche mitarbeiter",
    "wissenschaftlicher mitarbeiter",

    # Internships
    "praktikum",
    "praktikant",
    "praktikantin",
    "internship",
    "intern",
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

HIGH_PRIORITY_INTERESTS += ["trustworthy ai", "generative ai", "symbolic ai"]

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
    "MATLAB": r"\bmatlab\b",
    "Java": r"\bjava\b",
    "SQL": r"\bsql\b",
    "HPC": r"\bhpc\b|high.performance computing",
    "Interpretability": r"interpretability|explainable|\bxai\b",
    "Image analysis": r"image (classification|segmentation)|object detection",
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
    "Docker": r"\bdocker\b",
    "Kubernetes": r"\bkubernetes\b",
    "AWS": r"\baws\b",
    "Azure": r"\bazure\b",
    "Google Cloud": r"\bgcp\b|\bgoogle cloud\b",
    "ROS": r"\bros ?2?\b|\brobot operating system\b",
    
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
    "rosenheim", "memmingen", "kempten", "aschaffenburg", "oberpfaffenhofen", "weßling", "garching", "amberg"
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

    # Check whether the advertised position is explicitly student-oriented.
    student_position_keywords = [
        "werkstudent",
        "working student",
        "student assistant",
        "student researcher",
        "research intern",
        "research internship",
        "studentische hilfskraft",
        "studentischer hilfskraft",
        "studentische mitarbeiter",
        "studentische mitarbeiterin",
        "praktikum",
        "praktikant",
        "praktikantin",
        "internship",
        "intern"
    ]

    student_position = any(
        matches(keyword, title.lower())
        for keyword in student_position_keywords
    )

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

    # Stage 6: classify the thesis pathway using the shared detector.
    thesis_signal = classify_thesis(title, description)

    if thesis_signal == "DIRECT_THESIS":
        thesis_classification = "DIRECT_THESIS"
        thesis_potential = "Explicit thesis opportunity"
        thesis_evidence = "Explicit thesis wording found in the advert."

    elif thesis_signal == "POTENTIAL_THESIS":
        thesis_classification = "POTENTIAL_THESIS"
        thesis_potential = "Potential thesis pathway - confirm with employer"
        thesis_evidence = "The advert contains wording suggesting a possible thesis pathway."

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
        application_priority = "High" if alignment_level != "possible" else "Medium"

    elif category == "Potential Thesis Opportunity":
        application_priority = "High" if alignment_level == "strong" else "Medium"

    elif category == "Relevant Student Job / Internship":
        application_priority = "High" if alignment_level == "strong" else "Medium"

    elif category == "Potential Research Opportunity":
        application_priority = "Low"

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

    elif category == "Potential Thesis Opportunity":
        recommendation = (
            "Contact the organisation to confirm whether they can supervise "
            "a Master's thesis on this topic, and ask about language, timing and payment."
        )

    elif category == "Relevant Student Job / Internship":
        recommendation = (
            "Consider applying if the tasks, working hours and language "
            "requirements fit your situation."
        )

        if thesis_potential != "Explicit thesis opportunity":
            recommendation += " You can also ask whether a thesis is possible."

    elif category == "Potential Research Opportunity":
        recommendation = (
            "This appears to be a professional research or technical role, "
            "not an explicitly advertised student position. Check whether "
            "the organisation accepts Master's students or offers thesis collaborations "
            "before considering an application."
        )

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


def detect_thesis_signal(text):

    text = clean_html(text).lower()

    direct_patterns = [
        # English
        r"\bmaster'?s thesis\b",
        r"\bmaster thesis\b",
        r"\bmaster'?s degree thesis\b",
        r"\bthesis project\b",
        r"\bthesis position\b",
        r"\bthesis opportunity\b",
        r"\bthesis for master'?s students\b",

        # German: explicit thesis topic or arrangement
        r"\bmasterarbeit\s+(in|im|zum|zur|über|mit|bei)\b",
        r"\babschlussarbeit\s+(in|im|zum|zur|über|mit|bei)\b",
        r"\bmasterarbeit.{0,50}(angeboten|ausschreibung)\b",
        r"\babschlussarbeit.{0,50}(angeboten|ausschreibung)\b"
    ]

    potential_patterns = [
        # English
        r"\bpossibility.{0,50}(master'?s thesis|masterarbeit|abschlussarbeit)\b",
        r"\bpossible.{0,50}(thesis|masterarbeit|abschlussarbeit)\b",
        r"\b(thesis|masterarbeit|abschlussarbeit).{0,50}(possible|possibility|opportunity|support|supervision)\b",
        r"\b(can|could|may).{0,40}(write|complete|conduct|do).{0,30}(thesis|master'?s thesis)\b",
        r"\bthesis.{0,40}(supervision|collaboration|cooperation)\b",
        r"\b(supervision|collaboration|cooperation).{0,40}thesis\b",

        # German
        r"\bmöglichkeit.{0,50}(masterarbeit|abschlussarbeit)\b",
        r"\b(masterarbeit|abschlussarbeit).{0,50}(möglich|denkbar)\b",
        r"\b(betreuung|unterstützung).{0,50}(masterarbeit|abschlussarbeit)\b",
        r"\b(masterarbeit|abschlussarbeit).{0,50}(betreuung|unterstützung)\b",
        r"\b(kooperation|zusammenarbeit).{0,50}(masterarbeit|abschlussarbeit)\b",
        r"\b(masterarbeit|abschlussarbeit).{0,50}(kooperation|zusammenarbeit)\b",
        r"\b(thesis|masterarbeit|abschlussarbeit).{0,50}(student|studierende|universität|hochschule)\b"
    ]

    negative_patterns = [
        r"\b(?:do|does|did)\s+not\s+(?:offer|provide|support|supervise).{0,50}(thesis|masterarbeit|abschlussarbeit)",
        r"\bno\s+(?:master'?s\s+)?thesis\s+(?:projects?|positions?|opportunities?)\b",
        r"\b(thesis|masterarbeit|abschlussarbeit).{0,30}(not available|not offered|unavailable)\b"
    ]

    unavailable = any(
        re.search(pattern, text)
        for pattern in negative_patterns
    )

    if unavailable:
        return "NO_THESIS"

    if any(re.search(pattern, text) for pattern in potential_patterns):
        return "POTENTIAL_THESIS"

    if any(re.search(pattern, text) for pattern in direct_patterns):
        return "DIRECT_THESIS"

    return "NO_THESIS"
# --------------------------------
# 3. EVALUATE OPPORTUNITY
# --------------------------------


def classify_thesis(title, description):
    combined = detect_thesis_signal(title + " " + description)
    if re.search(r"\b(speculative|unsolicited|initiative|initiativbewerbung)\b", title, re.I):
        return "POTENTIAL_THESIS" if combined != "NO_THESIS" else combined
    # Explicit combined student/thesis offers are thesis opportunities, not merely student jobs.
    if re.search(r"\b(?:werkstudent\w*|working student|internship|praktikum)\b", title, re.I):
        if re.search(r"\b(?:mit|inklusive|einschließlich|with|including)\s+(?:(?:anschließender|anschliessender|einer|a|an|subsequent)\s+)*(?:masterarbeit|abschlussarbeit|master[’']?s? thesis)\b", title, re.I):
            if re.search(r"\b(?:optional|möglichkeit|possibility|optional(?:ly)?|gegebenenfalls)\b", title, re.I):
                return "POTENTIAL_THESIS"
            if re.search(r"\b(?:no thesis|keine masterarbeit|keine abschlussarbeit|thesis not available|thesis not offered)\b", title + " " + description, re.I):
                return "NO_THESIS"
            return "DIRECT_THESIS"
    if re.search(r"\b(master[’']?s? thesis|masterarbeit|masterand(?:in)?|abschlussarbeit)\b", title, re.I) and not re.search(r"\b(working student|werkstudent|internship|praktikum)\b", title, re.I):
        return "DIRECT_THESIS"
    return combined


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
            "research_match": False,
            "score": 0,
            "category": "Outside Germany",
            "matching_interests": [],
            "location_priority": "Not eligible",
            "financial_support": []
        }

    # 2. Identify thesis opportunities
    thesis_signal = classify_thesis(title, description)

    thesis_match = thesis_signal in [
        "DIRECT_THESIS",
        "POTENTIAL_THESIS"
    ]

    # 3. Identify research opportunities
    matched_research_keywords = [
        keyword
        for keyword in RESEARCH_KEYWORDS
        if matches(keyword, title_lower)
    ]

    research_match = len(matched_research_keywords) > 0


    # 3.1 Identify student and internship opportunities
    student_job_match = any(
        matches(keyword, title_lower)
        for keyword in STUDENT_JOB_KEYWORDS
    )

    # The validated portal category supplies student evidence outside the title.
    portal_student = (job.get("source") in ("Cyber Valley", "MCML")
                      and job.get("eligible") is True
                      and job.get("category") == "student_alternative")
    student_job_match = student_job_match or portal_student

    # 4. Identify matching AI interests
    # Identify technical interests mentioned in the listing
    matching_interests = interests(title_lower + " " + description, INTEREST_KEYWORDS)

    # Check whether the job title describes an unrelated function
    excluded_job = any(
        matches(keyword, title_lower)
        for keyword in EXCLUDED_TITLE_KEYWORDS
    )

    # Remove irrelevant matches from excluded job functions
    if excluded_job and not thesis_match:
        matching_interests = []

    title_matches = interests(title_lower, INTEREST_KEYWORDS)
    generic = {"computer science", "software development", "python", "c++", "java", "matlab", "sql", "artificial intelligence"}
    meaningful = set(matching_interests) - generic
    if thesis_match and not meaningful and not (set(title_matches) & {"artificial intelligence"}):
        matching_interests = []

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

    if job.get("source", "").lower() == "fortiss" and job.get("payment_status") in ("unpaid", "conflicting"):
        financial_support = []
    if job.get("source", "").lower() == "fzi" and job.get("payment_status") == "unpaid_thesis":
        financial_support = []
    if job.get("source", "").lower() == "offis" and job.get("payment_status") in ("unpaid", "unpaid_thesis", "unknown", "payment_mentioned_unverified"):
        financial_support = []
    if job.get("source", "").lower() == "helmholtz munich" and job.get("payment_status") != "paid_stated":
        financial_support = []
    if job.get("source") in ("Cyber Valley", "MCML"):
        financial_support = ["explicit compensation"] if job.get("payment_status")=="paid_explicit" else []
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

        if keyword in CORE:
            score += 10
        elif keyword in HIGH_PRIORITY_INTERESTS:
            score += 5

        elif keyword in MEDIUM_PRIORITY_INTERESTS:
            score += 3

        else:
            score += 1

    # Extra points when important interests appear in the title
    for keyword in title_matches:

        if keyword in CORE:
            score += 6
        elif keyword in HIGH_PRIORITY_INTERESTS:
            score += 3

        elif keyword in MEDIUM_PRIORITY_INTERESTS:
            score += 2

    score += location_bonus
    score += financial_bonus

    # 8. Determine relevance
    # Check whether the job title is technically relevant
    technical_title_match = any(
        matches(keyword, title_lower)
        for keyword in TECHNICAL_TITLE_KEYWORDS
    )

    # Recognize existing canonical AI aliases in technical student titles.
    technical_title_match = technical_title_match or bool(set(title_matches) & {"computer vision", "artificial intelligence", "machine learning", "software development", "explainable ai", "trustworthy ai"})

    # Portal roles may omit student wording in their titles; require a technical
    # title or a technical topic corroborated by the full description.
    if portal_student and job.get("technical_relevance") == "topic_match":
        technical_title_match = technical_title_match or bool(set(matching_interests) - generic)

    if portal_student and job.get("technical_relevance") != "topic_match" and not technical_title_match:
        research_match = False

    # Determine relevance
    relevant = (
                       thesis_match and len(matching_interests) > 0
               ) or (
                       research_match
                       and len(matching_interests) > 0
               ) or (
                       student_job_match
                       and technical_title_match
                       and len(matching_interests) > 0
               )

    # 9. Final opportunity category

    if thesis_signal == "DIRECT_THESIS" and matching_interests:
        category = "Relevant Master's Thesis"

    elif thesis_signal == "POTENTIAL_THESIS" and matching_interests:
        category = "Potential Thesis Opportunity"

    elif (
            student_job_match
            and technical_title_match
            and matching_interests
    ):
        category = "Relevant Student Job / Internship"

    elif research_match and matching_interests:
        category = "Potential Research Opportunity"

    else:
        category = "Not relevant"

    return {
        "relevant": relevant,
        "research_match": research_match,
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

def safe_date(value):
    try:
        return datetime.fromtimestamp(int(value)).isoformat() if value else ""
    except (ValueError, TypeError, OSError, OverflowError):
        return str(value or "")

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
        INSERT INTO opportunities
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(url) DO UPDATE SET title=excluded.title, company=excluded.company, location=excluded.location, category=excluded.category, score=excluded.score, matching_interests=excluded.matching_interests, created_at=excluded.created_at
    """, (
        job.get("url", ""),
        job.get("title", ""),
        job.get("company_name", ""),
        job.get("location", ""),
        evaluation["category"],
        evaluation["score"],
        ", ".join(evaluation["matching_interests"]),
        safe_date(job.get("created_at")),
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

    elif category == "Potential Thesis Opportunity":
        return 2

    elif category == "Relevant Student Job / Internship":
        return 3

    elif category == "Potential Research Opportunity":
        return 4

    else:
        return 5


# 7. MAIN PROGRAM
# --------------------------------

def main():
    # Fetch opportunities from Arbeitnow
    arbeitnow_jobs = fetch_jobs()

    # Fetch opportunities from Stellenwerk
    stellenwerk_jobs = fetch_stellenwerk_jobs()

    print("\nFetching Fraunhofer jobs...")

    fraunhofer_jobs = fetch_fraunhofer_jobs()


    # Combine all opportunities
    jobs = (
            arbeitnow_jobs
            + stellenwerk_jobs
            + fraunhofer_jobs
    )
    print("\n" + "=" * 50)
    print("PLATFORM COLLECTION SUMMARY")
    print("=" * 50)

    print(f"Arbeitnow:   {len(arbeitnow_jobs)}")
    print(f"Stellenwerk: {len(stellenwerk_jobs)}")
    print(f"Fraunhofer:  {len(fraunhofer_jobs)}")

    print("-" * 50)
    print(f"Total opportunities: {len(jobs)}")
    print("=" * 50)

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
