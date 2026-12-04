"""The reply agent's rules: language, intents, FAQs, hand-overs, and what it must never say."""

from __future__ import annotations

import pytest

from tests.harness import pgsession

pgsession.install_stubs()

from vendii.modules.messaging import agent  # noqa: E402
from vendii.modules.messaging.agent import Facts, compose_rules  # noqa: E402
from vendii.modules.messaging.presence import effective, visible  # noqa: E402

CFG = {"name": "Mira", "greeting": None, "faqs": [
    {"q": "Is parking included?", "a": "Yes, one underground parking space is included."},
    {"q": "Are pets allowed?", "a": "Small pets are welcome."}],
    "handoff_topics": ["mortgage"], "hours": "Mon–Sat 9–18", "policies": "Viewings by appointment, Mon–Sat.",
    "share_listing_facts": True}
FACTS = Facts(title="Flat in Blloku", status="active", price="120,000 EUR", negotiable=True, place="Blloku, Tirana",
              size="96", rooms="2")


@pytest.mark.parametrize(("text", "lang"), [
    ("Is it still available?", "en"), ("Pershendetje, a eshte ende ne dispozicion?", "sq"),
    ("Ciao, è ancora disponibile?", "it"), ("لسه متاح؟", "ar")])
def test_language_is_detected(text, lang) -> None:
    assert agent.detect_lang(text) == lang


def test_answers_listing_facts_in_the_askers_language() -> None:
    r = compose_rules(CFG, FACTS, "Hi, is it still available and what's the price?", "Arta", first=True)
    assert not r.handoff and "Mira" in r.text and "still available" in r.text and "120,000 EUR" in r.text
    ar = compose_rules(CFG, FACTS, "السلام عليكم، المساحة كام وفين المكان؟", "Arta", first=False)
    assert not ar.handoff and "96" in ar.text and "Blloku" in ar.text and ar.lang == "ar"


def test_faq_matches_paraphrases() -> None:
    r = compose_rules(CFG, FACTS, "does it come with a parking space?", "Arta", first=False)
    assert "underground parking" in r.text and not r.handoff


def test_never_negotiates_and_hands_over() -> None:
    for text in ("What's your last price?", "Can you give me a discount?", "اخر سعر كام؟", "ka ulje?"):
        r = compose_rules(CFG, FACTS, text, "Arta", first=False)
        assert r.handoff
        assert any(w in r.text.lower() for w in ("offer", "ofert", "عرض"))
        assert "120,000" not in r.text  # never quotes a "final" price either


def test_handoff_topics_and_unknowns_go_to_the_person() -> None:
    assert compose_rules(CFG, FACTS, "Can you help with a mortgage?", "Arta", first=False).handoff
    r = compose_rules(CFG, FACTS, "Is the neighbour noisy at night?", "Arta", first=False)
    assert r.handoff and "Arta" in r.text and "Mon–Sat 9–18" in r.text


def test_contact_details_are_always_scrubbed() -> None:
    cfg = {**CFG, "faqs": [{"q": "how can I call you", "a": "Call +355 69 123 4567 or mail arta@example.com"}]}
    r = compose_rules(cfg, FACTS, "how can I call you?", "Arta", first=False)
    assert "4567" not in r.text and "@" not in r.text


def test_listing_facts_can_be_kept_private() -> None:
    r = compose_rules({**CFG, "share_listing_facts": False}, FACTS, "what's the price?", "Arta", first=False)
    assert "120,000" not in r.text and r.handoff


def test_questions_are_split_for_agent_sessions() -> None:
    assert agent.split_questions("Is parking included? Pets allowed\n- When can I visit") == [
        "Is parking included?", "Pets allowed?", "When can I visit?"]
    assert agent.split_questions("فيه جراج؟ الحيوانات مسموحة؟") == ["فيه جراج؟", "الحيوانات مسموحة؟"]


@pytest.mark.parametrize(("mode", "live", "idle", "out"), [
    ("auto", True, False, "online"), ("auto", True, True, "away"), ("auto", False, False, "offline"),
    ("busy", True, False, "busy"), ("away", True, False, "away"), ("invisible", True, False, "offline"),
    ("busy", False, False, "offline")])
def test_effective_status(mode, live, idle, out) -> None:
    assert effective(mode, live, idle) == out


def test_last_seen_privacy_is_reciprocal() -> None:
    base = {"mode": "auto", "show_last_seen": True, "status_text": None, "status_emoji": None, "last_seen_at": "t"}
    assert visible(base, base, "offline")["last_seen_at"] == "t"
    assert visible({**base, "show_last_seen": False}, base, "offline")["last_seen_at"] is None
    assert visible(base, {**base, "show_last_seen": False}, "offline")["last_seen_at"] is None
    assert visible(base, {**base, "mode": "invisible"}, "offline")["last_seen_at"] is None
    assert visible(base, base, "online")["last_seen_at"] is None
