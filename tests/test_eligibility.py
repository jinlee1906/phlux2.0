"""Tests for catalyst/eligibility.py.

The requirement sentences below are excerpts read off the live postings on
2026-12-20 (Lever hosted page / Workday CXS job-detail JSON).
"""
import pytest

from catalyst.eligibility import (
    description_from_raw,
    html_to_text,
    is_grad_only_description,
    is_grad_only_title,
)

# Toyota Research Institute — Accelerated Science Intern, Bridging Atomistic
# Modeling to Real Electrochemical Systems (Lever). PhD only.
TRI_ELECTROCHEM = (
    "Qualifications\n"
    "Are currently enrolled in a doctoral program in STEM subjects (chemistry, chemical "
    "engineering, materials science, electrical engineering, mechanical engineering, or a "
    "related discipline).\n"
    "Bonus Qualifications\n"
    "Experience coding in Python.\n"
    "Published manuscripts in the electrocatalysis field."
)

# Micron — Intern - Process Development Engineer, Dry Etch (JR107326). MS/PhD only.
MICRON_DRY_ETCH = (
    "<p><b>Minimum Qualifications:</b></p><ul>"
    "<li>Currently pursuing an M.S. or Ph.D. in Materials Science, Chemical Engineering, "
    "Electrical Engineering, Mechanical Engineering, Physics, Chemistry, or a related "
    "technical field.</li>"
    "<li>Must remain enrolled as a student throughout the internship period.</li></ul>"
)

# Micron — Intern - Advanced Process Control (R2R) (JR116861). BS or MS.
MICRON_R2R = (
    "We are looking for someone currently pursuing a BS or MS degree in Chemical "
    "Engineering, Electrical Engineering, or a related field. "
    "Graduation date should not be prior to September 2027."
)

# Micron — INTERN - ATE PROCESS ENGINEER ID1 (JR117498). No level stated.
MICRON_ATE = (
    "Currently pursuing a degree in Electrical Engineering, Electronics Engineering, "
    "Materials Science, Physics, Chemistry, Chemical Engineering, Computer Engineering, "
    "or a related technical field."
)

# Micron — Intern - HVM Area Manufacturing Engineer (AME) (JR116168).
MICRON_HVM = (
    "Currently a junior pursuing a bachelor's degree or a first-year master's student "
    "in Industrial Engineering or an equivalent semiconductor engineering field."
)


class TestDescription:
    @pytest.mark.parametrize("text", [TRI_ELECTROCHEM, html_to_text(MICRON_DRY_ETCH)])
    def test_grad_only_postings_detected(self, text):
        assert is_grad_only_description(text)

    @pytest.mark.parametrize("text", [MICRON_R2R, MICRON_ATE, MICRON_HVM])
    def test_undergrad_eligible_postings_kept(self, text):
        assert not is_grad_only_description(text)

    @pytest.mark.parametrize("text", [
        "Currently pursuing a degree in Chemical Engineering. MS or PhD preferred.",
        "Pursuing a degree in chemistry. PhD students are encouraged to apply.",
        "Enrolled in an engineering program. Graduate students are welcome to apply.",
        "Currently pursuing a degree in ChemE. Enrollment in a master's program is a plus.",
    ])
    def test_merely_preferring_grad_students_is_not_grad_only(self, text):
        assert not is_grad_only_description(text)

    @pytest.mark.parametrize("text", [
        "Currently pursuing a Bachelor's, Master's, or PhD in Chemical Engineering.",
        "Open to undergraduate and graduate students in chemical engineering.",
        "Must be enrolled in a master's or PhD program. "
        "Exceptional undergraduate students will also be considered.",
        "Pursuing a B.S./M.S. in Chemical Engineering.",
    ])
    def test_any_undergrad_route_keeps_posting(self, text):
        assert not is_grad_only_description(text)

    @pytest.mark.parametrize("text", [
        "Currently enrolled in a Master's program in Chemical Engineering.",
        "Must be a current PhD candidate in electrochemistry or materials science.",
        "Actively pursuing an MS/PhD in Chemical Engineering.",
        "Currently pursuing a graduate degree (MS or PhD) in chemistry.",
    ])
    def test_other_grad_requirement_wordings(self, text):
        assert is_grad_only_description(text)

    def test_unrelated_phd_mention_is_not_grad_only(self):
        # No enrollment requirement — just a description of the team.
        text = "You'll join a team of PhD scientists. Currently pursuing a degree in ChemE."
        assert not is_grad_only_description(text)

    @pytest.mark.parametrize("text", [None, ""])
    def test_missing_description_is_never_grad_only(self, text):
        assert not is_grad_only_description(text)


class TestTitle:
    @pytest.mark.parametrize("title", [
        "Electrical Engineering Intern (Masters)",
        "Data Science Intern, Edge AI / Model Optimization (MS/PhD)",
        "Graduate Technical Intern - Foundry Construction Engineering",
        "Module Engineer PhD Intern New 2027",
        "Agentic AI - Data Science & Analytics (Graduate Intern)",
        "Research Ph.D. Intern - AI Systems",
    ])
    def test_grad_only_titles(self, title):
        assert is_grad_only_title(title)

    @pytest.mark.parametrize("title", [
        "Accelerated Science Intern, Bridging Atomistic Modeling to Real Electrochemical Systems",
        "Intern - Process Development Engineer, Dry Etch",
        "Process Engineer Intern - VMEC",
        "Undergraduate Technical Intern - Process Engineering",
        "Master Scheduler",
        "Manufacturing Engineer Intern",
    ])
    def test_titles_that_are_not_grad_only(self, title):
        assert not is_grad_only_title(title)


class TestDescriptionFromRaw:
    def test_lever_payload(self):
        raw = {
            "descriptionPlain": "This internship explores electrocatalysis.",
            "lists": [{
                "text": "Qualifications",
                "content": "<li>Are currently enrolled in a doctoral program in STEM subjects.</li>",
            }],
            "additionalPlain": "",
        }
        text = description_from_raw(raw)
        assert "doctoral program" in text
        assert is_grad_only_description(text)

    def test_greenhouse_payload_is_entity_escaped_html(self):
        raw = {"content": "&lt;p&gt;Currently pursuing an M.S. or Ph.D. in chemistry.&lt;/p&gt;"}
        assert is_grad_only_description(description_from_raw(raw))

    def test_workday_list_payload_has_no_description(self):
        assert description_from_raw({"title": "Intern", "externalPath": "/job/x"}) is None

    def test_empty_raw(self):
        assert description_from_raw({}) is None
