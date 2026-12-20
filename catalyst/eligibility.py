"""Grad-only posting detection.

Some internships are open only to master's or PhD students (e.g. Toyota
Research Institute's "Accelerated Science Intern ... Electrochemical
Systems", which requires enrollment in a doctoral program, or Micron's
"Intern - Process Development Engineer, Dry Etch", which requires pursuing
an M.S. or Ph.D.). Their titles look like any other internship, so the
title-only scoring in classify.py can't tell them apart — the requirement
only shows up in the posting body.

Two checks, both deliberately conservative (a false "grad-only" silently
hides a real lead, which is worse than one extra digest line):

- :func:`is_grad_only_title` — the title itself says so ("PhD Intern",
  "Electrical Engineering Intern (Masters)", Intel's "Graduate Technical
  Intern").
- :func:`is_grad_only_description` — a sentence REQUIRES current graduate
  enrollment ("currently pursuing an M.S. or Ph.D.", "enrolled in a doctoral
  program"), and NO sentence anywhere lets in undergraduates ("BS or MS",
  "junior pursuing a bachelor's", "undergraduate or graduate students").
  Sentences that only prefer or welcome grad students ("PhD preferred",
  "MS students are encouraged to apply") never count as a requirement.
"""
from __future__ import annotations

import html
import re
from typing import Iterable, List, Optional

# ── Text normalization ───────────────────────────────────────────────────────

_TAG_BREAK_RE = re.compile(r"<\s*(br|/?p|/?li|/?ul|/?ol|/?div|/?h\d)[^>]*>", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")

# Collapse dotted degree abbreviations before sentence splitting, so "M.S."
# and "Ph.D." neither split a sentence nor escape the word matching below.
_DEGREE_ABBREVIATIONS = [
    (re.compile(r"\bph\.?\s?d\b\.?", re.IGNORECASE), "phd"),
    (re.compile(r"\bm\.\s?s\b\.?", re.IGNORECASE), "ms"),
    (re.compile(r"\bm\.\s?sc\b\.?", re.IGNORECASE), "msc"),
    (re.compile(r"\bm\.\s?eng\b\.?", re.IGNORECASE), "meng"),
    (re.compile(r"\bm\.\s?b\.\s?a\b\.?", re.IGNORECASE), "mba"),
    (re.compile(r"\bb\.\s?s\b\.?", re.IGNORECASE), "bs"),
    (re.compile(r"\bb\.\s?sc\b\.?", re.IGNORECASE), "bsc"),
    (re.compile(r"\bb\.\s?a\b\.?", re.IGNORECASE), "ba"),
    (re.compile(r"\bb\.\s?eng\b\.?", re.IGNORECASE), "beng"),
]

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?;])\s+|\n+")


def html_to_text(value: Optional[str]) -> str:
    """Strip HTML (Greenhouse returns entity-escaped HTML) down to plain text,
    keeping list items and paragraphs on their own lines."""
    if not value:
        return ""
    text = html.unescape(value)
    text = _TAG_BREAK_RE.sub("\n", text)
    text = _TAG_RE.sub(" ", text)
    return html.unescape(text)


def _sentences(text: str) -> List[str]:
    for pattern, replacement in _DEGREE_ABBREVIATIONS:
        text = pattern.sub(replacement, text)
    text = text.replace("\u2019", "'")
    parts = _SENTENCE_SPLIT_RE.split(text.lower())
    # Hyphens/slashes to spaces, same convention as classify.py ("MS/PhD" -> "ms phd").
    return [" ".join(re.sub(r"[-/]", " ", p).split()) for p in parts if p.strip()]


def _has_any(text: str, patterns: Iterable[str]) -> bool:
    return any(re.search(p, text) for p in patterns)


# ── Vocabulary ───────────────────────────────────────────────────────────────

# Graduate degree / student terms. Bare "ms" is too ambiguous ("MS Office"),
# so it only counts in a degree-shaped phrase.
_GRAD_TERMS = [
    r"\bphd\b", r"\bdoctoral\b", r"\bdoctorate\b",
    r"\bmaster'?s?\b", r"\bmasters\b", r"\bmsc\b", r"\bmeng\b", r"\bmba\b",
    r"\b(an|a) ms\b", r"\bms (or|and) phd\b", r"\bms phd\b", r"\bms (degree|program|student)",
    r"\bms in\b",
    r"\bgraduate (degree|student|students|program|programs|school|level|studies|research)\b",
]

