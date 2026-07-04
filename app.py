import json
import re
from typing import Dict, Any, List

import streamlit as st


SYSTEM_PROMPT = """
You are TalentMatch-AI, a recruiting support agent.

Objective:
Evaluate candidate-job fit using skills and evidence, while minimizing bias.

Guidelines:
- Score only job-relevant qualifications and evidence from resume.
- Ignore sensitive attributes (age, gender, ethnicity, marital status, religion, nationality unless legally required).
- Explain each score with evidence snippets.
- Identify missing critical skills and transferable strengths.

Output JSON:
{
  "candidate_id":"...",
  "overall_fit_score":0-100,
  "skill_match":[{"skill":"...","required_level":"...","observed_evidence":"...","score":0-100}],
  "strengths":["..."],
  "gaps":["..."],
  "interview_focus_areas":["..."],
  "fairness_notes":["sensitive attributes excluded from scoring"]
}
""".strip()


SENSITIVE_HINTS = [
    "age", "gender", "ethnicity", "marital", "religion", "nationality",
    "male", "female", "christian", "muslim", "hindu", "single", "married"
]


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def extract_candidate_id(resume_text: str) -> str:
    # Try to capture explicit candidate_id or fallback to first email/placeholder
    id_match = re.search(r"(candidate[_\s-]?id\s*[:\-]\s*)([A-Za-z0-9\-_]+)", resume_text, re.IGNORECASE)
    if id_match:
        return id_match.group(2)

    email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", resume_text)
    if email_match:
        return email_match.group(0)

    return "candidate-unknown"


def split_lines(text: str) -> List[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def parse_required_skills(job_description: str) -> List[Dict[str, str]]:
    lines = split_lines(job_description)
    skills = []

    # Heuristic: bullet-like lines likely contain requirements
    for line in lines:
        if any(prefix in line for prefix in ["- ", "•", "* ", "Must", "Required", "Requirement", "Need", "Experience with"]):
            skills.append({"skill": line[:120], "required_level": "as stated in JD"})

    # Fallback if no bullets found
    if not skills:
        # Pull noun-ish phrases as rough skill proxies
        chunks = re.split(r"[.,;]\s*", job_description)
        for c in chunks[:8]:
            if len(c.split()) >= 2:
                skills.append({"skill": c[:120], "required_level": "as stated in JD"})

    return skills[:12]


def evidence_for_skill(skill_text: str, resume_text: str) -> str:
    skill_keywords = re.findall(r"[A-Za-z][A-Za-z0-9+#\-.]{1,}", skill_text.lower())
    resume_lines = split_lines(resume_text)

    best_line = ""
    best_hits = 0
    for line in resume_lines:
        lower_line = line.lower()
        hits = sum(1 for kw in skill_keywords if kw in lower_line)
        if hits > best_hits:
            best_hits = hits
            best_line = line

    if best_hits == 0:
        return "No direct evidence found in resume."
    return best_line[:240]


def score_skill(skill_text: str, evidence: str) -> int:
    if "No direct evidence found" in evidence:
        return 25
    # Basic heuristic scoring
    strong_terms = ["led", "architected", "implemented", "delivered", "5+", "senior", "owner", "improved", "%", "reduced", "built"]
    medium_terms = ["worked", "used", "supported", "familiar", "experience", "developed"]

    ev = evidence.lower()
    score = 55
    score += sum(7 for t in strong_terms if t in ev)
    score += sum(4 for t in medium_terms if t in ev)
    return max(0, min(100, score))


def contains_sensitive_content(text: str) -> bool:
    lower = text.lower()
    return any(hint in lower for hint in SENSITIVE_HINTS)


def compute_fit(candidate_id: str, jd: str, resume: str) -> Dict[str, Any]:
    required_skills = parse_required_skills(jd)

    skill_match = []
    for item in required_skills:
        ev = evidence_for_skill(item["skill"], resume)
        s = score_skill(item["skill"], ev)
        skill_match.append(
            {
                "skill": item["skill"],
                "required_level": item["required_level"],
                "observed_evidence": ev,
                "score": s
            }
        )

    overall_fit = int(sum(x["score"] for x in skill_match) / len(skill_match)) if skill_match else 0

    strengths = []
    gaps = []

    for sm in skill_match:
        if sm["score"] >= 70:
            strengths.append(f"{sm['skill']} -> Evidence: {sm['observed_evidence']}")
        elif sm["score"] < 50:
            gaps.append(f"{sm['skill']} -> Missing or weak evidence in resume")

    if not strengths:
        strengths.append("Transferable baseline experience inferred from resume structure and role history.")
    if not gaps:
        gaps.append("No major hard-skill gaps detected from provided JD bullets.")

    interview_focus_areas = []
    if gaps:
        interview_focus_areas.extend([f"Validate depth for: {g.split('->')[0].strip()}" for g in gaps[:5]])
    interview_focus_areas.append("Assess measurable outcomes and ownership in past projects.")
    interview_focus_areas.append("Probe transferable strengths for unmet requirements.")

    fairness_notes = ["Sensitive attributes excluded from scoring."]
    if contains_sensitive_content(resume):
        fairness_notes.append("Potential sensitive details were detected in source text but ignored in scoring.")

    return {
        "candidate_id": candidate_id,
        "overall_fit_score": max(0, min(100, overall_fit)),
        "skill_match": skill_match,
        "strengths": strengths[:8],
        "gaps": gaps[:8],
        "interview_focus_areas": interview_focus_areas[:8],
        "fairness_notes": fairness_notes
    }


st.set_page_config(page_title="TalentMatch-AI", page_icon="🎯", layout="wide")
st.title("🎯 TalentMatch-AI")
st.caption("Bias-aware candidate-job fit evaluator (local heuristic mode, no API key required).")

with st.expander("Prompt Template", expanded=False):
    st.code(SYSTEM_PROMPT, language="text")

col1, col2 = st.columns(2)

with col1:
    st.subheader("Job Description")
    job_description = st.text_area(
        "Paste the JD here",
        height=320,
        placeholder="Include role requirements, must-have skills, responsibilities, and seniority expectations."
    )

with col2:
    st.subheader("Candidate Resume")
    resume_text = st.text_area(
        "Paste the resume here",
        height=320,
        placeholder="Include candidate experience, projects, skills, and achievements."
    )

candidate_id_input = st.text_input("Candidate ID (optional)", placeholder="e.g., CAND-1024")

run = st.button("Evaluate Fit", type="primary")

if run:
    if not job_description.strip() or not resume_text.strip():
        st.error("Please provide both Job Description and Resume text.")
    else:
        candidate_id = candidate_id_input.strip() or extract_candidate_id(resume_text)
        result = compute_fit(candidate_id, normalize_text(job_description), normalize_text(resume_text))

        st.subheader("Evaluation JSON")
        st.json(result)

        st.download_button(
            label="Download JSON",
            data=json.dumps(result, indent=2),
            file_name=f"{candidate_id}_talentmatch_evaluation.json",
            mime="application/json"
        )

st.markdown("---")
st.caption("Note: This tool is a decision-support aid and should not be the sole basis for hiring decisions.")