import argparse
import json
from pathlib import Path

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "note_schema.json"
REQUIRED_MODULES = (
    "summary",
    "transcript",
    "vocabulary",
    "expressions",
    "cultural_notes",
    "practice",
)


def _require_type(errors, value, expected_type, path):
    if not isinstance(value, expected_type):
        errors.append(f"{path} must be {expected_type.__name__}")
        return False
    return True


def _non_empty_string(value):
    return isinstance(value, str) and value.strip() != ""


def _has_any_key(obj, keys):
    return any(_non_empty_string(obj.get(key)) for key in keys)


def _validate_base_module(errors, module_name, module_obj):
    path = f"modules.{module_name}"
    if not _require_type(errors, module_obj, dict, path):
        return False

    if not _require_type(errors, module_obj.get("available"), bool, f"{path}.available"):
        pass
    if not _require_type(errors, module_obj.get("status_text"), str, f"{path}.status_text"):
        pass
    if not _require_type(errors, module_obj.get("detail"), str, f"{path}.detail"):
        pass

    if "content" not in module_obj:
        errors.append(f"{path}.content is required")
        return False
    return True


def validate_note_data(data):
    errors = []

    if not _require_type(errors, data, dict, "root"):
        return errors

    for key in ("episode_number", "title", "generated_at", "modules", "files"):
        if key not in data:
            errors.append(f"{key} is required")

    if not _require_type(errors, data.get("episode_number"), str, "episode_number"):
        pass
    if not _require_type(errors, data.get("title"), str, "title"):
        pass
    if not _require_type(errors, data.get("generated_at"), str, "generated_at"):
        pass

    modules = data.get("modules")
    if not _require_type(errors, modules, dict, "modules"):
        modules = {}

    for module_name in REQUIRED_MODULES:
        if module_name not in modules:
            errors.append(f"modules.{module_name} is required")
            continue
        module_obj = modules[module_name]
        has_base = _validate_base_module(errors, module_name, module_obj)
        if not has_base:
            continue

        content = module_obj.get("content")
        path = f"modules.{module_name}.content"

        if module_name == "summary":
            if _require_type(errors, content, dict, path):
                if not _has_any_key(content, ("text", "text_en", "text_zh")):
                    errors.append(f"{path} must include at least one of text/text_en/text_zh")

        elif module_name == "transcript":
            if _require_type(errors, content, dict, path):
                paragraphs = content.get("paragraphs")
                paragraphs_en = content.get("paragraphs_en")
                if not isinstance(paragraphs, list) and not isinstance(paragraphs_en, list):
                    errors.append(f"{path} must include paragraphs or paragraphs_en as list")

        elif module_name == "vocabulary":
            if _require_type(errors, content, list, path):
                for index, item in enumerate(content):
                    item_path = f"{path}[{index}]"
                    if not _require_type(errors, item, dict, item_path):
                        continue
                    if not _non_empty_string(item.get("term")):
                        errors.append(f"{item_path}.term is required and must be non-empty string")
                    if not _has_any_key(item, ("definition", "definition_en")):
                        errors.append(f"{item_path} must include definition or definition_en")

        elif module_name == "expressions":
            if _require_type(errors, content, list, path):
                for index, item in enumerate(content):
                    item_path = f"{path}[{index}]"
                    if not _require_type(errors, item, dict, item_path):
                        continue
                    if not _non_empty_string(item.get("expression")):
                        errors.append(f"{item_path}.expression is required and must be non-empty string")
                    if not _has_any_key(item, ("meaning", "meaning_en")):
                        errors.append(f"{item_path} must include meaning or meaning_en")

        elif module_name == "cultural_notes":
            if _require_type(errors, content, list, path):
                for index, item in enumerate(content):
                    item_path = f"{path}[{index}]"
                    if not _require_type(errors, item, dict, item_path):
                        continue
                    if not _has_any_key(item, ("title", "title_en")):
                        errors.append(f"{item_path} must include title or title_en")
                    if not _has_any_key(item, ("text", "text_en")):
                        errors.append(f"{item_path} must include text or text_en")

        elif module_name == "practice":
            if _require_type(errors, content, list, path):
                for index, item in enumerate(content):
                    item_path = f"{path}[{index}]"
                    if not _require_type(errors, item, dict, item_path):
                        continue
                    if not _has_any_key(item, ("question", "question_en")):
                        errors.append(f"{item_path} must include question or question_en")
                    if not _has_any_key(item, ("prompt", "prompt_en")):
                        errors.append(f"{item_path} must include prompt or prompt_en")

    files = data.get("files")
    if _require_type(errors, files, dict, "files"):
        if not _non_empty_string(files.get("html")):
            errors.append("files.html is required and must be non-empty string")

    return errors


def validate_note_file(path):
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"JSON decode failed: {exc}"]
    return validate_note_data(data)


def validate_note_directory(directory):
    directory = Path(directory)
    results = {}
    for file_path in sorted(directory.glob("*.json")):
        results[file_path] = validate_note_file(file_path)
    return results


def main():
    parser = argparse.ArgumentParser(description="Validate note JSON files against project schema")
    parser.add_argument("--dir", default="data/notes", help="Directory containing note JSON files")
    parser.add_argument("--file", help="Validate one file instead of whole directory")
    args = parser.parse_args()

    print(f"Schema reference: {SCHEMA_PATH}")

    if args.file:
        file_path = Path(args.file)
        errors = validate_note_file(file_path)
        if errors:
            print(f"FAIL: {file_path}")
            for err in errors:
                print(f"  - {err}")
            return 1
        print(f"OK: {file_path}")
        return 0

    note_dir = Path(args.dir)
    if not note_dir.exists():
        print(f"Directory not found: {note_dir}")
        return 1

    results = validate_note_directory(note_dir)
    failed = {path: errs for path, errs in results.items() if errs}

    for path, errs in results.items():
        if not errs:
            print(f"OK: {path.name}")
        else:
            print(f"FAIL: {path.name}")
            for err in errs:
                print(f"  - {err}")

    print(f"\nValidated files: {len(results)}")
    print(f"Failed files: {len(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
