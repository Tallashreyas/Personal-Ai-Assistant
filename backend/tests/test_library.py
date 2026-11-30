import pytest

import library


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Lecture 7.PDF", "Lecture 7.pdf"),
        ("../../secret/evil.pdf", "evil.pdf"),
        (r"C:\Users\me\Desktop\Slides.pptx", "Slides.pptx"),
        ("what?<draft>.md", "what__draft_.md"),
        ("CON.txt", "CON_.txt"),
        ("  notes .docx", "notes.docx"),
    ],
)
def test_safe_filename(name, expected):
    assert library.safe_filename(name) == expected


@pytest.mark.parametrize("name", ["virus.exe", "archive.zip", ".pdf", "noextension", "..."])
def test_unsupported_names_are_rejected(name):
    with pytest.raises(ValueError):
        library.safe_filename(name)


def test_save_puts_files_in_the_right_folder_without_overwriting(library_root):
    assert library.save("Lecture 7.pdf", b"%PDF-1") == "pdfs/Lecture 7.pdf"
    assert library.save("Lecture 7.pdf", b"%PDF-2") == "pdfs/Lecture 7 (2).pdf"
    assert library.save("deck.pptx", b"PK") == "pdfs/deck.pptx"
    assert library.save("essay.docx", b"PK") == "notes/essay.docx"
    assert library.save("todo.md", b"- x") == "notes/todo.md"

    assert (library_root.data / "pdfs" / "Lecture 7.pdf").read_bytes() == b"%PDF-1"
    assert not list(library_root.data.rglob("*.part"))


def test_save_refuses_large_files(library_root, monkeypatch):
    monkeypatch.setattr(library, "MAX_UPLOAD_BYTES", 10)

    with pytest.raises(library.UploadTooLarge):
        library.save("big.txt", b"x" * 11)


def test_list_files_skips_temp_lock_and_hidden_files(library_root):
    notes = library_root.data / "notes"
    for name in ["a.md", "~$deck.pptx", ".hidden.md", ".upload-1234.part", "image.png"]:
        (notes / name).write_bytes(b"x")

    assert [f["path"] for f in library.list_files()] == ["notes/a.md"]
    assert library.list_files()[0] == {"path": "notes/a.md", "type": "md", "size": 1}


def test_remove_moves_the_file_to_data_removed(library_root):
    library.save("old.md", b"old notes")
    library.save("old.md", b"newer")  # notes/old (2).md

    assert library.remove("notes/old.md") == "notes/old.md"

    assert not (library_root.data / "notes" / "old.md").exists()
    assert (library_root.data / "removed" / "old.md").read_bytes() == b"old notes"
    library.save("old.md", b"again")
    library.remove("notes/old.md")
    assert (library_root.data / "removed" / "old (2).md").read_bytes() == b"again"


@pytest.mark.parametrize("path", ["notes/missing.md", "../outside.md", "index_raw.json", "removed/old.md", "notes"])
def test_remove_only_works_on_library_files(library_root, path):
    (library_root.data.parent / "outside.md").write_text("x", encoding="utf-8")
    (library_root.data / "index_raw.json").write_text("[]", encoding="utf-8")

    with pytest.raises(FileNotFoundError):
        library.remove(path)
