import io
import zipfile

import pytest

from tests.harness import pgsession

pgsession.install_stubs()

from vendii.modules.jobs import cv  # noqa: E402
from vendii.modules.listing.schemas import ScreeningQuestion  # noqa: E402
from vendii.modules.listing.service import public_screening  # noqa: E402

TEXT = """ANA HOXHA
Receptionist · Tirana, Albania
ana.hoxha@example.com  +355 69 123 4567
linkedin.com/in/ana-hoxha
Experience: Hotel Arta 2021-2024"""


def _docx(paragraphs: list[str]) -> bytes:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document {ns}><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


def test_text_from_word_and_plain_files():
    assert cv.extract_text(_docx(["Ana Hoxha", "Receptionist"]), "application/vnd.openxmlformats-officedocument.wordprocessingml.document") \
        == "Ana Hoxha\nReceptionist"
    assert cv.extract_text(TEXT.encode(), "text/plain").startswith("ANA HOXHA")
    assert cv.extract_text(b"\x00\x01garbage", "application/pdf") == ""


def test_rules_read_contact_details_and_name():
    p = cv.rules_profile(TEXT)
    assert p["full_name"] == "Ana Hoxha"
    assert p["email"] == "ana.hoxha@example.com"
    assert p["phone"] == "+355691234567"
    assert p["links"] == ["linkedin.com/in/ana-hoxha"]


def test_profile_cleaning_caps_and_shapes():
    out = cv._clean({"full_name": " Ana ", "years_experience": "75", "skills": ["a"] * 30,
                     "experience": [{"title": "Receptionist", "company": "Hotel Arta", "extra": "x"}], "bogus": 1})
    assert out["full_name"] == "Ana" and out["years_experience"] == 60 and len(out["skills"]) == 20
    assert out["experience"] == [{"title": "Receptionist", "company": "Hotel Arta", "from": "", "to": ""}]
    assert "bogus" not in out


def test_screening_questions_shape():
    q = ScreeningQuestion(id="shift", text="Which shift?", kind="choice", options=["Morning", " Evening ", ""], preferred="Evening")
    assert q.options == ["Morning", "Evening"]
    with pytest.raises(ValueError):
        ScreeningQuestion(id="x", text="Licence?", kind="yes_no", preferred="maybe")
    with pytest.raises(ValueError):
        ScreeningQuestion(id="y", text="Pick one", kind="choice", options=["Only"])
    shown = public_screening([q.model_dump()], owner=False)
    assert "preferred" not in shown[0]
