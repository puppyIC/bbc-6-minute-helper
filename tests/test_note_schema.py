import json
import shutil
import uuid
from pathlib import Path

from scripts.validate_notes import validate_note_data, validate_note_directory, validate_note_file


def build_valid_note():
    return {
        "episode_number": "260101",
        "title": "Sample Title",
        "generated_at": "2026-03-06T10:00:00",
        "modules": {
            "summary": {
                "available": True,
                "status_text": "generated",
                "detail": "summary",
                "content": {"text_en": "A short summary."},
            },
            "transcript": {
                "available": True,
                "status_text": "generated",
                "detail": "transcript",
                "content": {"paragraphs_en": ["A: hello", "B: hi"]},
            },
            "vocabulary": {
                "available": True,
                "status_text": "generated",
                "detail": "vocab",
                "content": [{"term": "term", "definition_en": "definition"}],
            },
            "expressions": {
                "available": True,
                "status_text": "generated",
                "detail": "expressions",
                "content": [{"expression": "phrase", "meaning_en": "meaning"}],
            },
            "cultural_notes": {
                "available": True,
                "status_text": "generated",
                "detail": "culture",
                "content": [{"title_en": "title", "text_en": "text"}],
            },
            "practice": {
                "available": True,
                "status_text": "generated",
                "detail": "practice",
                "content": [{"question_en": "Q", "prompt_en": "P"}],
            },
        },
        "files": {"html": "ep_260101_Sample_Title.html"},
    }


def test_validate_note_data_accepts_valid_payload():
    errors = validate_note_data(build_valid_note())
    assert errors == []


def test_validate_note_data_rejects_missing_module():
    note = build_valid_note()
    note["modules"].pop("practice")
    errors = validate_note_data(note)
    assert any("modules.practice is required" in err for err in errors)


def test_validate_note_data_rejects_wrong_type():
    note = build_valid_note()
    note["modules"]["vocabulary"]["content"] = {}
    errors = validate_note_data(note)
    assert any("modules.vocabulary.content must be list" in err for err in errors)


def test_validate_note_file_accepts_existing_dataset_sample():
    sample_files = sorted(Path("data/notes").glob("*.json"))
    assert sample_files, "Expected at least one note file in data/notes"
    errors = validate_note_file(sample_files[0])
    assert errors == []


def test_validate_note_directory_reports_failures():
    workdir = Path("tests") / f"_note_validation_{uuid.uuid4().hex}"
    workdir.mkdir(parents=True, exist_ok=True)

    ok_file = workdir / "ok.json"
    bad_file = workdir / "bad.json"
    ok_file.write_text(json.dumps(build_valid_note(), ensure_ascii=False), encoding="utf-8")
    bad_payload = build_valid_note()
    bad_payload["files"] = {}
    bad_file.write_text(json.dumps(bad_payload, ensure_ascii=False), encoding="utf-8")

    try:
        result = validate_note_directory(workdir)
        assert result[ok_file] == []
        assert any("files.html" in err for err in result[bad_file])
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
