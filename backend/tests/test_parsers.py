import zipfile

import pytest

from ingestion import parsers

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'


def make_zip(path, files):
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return path


def slide(*paragraphs):
    body = "".join(f"<a:p><a:r><a:t>{p}</a:t></a:r></a:p>" for p in paragraphs)
    return f'<p:sld {P} {A}><p:cSld><p:spTree><p:sp><p:txBody>{body}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>'


def test_pptx_slides_in_presentation_order_with_speaker_notes(tmp_path):
    path = make_zip(tmp_path / "deck.pptx", {
        # Presentation order is slide2.xml first, then slide1.xml.
        "ppt/presentation.xml": f'<p:presentation {P} {R}><p:sldIdLst>'
                                '<p:sldId id="256" r:id="rId9"/><p:sldId id="257" r:id="rId8"/></p:sldIdLst></p:presentation>',
        "ppt/_rels/presentation.xml.rels": f'<Relationships {REL}>'
                                           '<Relationship Id="rId8" Target="slides/slide1.xml" Type="x/slide"/>'
                                           '<Relationship Id="rId9" Target="slides/slide2.xml" Type="x/slide"/></Relationships>',
        "ppt/slides/slide1.xml": slide("Chain rule", "dz/dt = f_x dx/dt + f_y dy/dt"),
        "ppt/slides/slide2.xml": slide("Lecture 7", "Functions of several variables"),
        "ppt/slides/_rels/slide1.xml.rels": f'<Relationships {REL}><Relationship Id="rId1" '
                                            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" '
                                            'Target="../notesSlides/notesSlide1.xml"/></Relationships>',
        "ppt/notesSlides/notesSlide1.xml": slide("Remember the tree diagram.", "1"),
    })

    segments = parsers.read_pptx_slides(path)

    assert segments == [
        (1, "Lecture 7\nFunctions of several variables"),
        (2, "Chain rule\ndz/dt = f_x dx/dt + f_y dy/dt\n\nSpeaker notes: Remember the tree diagram."),
    ]


def test_pptx_without_presentation_order_falls_back_to_slide_numbers(tmp_path):
    path = make_zip(tmp_path / "deck.pptx", {
        "ppt/slides/slide10.xml": slide("ten"),
        "ppt/slides/slide2.xml": slide("two"),
    })

    assert [text for _, text in parsers.read_pptx_slides(path)] == ["two", "ten"]


def test_docx_paragraphs_tables_tabs_and_breaks(tmp_path):
    document = (
        f'<w:document {W}><w:body>'
        '<w:p><w:r><w:t>Heading</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>a</w:t><w:tab/><w:t>b</w:t><w:br/><w:t>c</w:t></w:r></w:p>'
        '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>n</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>n!</w:t></w:r></w:p></w:tc></w:tr>'
        '<w:tr><w:tc><w:p><w:r><w:t>3</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>6</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
        '<w:p/></w:body></w:document>'
    )
    path = make_zip(tmp_path / "notes.docx", {"word/document.xml": document})

    assert parsers.read_docx(path) == [(None, "Heading\na\tb\nc\nn | n!\n3 | 6")]


def test_pdf_pages_are_numbered_and_protected_pdfs_are_opened(tmp_path, monkeypatch):
    calls = []

    class Page:
        def __init__(self, text):
            self.text = text

        def extract_text(self):
            return self.text

    class FakeReader:
        is_encrypted = True

        def __init__(self, path):
            self.pages = [Page("first"), Page(None), Page("third")]

        def decrypt(self, password):
            calls.append(password)

    monkeypatch.setattr(parsers, "PdfReader", FakeReader)

    assert parsers.read_pdf_pages(tmp_path / "x.pdf") == [(1, "first"), (2, ""), (3, "third")]
    assert calls == [""]


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Café notes".encode("utf-8"), "Café notes"),
        ("﻿Café".encode("utf-8"), "Café"),
        ("Café".encode("utf-16"), "Café"),
        ("Café".encode("cp1252"), "Café"),
    ],
)
def test_text_files_in_common_encodings(tmp_path, raw, expected):
    path = tmp_path / "n.txt"
    path.write_bytes(raw)

    assert parsers.read_text_file(path) == expected


def test_parse_file_types_and_source_types(tmp_path):
    notes = tmp_path / "data" / "notes"
    notes.mkdir(parents=True)
    (notes / "a.md").write_text("# Title", encoding="utf-8")

    assert parsers.parse_file(notes / "a.md") == ([(None, "# Title")], "note")
    with pytest.raises(ValueError):
        parsers.parse_file(notes / "a.exe")
