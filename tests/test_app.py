import os
import uuid

import app as app_module
from cache_manager import NOTES_DIR


def make_client():
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def test_index_route_ok():
    client = make_client()
    response = client.get("/")
    assert response.status_code == 200


def test_is_allowed_download_url_matrix():
    cases = [
        ("https://www.bbc.co.uk/a.pdf", True),
        ("https://bbc.co.uk/a.pdf", True),
        ("https://sub.bbci.co.uk/file", True),
        ("http://www.bbc.co.uk/a.pdf", False),
        ("https://example.com/a.pdf", False),
        ("file:///etc/passwd", False),
    ]

    for url, expected in cases:
        assert app_module.is_allowed_download_url(url) is expected


def test_resolve_safe_result_path_blocks_outside():
    outside = os.path.abspath("app.py")
    assert app_module.resolve_safe_result_path(outside) is None


def test_resolve_safe_result_path_allows_notes_dir_path():
    os.makedirs(NOTES_DIR, exist_ok=True)
    inside = os.path.join(NOTES_DIR, "unit_test_allowed.html")
    resolved = app_module.resolve_safe_result_path(inside)
    assert resolved is not None
    assert resolved.endswith("unit_test_allowed.html")


def test_download_pdf_missing_parameters_returns_error():
    client = make_client()
    response = client.get("/download_pdf")
    assert response.status_code == 200
    assert b"Missing download parameters" in response.data


def test_download_pdf_rejects_non_bbc_url():
    client = make_client()
    response = client.get(
        "/download_pdf",
        query_string={"url": "https://example.com/a.pdf", "title": "demo"},
    )
    assert response.status_code == 200
    assert b"Download URL is not allowed" in response.data


def test_download_pdf_success_returns_attachment(monkeypatch):
    client = make_client()
    os.makedirs(NOTES_DIR, exist_ok=True)
    fake_pdf = os.path.join(NOTES_DIR, f"unit_test_{uuid.uuid4().hex}.pdf")
    with open(fake_pdf, "wb") as handle:
        handle.write(b"%PDF-1.4\n")

    def fake_download(url, save_path):
        return fake_pdf

    monkeypatch.setattr(app_module, "download_pdf", fake_download)

    try:
        response = client.get(
            "/download_pdf",
            query_string={"url": "https://www.bbc.co.uk/a.pdf", "title": "demo"},
        )

        assert response.status_code == 200
        assert "attachment;" in response.headers.get("Content-Disposition", "").lower()
        assert response.data.startswith(b"%PDF-1.4")
        response.close()
    finally:
        if os.path.exists(fake_pdf):
            os.remove(fake_pdf)


def test_result_route_rejects_outside_path():
    client = make_client()
    outside = os.path.abspath("app.py")

    response = client.get("/result", query_string={"path": outside})
    assert response.status_code == 200
    assert b"Generation failed, please retry" in response.data


def test_result_route_allows_notes_file():
    client = make_client()
    os.makedirs(NOTES_DIR, exist_ok=True)
    test_path = os.path.join(NOTES_DIR, "unit_test_result.txt")

    with open(test_path, "wb") as handle:
        handle.write(b"ok")

    try:
        response = client.get("/result", query_string={"path": test_path})
        assert response.status_code == 200
        assert response.data == b"ok"
        response.close()
    finally:
        if os.path.exists(test_path):
            os.remove(test_path)


def test_notes_nonexistent_episode_shows_error():
    client = make_client()
    response = client.get("/notes/nonexistent-title")
    assert response.status_code == 200
    assert b"Episode not found or cache not updated" in response.data



def test_security_headers_present_on_response():
    client = make_client()
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert response.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "default-src" in response.headers.get("Content-Security-Policy", "")


def test_rate_limit_blocks_after_threshold(monkeypatch):
    client = make_client()

    monkeypatch.setattr(app_module, "RATE_LIMIT_MAX_REQUESTS", 1)
    monkeypatch.setattr(app_module, "RATE_LIMIT_WINDOW_SECONDS", 60)
    app_module.RATE_LIMIT_BUCKETS.clear()

    first = client.get("/download_pdf")
    assert first.status_code == 200

    second = client.get("/download_pdf")
    assert second.status_code == 429
    assert b"Too Many Requests" in second.data
