"""How well a job fits a person: a score from 0 to 100 and the reasons behind it.

The person's side is their career profile (read from the CV by the AI, checked by them) and what they want; the
job's side is its text and its fields. The score is computed by plain rules, so it is instant, free, the same
every time, and each part can be explained on screen. A part counts only when both sides say something about
it, so a short profile or a short job post is not punished for what it leaves out.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# Weights of the parts that make up the score.
W_SKILLS, W_ROLE, W_EXPERIENCE, W_LANGUAGES, W_PLACE = 40, 25, 15, 10, 10
SKILLS_FOR_FULL = 4          # this many of the person's skills in the post (or all, if they list fewer) is a full fit
CITIZENS_ONLY_CAP = 35       # a job open to citizens only can't fit someone who needs a visa or permit

# The years each experience level usually asks for.
LEVEL_YEARS = {"no_experience": 0, "junior": 0, "mid": 2, "senior": 5, "lead": 7}

STOP = {
    "and", "the", "for", "with", "of", "in", "at", "to", "a", "an", "or", "e", "dhe", "per", "për", "di", "del", "della",
    "senior", "junior", "lead", "mid", "head", "chief", "assistant", "trainee", "intern", "staff", "sr", "jr",
    "مع", "في", "و", "من", "على", "أول", "مساعد",
}

# Language names as a CV may write them, in the four site languages and their own, to the codes jobs use.
LANGUAGE_NAMES: dict[str, str] = {}
for code, names in {
    "sq": ("albanian", "shqip", "shqipe", "albanese", "الألبانية", "ألباني", "ألبانية"),
    "en": ("english", "anglisht", "inglese", "الإنجليزية", "الانجليزية", "إنجليزي", "انجليزي", "انجليزية"),
    "it": ("italian", "italisht", "italiano", "الإيطالية", "إيطالي", "ايطالي"),
    "de": ("german", "gjermanisht", "tedesco", "deutsch", "الألمانية", "ألماني"),
    "el": ("greek", "greqisht", "greco", "ελληνικά", "اليونانية", "يوناني"),
    "fr": ("french", "frëngjisht", "frengjisht", "francese", "français", "francais", "الفرنسية", "فرنسي"),
    "tr": ("turkish", "turqisht", "turco", "türkçe", "turkce", "التركية", "تركي"),
    "ar": ("arabic", "arabisht", "arabo", "العربية", "عربي", "عربية"),
    "es": ("spanish", "spanjisht", "spagnolo", "español", "espanol", "الإسبانية", "إسباني"),
}.items():
    LANGUAGE_NAMES[code] = code
    for n in names:
        LANGUAGE_NAMES[n] = code

_NON_WORD = re.compile(r"[^\w+#.]+", re.UNICODE)


def norm(text: str) -> str:
    """Lower case, words only (keeping + # . for C++, C#, Node.js), single spaces, padded for whole-word search."""
    t = _NON_WORD.sub(" ", (text or "").lower())
    t = re.sub(r"\.(?=\s|$)", " ", t)          # a full stop at a word's end is punctuation, not part of the word
    return " " + " ".join(t.split()) + " "


def _tokens(text: str) -> set[str]:
    return {w for w in norm(text).split() if len(w) >= 3 and w not in STOP}


def _as_list(v: Any) -> list[str]:
    if v is None or v == "":
        return []
    return [str(x) for x in v] if isinstance(v, list) else [str(v)]


def language_codes(langs: Any) -> set[str]:
    """The job-language codes a profile's languages stand for ("English", "Anglisht", "en" → "en")."""
    out: set[str] = set()
    for item in langs if isinstance(langs, list) else []:
        name = (item.get("language") if isinstance(item, dict) else item) or ""
        for word in [str(name).strip().lower(), *norm(str(name)).split()]:
            if word in LANGUAGE_NAMES:
                out.add(LANGUAGE_NAMES[word])
                break
    return out


@dataclass
class Seeker:
    """The person's side, as matching needs it."""
    skills: list[str] = field(default_factory=list)
    roles: list[str] = field(default_factory=list)          # wanted roles first, then the CV headline
    years: int | None = None
    languages: set[str] = field(default_factory=set)
    location_paths: list[str] = field(default_factory=list)  # ltree paths of the places they want to work in
    work_modes: list[str] = field(default_factory=list)
    employment_types: list[str] = field(default_factory=list)
    needs_visa: bool = False

    @classmethod
    def build(cls, profile: dict[str, Any], *, target_roles: list[str] | None = None, location_paths: list[str] | None = None,
              work_modes: list[str] | None = None, employment_types: list[str] | None = None, needs_visa: bool = False) -> Seeker:
        roles = [r for r in (target_roles or []) if r.strip()]
        if isinstance(profile.get("headline"), str) and profile["headline"].strip():
            roles.append(profile["headline"])
        years = profile.get("years_experience")
        return cls(skills=[s for s in profile.get("skills") or [] if isinstance(s, str) and s.strip()][:20], roles=roles,
                   years=int(years) if isinstance(years, int) else None, languages=language_codes(profile.get("languages")),
                   location_paths=list(location_paths or []), work_modes=list(work_modes or []),
                   employment_types=list(employment_types or []), needs_visa=needs_visa)

    @property
    def empty(self) -> bool:
        return not (self.skills or self.roles or self.years is not None or self.languages)


@dataclass
class Job:
    """The job's side, as matching needs it."""
    title: str
    text: str                      # title, summary, description and category, for finding skills
    attributes: dict[str, Any]
    location_path: str | None = None

    @classmethod
    def build(cls, *, title: str, summary: str = "", description: str = "", category: str = "",
              attributes: dict[str, Any] | None = None, location_path: str | None = None) -> Job:
        return cls(title=title, text=" ".join((title, category, summary, description)), attributes=attributes or {},
                   location_path=location_path)


def _years_needed(attrs: dict[str, Any]) -> int | None:
    try:
        if attrs.get("experience_years") not in (None, ""):
            return max(0, int(attrs["experience_years"]))
    except (TypeError, ValueError):
        pass
    levels = [LEVEL_YEARS[v] for v in _as_list(attrs.get("experience_level")) if v in LEVEL_YEARS]
    return min(levels) if levels else None


def _in_place(job_path: str | None, wanted: list[str]) -> bool:
    return bool(job_path) and any(job_path == w or job_path.startswith(w + ".") for w in wanted)  # type: ignore[union-attr]


def score(seeker: Seeker, job: Job) -> dict[str, Any]:
    """{"score": 0–100, "level": strong|good|fair|low, "reasons": {...}} for one job and one person."""
    attrs = job.attributes
    text = norm(job.text)
    got = 0.0
    out_of = 0
    reasons: dict[str, Any] = {}

    if seeker.skills:
        found = []
        for s in seeker.skills:
            n = norm(s)
            if n.strip() and n in text and n.strip() not in found:
                found.append(s.strip())
        reasons["skills"] = found[:8]
        got += W_SKILLS * min(1.0, len(found) / min(SKILLS_FOR_FULL, len(seeker.skills)))
        out_of += W_SKILLS

    if seeker.roles:
        title_norm, title_tokens = norm(job.title), _tokens(job.title)
        best = 0.0
        for r in seeker.roles:
            rn = norm(r)
            if rn.strip() and rn in title_norm:
                best = 1.0
                break
            want = _tokens(r)
            if want and title_tokens:
                best = max(best, len(want & title_tokens) / min(len(want), len(title_tokens)))
        reasons["role"] = best >= 0.5
        got += W_ROLE * best
        out_of += W_ROLE

    needed = _years_needed(attrs)
    if needed is not None and seeker.years is not None:
        gap = needed - seeker.years
        reasons["experience"] = "meets" if gap <= 0 else "close" if gap <= 2 else "below"
        reasons["years_needed"] = needed
        got += W_EXPERIENCE * (1.0 if gap <= 0 else 0.5 if gap <= 2 else 0.0)
        out_of += W_EXPERIENCE

    asked = [c for c in _as_list(attrs.get("job_languages")) if c in LANGUAGE_NAMES.values()]
    if asked and seeker.languages:
        have = [c for c in asked if c in seeker.languages]
        reasons["languages_missing"] = [c for c in asked if c not in seeker.languages]
        got += W_LANGUAGES * len(have) / len(asked)
        out_of += W_LANGUAGES

    modes = _as_list(attrs.get("work_mode"))
    remote = "remote" in modes
    if seeker.location_paths or seeker.work_modes:
        place = 0.0
        if remote and (not seeker.work_modes or "remote" in seeker.work_modes):
            place = 1.0
        elif _in_place(job.location_path, seeker.location_paths):
            place = 1.0 if not seeker.work_modes or set(modes) & set(seeker.work_modes) or not modes else 0.5
        elif not seeker.location_paths and set(modes) & set(seeker.work_modes):
            place = 1.0
        reasons["place"] = place >= 1.0
        got += W_PLACE * place
        out_of += W_PLACE
    if remote:
        reasons["remote"] = True

    types = _as_list(attrs.get("employment_type"))
    if seeker.employment_types and types:
        reasons["type"] = bool(set(types) & set(seeker.employment_types))

    value = round(100 * got / out_of) if out_of else 0
    if seeker.employment_types and types and not reasons["type"]:
        value = round(value * 0.8)          # the wrong kind of contract makes a good fit less useful, not useless

    auth = set(_as_list(attrs.get("work_authorization")))
    if seeker.needs_visa:
        if "visa_sponsorship" in auth:
            reasons["visa"] = "sponsors"
        elif "work_permit_support" in auth:
            reasons["visa"] = "permit_help"
        elif "citizens_only" in auth:
            reasons["visa"] = "citizens_only"
            value = min(value, CITIZENS_ONLY_CAP)
        elif not remote:
            reasons["visa"] = "unknown"

    value = max(0, min(100, value))
    level = "strong" if value >= 75 else "good" if value >= 55 else "fair" if value >= 35 else "low"
    return {"score": value, "level": level, "reasons": reasons}