# Undergraduate terms. If any sentence pairs one of these with enrollment,
# the posting is open to undergrads and is never grad-only.
_UNDERGRAD_TERMS = [
    r"\bbachelor'?s?\b", r"\bbachelors\b", r"\bundergrad", r"\bbs\b", r"\bbsc\b", r"\bba\b",
    r"\bbeng\b", r"\bjunior\b", r"\bjuniors\b", r"\bsenior\b", r"\bseniors\b",
    r"\bsophomore", r"\bfreshman\b", r"\bassociate'?s degree\b",
]

# Wording that marks a sentence as being about the candidate's current studies.
_ENROLLMENT_TERMS = [
    r"\bpursuing\b", r"\benrolled\b", r"\benrollment\b", r"\benrolment\b",
    r"\bworking towards?\b", r"\bstudents?\b", r"\bcandidates? for\b",
    r"\bphd candidate\b", r"\bdoctoral candidate\b", r"\bcurrently in\b",
]

# A sentence that only prefers, welcomes or encourages grad students is not
# a requirement.
_SOFT_TERMS = [
    r"\bprefer", r"\bpreference\b", r"\bplus\b", r"\bbonus\b", r"\bnice to have\b",
    r"\bideally\b", r"\bdesired\b", r"\bdesirable\b", r"\bwelcome", r"\bencourag",
    r"\badvantage", r"\bhighly regarded\b", r"\bconsidered\b",
]


def _is_grad_requirement(sentence: str) -> bool:
    return (
        _has_any(sentence, _GRAD_TERMS)
        and _has_any(sentence, _ENROLLMENT_TERMS)
        and not _has_any(sentence, _UNDERGRAD_TERMS)
        and not _has_any(sentence, _SOFT_TERMS)
    )


def _admits_undergrads(sentence: str) -> bool:
    return _has_any(sentence, _UNDERGRAD_TERMS) and (
        _has_any(sentence, _ENROLLMENT_TERMS) or "degree" in sentence
    )


def is_grad_only_description(text: Optional[str]) -> bool:
    """True if *text* requires current master's/PhD enrollment and nowhere
    admits undergraduates. Empty/missing text is never grad-only."""
    if not text:
        return False
    sentences = _sentences(text)
    if any(_admits_undergrads(s) for s in sentences):
        return False
    return any(_is_grad_requirement(s) for s in sentences)


# ── Title check ──────────────────────────────────────────────────────────────

# Only applied to titles. "Master" alone is left out on purpose ("Master
# Scheduler", "Master Data"); only the plural/possessive degree forms count.
_GRAD_TITLE_TERMS = [
    r"\bphd\b", r"\bdoctoral\b", r"\bmasters\b", r"\bmaster's\b", r"\bmaster s\b",
    r"\bms phd\b", r"\bmba\b",
    # Intel-style "Graduate Technical Intern" / "Graduate Intern". \b keeps
    # "Undergraduate Intern" out.
    r"\bgraduate (technical |research )?intern",
    r"\bgrad intern", r"\(graduate intern\)",
]


def is_grad_only_title(title: Optional[str]) -> bool:
    """True if *title* itself marks the role as master's/PhD-only."""
    if not title:
        return False
    for pattern, replacement in _DEGREE_ABBREVIATIONS:
        title = pattern.sub(replacement, title)
    normalized = " ".join(re.sub(r"[-/]", " ", title.lower().replace("\u2019", "'")).split())
    if _has_any(normalized, [r"\bundergrad"]):
        return False
    return _has_any(normalized, _GRAD_TITLE_TERMS)


# ── Pulling description text out of each ATS's raw payload ────────────────────

def description_from_raw(raw: Optional[dict]) -> Optional[str]:
    """Return the posting body already present in an adapter's raw payload.

    Lever's list endpoint and Greenhouse's ``content=true`` both include the
    full body. Workday's list endpoint doesn't (see
    ``WorkdayAdapter.fetch_description``), and Selenium only scrapes titles —
    both return None here.
    """
    if not raw:
        return None
    # Workday detail payload, if a caller stashed one.
    if isinstance(raw.get("jobPostingInfo"), dict):
        return html_to_text(raw["jobPostingInfo"].get("jobDescription"))
    # Lever
    if "descriptionPlain" in raw or "lists" in raw:
        parts = [raw.get("descriptionPlain") or ""]
        for item in raw.get("lists") or []:
            parts.append(item.get("text") or "")
            parts.append(html_to_text(item.get("content")))
        parts.append(raw.get("additionalPlain") or "")
        return "\n".join(p for p in parts if p)
    # Greenhouse
    if raw.get("content"):
        return html_to_text(raw["content"])
    return None
