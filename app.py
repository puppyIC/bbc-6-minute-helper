import json
import logging
import os
import time
from html import escape
from logging.handlers import TimedRotatingFileHandler
from urllib.parse import urlparse

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

if load_dotenv:
    load_dotenv()

from flask import Flask, Response, g, redirect, render_template, request, send_file, send_from_directory, url_for


def env_bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name, default):
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def env_list(name, default):
    value = os.getenv(name)
    if not value:
        return default
    items = [item.strip().lower() for item in value.split(",")]
    return tuple(item for item in items if item) or default

from bbc_download import download_pdf, load_local_episodes
from cache_manager import (
    AUDIO_DIR,
    build_safe_filename,
    check_local_storage,
    COVERS_DIR,
    NOTES_DIR,
    OUTPUT_DIR,
    TRANSCRIPTS_DIR,
    generate_trending_tags,
    get_topic_by_key,
    initialize_cache,
    record_analytics,
    score_episode_topics,
)

app = Flask(__name__)
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.jinja_env.auto_reload = True

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE_DIR, "logs")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()


def configure_logging():
    os.makedirs(LOG_DIR, exist_ok=True)

    logger = logging.getLogger("bbc_agent")
    if logger.handlers:
        return logger

    level = getattr(logging, LOG_LEVEL, logging.INFO)
    logger.setLevel(level)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        "%Y-%m-%d %H:%M:%S",
    )

    app_handler = TimedRotatingFileHandler(
        os.path.join(LOG_DIR, "app.log"),
        when="midnight",
        backupCount=14,
        encoding="utf-8",
    )
    app_handler.setLevel(level)
    app_handler.setFormatter(formatter)

    error_handler = TimedRotatingFileHandler(
        os.path.join(LOG_DIR, "error.log"),
        when="midnight",
        backupCount=30,
        encoding="utf-8",
    )
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)

    logger.addHandler(app_handler)
    logger.addHandler(error_handler)
    logger.addHandler(console_handler)
    logger.propagate = False
    return logger


LOGGER = configure_logging()

PER_PAGE = env_int("PER_PAGE", 12)
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")
ALLOWED_DOWNLOAD_HOST_SUFFIXES = env_list("ALLOWED_DOWNLOAD_HOST_SUFFIXES", ("bbc.co.uk", "bbci.co.uk"))
APP_HOST = os.getenv("APP_HOST", "0.0.0.0")
APP_PORT = env_int("APP_PORT", 5000)
APP_DEBUG = env_bool("FLASK_DEBUG", False)
RATE_LIMIT_WINDOW_SECONDS = env_int("RATE_LIMIT_WINDOW_SECONDS", 60)
RATE_LIMIT_MAX_REQUESTS = env_int("RATE_LIMIT_MAX_REQUESTS", 60)
RATE_LIMIT_PATH_PREFIXES = ("/download_pdf", "/downloads/", "/transcripts/", "/audio/")
SECURITY_CSP = os.getenv(
    "SECURITY_CSP",
    "default-src 'self'; img-src 'self' data:; media-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'",
)
RATE_LIMIT_BUCKETS = {}
NOTE_MODULES = [
    {
        "key": "summary",
        "label": "Summary",
        "description": "A quick overview of the topic and the main idea.",
        "recommended": True,
    },
    {
        "key": "transcript",
        "label": "Transcript",
        "description": "Original dialogue for close reading, listening and retelling.",
        "recommended": True,
    },
    {
        "key": "vocabulary",
        "label": "Vocabulary",
        "description": "Key words with meaning and example sentences.",
        "recommended": True,
    },
    {
        "key": "expressions",
        "label": "Expressions",
        "description": "Useful phrases, natural meanings and examples.",
        "recommended": False,
    },
    {
        "key": "cultural_notes",
        "label": "Cultural Notes",
        "description": "Context that helps explain the background and setting.",
        "recommended": False,
    },
    {
        "key": "practice",
        "label": "Practice",
        "description": "Questions for comprehension, discussion and writing.",
        "recommended": False,
    },
]
MODULE_LOOKUP = {item["key"]: item for item in NOTE_MODULES}


def sanitize_title(title):
    return build_safe_filename(title)


MONTH_NAMES = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

def format_episode_date(number):
    if not number:
        return ""
    try:
        num = str(number)
        if len(num) == 6:
            year = int(num[:2])
            year = 2000 + year if year < 100 else year
            month = int(num[2:4])
            day = int(num[4:6])
        elif len(num) >= 8:
            year = int(num[:4])
            month = int(num[4:6])
            day = int(num[6:8])
        else:
            return ""
        
        if month > 0 and month <= 12 and day > 0 and day <= 31:
            month_name = MONTH_NAMES[month]
            return f"{day} {month_name} {year}"
        return ""
    except:
        return ""


def build_episode_asset_prefix(episode):
    episode_number = episode.get("number", "")
    safe_title = sanitize_title(episode.get("title"))
    if episode_number:
        return f"ep_{episode_number}_{safe_title}"
    return f"cover_{safe_title}"


def build_note_prefix(episode):
    episode_number = str(episode.get("number", "")).strip()
    safe_title = sanitize_title(episode.get("title"))
    if episode_number:
        return f"ep_{episode_number}_{safe_title}"
    return safe_title


def is_allowed_download_url(url):
    try:
        parsed = urlparse((url or "").strip())
    except Exception:
        return False

    if parsed.scheme != "https":
        return False

    host = (parsed.hostname or "").lower()
    if not host:
        return False

    return any(host == suffix or host.endswith(f".{suffix}") for suffix in ALLOWED_DOWNLOAD_HOST_SUFFIXES)


def resolve_safe_result_path(raw_path):
    if not raw_path:
        return None

    normalized = os.path.abspath(raw_path)
    allowed_roots = [os.path.abspath(NOTES_DIR), os.path.abspath(OUTPUT_DIR)]
    for root in allowed_roots:
        if normalized == root or normalized.startswith(root + os.sep):
            return normalized
    return None


def find_cover_image(episode):
    prefix = build_episode_asset_prefix(episode)
    for ext in IMAGE_EXTENSIONS:
        filename = f"{prefix}{ext}"
        if os.path.exists(os.path.join(COVERS_DIR, filename)):
            return f"/covers/{filename}"

    episode_number = str(episode.get("number", "")).strip()
    if episode_number:
        for filename in sorted(os.listdir(COVERS_DIR)):
            if not filename.startswith(f"ep_{episode_number}_"):
                continue
            if not filename.lower().endswith(IMAGE_EXTENSIONS):
                continue
            return f"/covers/{filename}"

    safe_title = sanitize_title(episode.get("title"))
    for filename in sorted(os.listdir(COVERS_DIR)):
        if not filename.lower().endswith(IMAGE_EXTENSIONS):
            continue
        if filename.startswith(f"cover_{safe_title}") or safe_title in filename:
            return f"/covers/{filename}"
    return None


def find_local_pdf_link(title):
    local_pdf_path = check_local_storage(title)
    if not local_pdf_path:
        return None
    rel_path = os.path.relpath(local_pdf_path, TRANSCRIPTS_DIR).replace("\\", "/")
    return f"/transcripts/{rel_path}"


def find_local_audio_link(episode):
    episode_number = episode.get("number", "")
    safe_title = build_safe_filename(episode.get("title", ""))
    
    if episode_number and len(episode_number) >= 4:
        year = f"20{episode_number[:2]}"
        month = episode_number[2:4]
        audio_dir = os.path.join(AUDIO_DIR, year, month)
        if os.path.isdir(audio_dir):
            prefix = f"ep_{episode_number}_"
            for filename in os.listdir(audio_dir):
                if filename.startswith(prefix) and filename.lower().endswith((".mp3", ".wav", ".m4a", ".mp4")):
                    rel_path = os.path.relpath(os.path.join(audio_dir, filename), AUDIO_DIR).replace("\\", "/")
                    return f"/audio/{rel_path}"
    
    for root, dirs, files in os.walk(AUDIO_DIR):
        for file in files:
            if file.lower().endswith((".mp3", ".wav", ".m4a", ".mp4")):
                if episode_number and file.startswith(f"ep_{episode_number}_"):
                    rel_path = os.path.relpath(os.path.join(root, file), AUDIO_DIR).replace("\\", "/")
                    return f"/audio/{rel_path}"
                if safe_title and safe_title in file:
                    rel_path = os.path.relpath(os.path.join(root, file), AUDIO_DIR).replace("\\", "/")
                    return f"/audio/{rel_path}"
    return None


def load_note_manifest(episode):
    note_prefix = build_note_prefix(episode)
    for path in (
        os.path.join(NOTES_DIR, f"{note_prefix}.json"),
        os.path.join(OUTPUT_DIR, f"{note_prefix}.json"),
    ):
        if not os.path.exists(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as handle:
                return path, json.load(handle)
        except Exception as exc:
            LOGGER.exception("Failed to load note manifest")
            return path, {}
    return None, {}


def build_note_modules(episode):
    manifest_path, manifest = load_note_manifest(episode)
    module_data = manifest.get("modules", {}) if isinstance(manifest, dict) else {}
    modules = []

    for item in NOTE_MODULES:
        module_info = module_data.get(item["key"], {})
        modules.append(
            {
                **item,
                "available": bool(module_info.get("available", False)),
                "status_text": module_info.get("status_text") or ("Generated" if module_info.get("available") else "Not generated"),
                "detail": module_info.get("detail", ""),
            }
        )

    return {
        "manifest_path": manifest_path,
        "manifest": manifest if isinstance(manifest, dict) else {},
        "modules": modules,
        "available_count": sum(1 for module in modules if module["available"]),
        "has_manifest": bool(manifest_path),
    }


def normalize_requested_modules(selected_modules, note_state):
    available_keys = {module["key"] for module in note_state["modules"] if module["available"]}
    if not selected_modules:
        return [module["key"] for module in note_state["modules"] if module["recommended"] and module["available"]]
    return [key for key in selected_modules if key in available_keys]


def build_note_preview_html(episode, manifest, selected_modules, back_url):
    modules = manifest.get("modules", {}) if isinstance(manifest, dict) else {}
    title = escape(episode.get("title", "Study Notes"))
    episode_number = escape(str(episode.get("number", "")))
    year = escape(str(episode.get("year", "")))
    episode_title_escaped = escape(episode.get("title", ""))
    selected_labels = " / ".join(escape(MODULE_LOOKUP[key]["label"]) for key in selected_modules if key in MODULE_LOOKUP)

    sections = []
    for key in selected_modules:
        module = modules.get(key, {})
        content = module.get("content")
        label = escape(MODULE_LOOKUP.get(key, {}).get("label", key))

        if key == "summary" and isinstance(content, dict):
            text_en = escape(content.get("text_en", content.get("text", "")))
            text_zh = escape(content.get("text_zh", ""))
            text = text_en + (f"<p class='helper'>{text_zh}</p>" if text_zh else "")
            sections.append(
                f"<section><h2>{label}</h2><div class='summary'>{text}</div></section>"
            )
        elif key == "transcript" and isinstance(content, dict):
            paragraphs = content.get("paragraphs_en", content.get("paragraphs", []))
            transcript_html = "".join(f"<p>{escape(paragraph)}</p>" for paragraph in paragraphs)
            sections.append(
                f"<section><h2>{label}</h2><div class='transcript'>{transcript_html}</div></section>"
            )
        elif key == "vocabulary" and isinstance(content, list):
            rows = "".join(
                "<tr><td>{}</td><td>{}<div class='helper'>{}</div></td><td>{}</td></tr>".format(
                    escape(item.get("term", "")),
                    escape(item.get("definition_en", item.get("definition", ""))),
                    escape(item.get("definition_zh", "")),
                    escape(item.get("example_en", "")),
                )
                for item in content
            ) or "<tr><td colspan='3'>No content</td></tr>"
            sections.append(
                "<section><h2>{}</h2><table><thead><tr><th>Word</th><th>Meaning</th><th>Example</th></tr></thead>"
                "<tbody>{}</tbody></table></section>".format(label, rows)
            )
        elif key == "expressions" and isinstance(content, list):
            rows = "".join(
                "<tr><td>{}</td><td>{}<div class='helper'>{}</div></td><td>{}</td></tr>".format(
                    escape(item.get("expression", "")),
                    escape(item.get("meaning_en", item.get("meaning", ""))),
                    escape(item.get("meaning_zh", "")),
                    escape(item.get("example_en", item.get("example", item.get("usage_en", item.get("usage", ""))))),
                )
                for item in content
            ) or "<tr><td colspan='3'>No content</td></tr>"
            sections.append(
                "<section><h2>{}</h2><table><thead><tr><th>Expression</th><th>Meaning</th><th>Example</th></tr></thead>"
                "<tbody>{}</tbody></table></section>".format(label, rows)
            )
        elif key == "cultural_notes" and isinstance(content, list):
            items = "".join(
                "<li><strong>{}</strong><p>{}</p><p class='helper'>{}</p></li>".format(
                    escape(item.get("title_en", item.get("title", ""))),
                    escape(item.get("text_en", item.get("text", ""))),
                    escape(item.get("text_zh", "")),
                )
                for item in content
            ) or "<li>No content</li>"
            sections.append(f"<section><h2>{label}</h2><ul class='notes-list'>{items}</ul></section>")
        elif key == "practice" and isinstance(content, list):
            items = "".join(
                "<li><strong>{}</strong><p>{}</p><p class='helper'>{}</p></li>".format(
                    escape(item.get("question_en", item.get("question", ""))),
                    escape(item.get("prompt_en", item.get("prompt", ""))),
                    escape(item.get("prompt_zh", "")),
                )
                for item in content
            ) or "<li>No content</li>"
            sections.append(f"<section><h2>{label}</h2><ul class='notes-list'>{items}</ul></section>")

    body = "".join(sections) or "<section><div class='summary'>No preview content available.</div></section>"
    back_link = escape(back_url)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title} - Study Notes Preview</title>
  <style>
    body {{ margin: 0; background: #f7faff; color: #172554; font-family: 'Noto Sans SC', sans-serif; }}
    .page {{ width: min(960px, calc(100% - 32px)); margin: 28px auto 40px; }}
    .card {{ background: #fff; border: 1px solid rgba(23,37,84,.08); border-radius: 30px; box-shadow: 0 22px 60px rgba(31,58,168,.10); padding: 28px; }}
    .back-btn {{ position: fixed; top: 24px; left: 24px; display: inline-flex; align-items: center; justify-content: center; width: 48px; height: 48px; border-radius: 50%; color: #3459f5; background: #fff; text-decoration: none; font-weight: 700; font-size: 20px; box-shadow: 0 8px 24px rgba(31,58,168,0.15); border: 1px solid rgba(23,37,84,.08); transition: background 0.2s ease, transform 0.2s ease, box-shadow 0.2s ease; z-index: 100; }}
    .back-btn:hover {{ background: #edf2ff; transform: translateX(-3px); box-shadow: 0 12px 32px rgba(31,58,168,0.2); }}
    h1, h2 {{ margin: 0; font-family: 'Space Grotesk', 'Noto Sans SC', sans-serif; }}
    h1 {{ font-size: clamp(30px, 5vw, 46px); line-height: 1.04; letter-spacing: -0.04em; }}
    h2 {{ margin-bottom: 14px; font-size: 24px; letter-spacing: -0.03em; }}
    .meta {{ margin: 14px 0 0; color: #64748b; line-height: 1.8; }}
    section {{ margin-top: 26px; }}
    .summary, .transcript {{ padding: 18px; border-radius: 20px; background: #f8fbff; border: 1px solid rgba(23,37,84,.06); }}
    .transcript p {{ margin: 0 0 14px; }}
    .helper {{ margin: 8px 0 0; color: #64748b; font-size: 14px; line-height: 1.7; }}
    table {{ width: 100%; border-collapse: collapse; overflow: hidden; border-radius: 18px; border: 1px solid rgba(23,37,84,.08); }}
    th, td {{ padding: 12px 14px; text-align: left; vertical-align: top; }}
    th {{ background: #e9efff; font-size: 13px; }}
    tr:nth-child(even) td {{ background: #fafcff; }}
    .notes-list {{ display: grid; gap: 14px; padding: 0; margin: 0; list-style: none; }}
    .notes-list li {{ padding: 18px; border-radius: 18px; background: #f8fbff; border: 1px solid rgba(23,37,84,.06); }}
    .notes-list p {{ margin: 6px 0 0; color: #475569; line-height: 1.75; }}
  </style>
</head>
<body>
  <a class="back-btn" href="{back_link}" title="Back to notes">&larr;</a>
  <div class="page">
    <div class="card">
      <h1>{title}</h1>
      <p class="meta">Episode: {episode_number} &middot; Year: {year}</p>
      {body}
    </div>
  </div>
</body>
</html>"""


def find_episode_by_title(title):
    for episode in load_local_episodes():
        if episode.get("title") == title:
            return episode
    return None


def build_year_index(episodes):
    episodes_by_year = {}
    for episode in episodes:
        year = episode.get("year", "2022")
        episodes_by_year.setdefault(year, []).append(episode)
    return episodes_by_year


def filter_episodes(episodes, search_query="", selected_year="all", selected_topic=""):
    query = search_query.strip().lower()
    if query:
        filtered = [episode for episode in episodes if query in episode.get("title", "").lower()]
    else:
        filtered = list(episodes)

    if selected_topic:
        filtered = [
            episode
            for episode in filtered
            if selected_topic in score_episode_topics(episode.get("title", "")).keys()
        ]

    if selected_year != "all":
        filtered = [episode for episode in filtered if episode.get("year") == selected_year]

    return filtered


def build_sorted_years(episodes, filtered_episodes, has_query):
    sorted_years = sorted(build_year_index(episodes).keys(), reverse=True)
    if not has_query:
        return sorted_years

    result_years = {episode.get("year", "2022") for episode in filtered_episodes}
    return [year for year in sorted_years if year in result_years]


def build_page_range(page, total_pages):
    if total_pages <= 1:
        return []

    page_range = []
    window_start = max(1, page - 2)
    window_end = min(total_pages + 1, page + 3)

    if window_start > 1:
        page_range.append(1)
        if window_start > 2:
            page_range.append("...")

    for current in range(window_start, window_end):
        page_range.append(current)

    if window_end <= total_pages:
        if window_end < total_pages:
            page_range.append("...")
        page_range.append(total_pages)

    return page_range


def paginate_items(items, page, per_page):
    total_items = len(items)
    total_pages = max(1, (total_items + per_page - 1) // per_page)
    page = min(max(page, 1), total_pages)
    start = (page - 1) * per_page
    end = start + per_page
    return items[start:end], page, total_pages


def enrich_episodes_with_assets(episodes):
    enriched = []
    for episode in episodes:
        enriched_episode = dict(episode)
        enriched_episode["cover_image"] = find_cover_image(enriched_episode)
        enriched.append(enriched_episode)
    return enriched


def build_empty_index_context(selected_year, page, search_query, selected_topic=""):
    return {
        "episodes": [],
        "episodes_by_year": {},
        "sorted_years": [],
        "selected_year": selected_year,
        "selected_topic": selected_topic,
        "selected_topic_meta": get_topic_by_key(selected_topic) if selected_topic else None,
        "error": None,
        "page": page,
        "total_pages": 1,
        "page_range": [],
        "search_query": search_query,
        "trending_tags": [],
    }


def build_index_context(selected_year, page, search_query, selected_topic=""):
    context = build_empty_index_context(selected_year, page, search_query, selected_topic)

    all_episodes = load_local_episodes()
    has_query = bool(search_query.strip()) or bool(selected_topic)

    if selected_topic and not context["selected_topic_meta"]:
        context["error"] = "Selected topic does not exist. Please choose a valid trending topic."
        context.update(
            episodes=[],
            episodes_by_year=build_year_index(all_episodes),
            sorted_years=build_sorted_years(all_episodes, all_episodes, False),
        )
        return context

    filtered_before_year = filter_episodes(
        all_episodes,
        search_query=search_query,
        selected_topic=selected_topic,
    )

    if has_query and not filtered_before_year:
        if selected_topic and context["selected_topic_meta"]:
            context["error"] = f"No episodes matched topic '{context["selected_topic_meta"]["label"]}'."
        else:
            context["error"] = f"No episodes matched '{search_query}'."

    filtered_episodes = filter_episodes(
        all_episodes,
        search_query=search_query,
        selected_year=selected_year,
        selected_topic=selected_topic,
    )
    paginated_episodes, current_page, total_pages = paginate_items(filtered_episodes, page, PER_PAGE)

    context.update(
        episodes=enrich_episodes_with_assets(paginated_episodes),
        episodes_by_year=build_year_index(all_episodes),
        sorted_years=build_sorted_years(all_episodes, filtered_before_year, has_query),
        page=current_page,
        total_pages=total_pages,
        page_range=build_page_range(current_page, total_pages),
    )

    try:
        context["trending_tags"] = generate_trending_tags(limit=8)
    except Exception as exc:
        LOGGER.exception("Failed to generate trending tags")

    return context



def get_client_ip():
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.remote_addr or "unknown"


def should_rate_limit(path):
    return any(path == prefix or path.startswith(prefix) for prefix in RATE_LIMIT_PATH_PREFIXES)


def enforce_rate_limit(path):
    if not should_rate_limit(path):
        return False

    now = time.time()
    client_ip = get_client_ip()
    key = (client_ip, path)

    bucket = RATE_LIMIT_BUCKETS.get(key, [])
    window_start = now - RATE_LIMIT_WINDOW_SECONDS
    bucket = [ts for ts in bucket if ts >= window_start]

    if len(bucket) >= RATE_LIMIT_MAX_REQUESTS:
        RATE_LIMIT_BUCKETS[key] = bucket
        return True

    bucket.append(now)
    RATE_LIMIT_BUCKETS[key] = bucket
    return False


initialize_cache()


@app.before_request
def start_request_timer():
    g.request_start = time.perf_counter()

    if enforce_rate_limit(request.path):
        LOGGER.warning("Rate limit exceeded for %s %s", get_client_ip(), request.path)
        return Response("Too Many Requests", status=429, mimetype="text/plain")


@app.after_request
def add_cache_control(response):
    if request.path.startswith("/covers/") or request.path.startswith("/transcripts/") or request.path.startswith("/notes-files/"):
        response.headers["Cache-Control"] = "public, max-age=86400"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = SECURITY_CSP


    started = getattr(g, "request_start", None)
    duration_ms = 0.0
    if started is not None:
        duration_ms = (time.perf_counter() - started) * 1000
    LOGGER.info(
        "%s %s -> %s (%.2f ms)",
        request.method,
        request.path,
        response.status_code,
        duration_ms,
    )
    return response

@app.route("/covers/<path:filename>")
def serve_cover(filename):
    return send_from_directory(COVERS_DIR, filename)


@app.route("/transcripts/<path:filename>")
def serve_transcript(filename):
    return send_from_directory(TRANSCRIPTS_DIR, filename)


@app.route("/audio/<path:filename>")
def serve_audio(filename):
    return send_from_directory(AUDIO_DIR, filename)


@app.route("/downloads/<path:filename>")
def serve_download_legacy(filename):
    return send_from_directory(TRANSCRIPTS_DIR, filename)


@app.route("/notes-files/<path:filename>")
def serve_note_file(filename):
    return send_from_directory(NOTES_DIR, filename)


@app.route("/healthz")
def healthz():
    return Response("ok", mimetype="text/plain"), 200

@app.route("/", methods=["GET", "POST"])
def index():
    selected_year = request.args.get("year", "all")
    page = request.args.get("page", 1, type=int)
    search_query = request.args.get("q", "")
    selected_topic = request.args.get("topic", "")

    if request.method == "POST":
        search_query = request.form.get("episode_title", "")
        return redirect(url_for("index", q=search_query, year=selected_year, page=1))

    try:
        context = build_index_context(selected_year, page, search_query, selected_topic)
    except Exception as exc:
        LOGGER.exception("Failed to build index context")
        context = build_empty_index_context(selected_year, 1, search_query, selected_topic)
        context["error"] = f"Failed to load episodes: {exc}"

    return render_template("index.html", **context)


ERROR_EPISODE_NOT_FOUND = "Episode not found or cache not updated"
ERROR_NOTES_PREVIEW_UNAVAILABLE = "No generated notes available for preview"
ERROR_NOTES_DOWNLOAD_UNAVAILABLE = "No generated notes available for download"
ERROR_NOTES_MODULE_REQUIRED = "Select at least one generated module"


def render_index_error(message):
    return render_template("index.html", error=message)


def find_episode_or_index_error(title):
    episode = find_episode_by_title(title)
    if not episode:
        return None, render_index_error(ERROR_EPISODE_NOT_FOUND)
    return episode, None


def resolve_notes_request_state(title):
    episode, error_response = find_episode_or_index_error(title)
    if error_response is not None:
        return None, None, None, error_response

    note_state = build_note_modules(episode)
    selected_modules = normalize_requested_modules(request.args.getlist("module"), note_state)
    return episode, note_state, selected_modules, None


@app.route("/episode/<title>")
def episode_detail(title):
    try:
        episode, error_response = find_episode_or_index_error(title)
        if error_response is not None:
            return error_response

        record_analytics(title)
        back_url = request.args.get("back") or url_for("index")
        detail_error = request.args.get("error", "")

        _, manifest = load_note_manifest(episode)
        summary_content = manifest.get("modules", {}).get("summary", {}).get("content", {})
        summary_text = summary_content.get("text_zh", "") or summary_content.get("text_en", "")

        modules = manifest.get("modules", {})
        vocab_count = len(modules.get("vocabulary", {}).get("content", []))
        expr_count = len(modules.get("expressions", {}).get("content", []))
        has_notes = manifest.get("modules", {}).get("summary", {}).get("available", False)

        return render_template(
            "episode_detail.html",
            episode=episode,
            pdf_link=find_local_pdf_link(title),
            audio_link=find_local_audio_link(episode),
            cover_image=find_cover_image(episode),
            back_url=back_url,
            notes_url=url_for("notes_center", title=title, back=back_url),
            error=detail_error,
            summary_text=summary_text,
            vocab_count=vocab_count,
            expr_count=expr_count,
            has_notes=has_notes,
            episode_date=format_episode_date(episode.get("number", "")),
        )
    except Exception as exc:
        LOGGER.exception("Failed to load episode detail", extra={"title": title})
        return render_index_error(f"Failed to load episode detail: {exc}")


@app.route("/download_pdf")
def download_pdf_file():
    url = request.args.get("url")
    title = request.args.get("title")

    if not url or not title:
        return render_index_error("Missing download parameters")

    if not is_allowed_download_url(url):
        return render_index_error("Download URL is not allowed")

    try:
        safe_title = sanitize_title(title)
        pdf_path = os.path.join(BASE_DIR, f"{safe_title}.pdf")
        downloaded_path = download_pdf(url, pdf_path)

        if downloaded_path and os.path.exists(downloaded_path):
            return send_file(downloaded_path, as_attachment=True)
        return render_index_error("PDF download failed")
    except Exception as exc:
        LOGGER.exception("Download failed", extra={"url": url, "title": title})
        return render_index_error(f"Download failed: {exc}")


@app.route("/notes/<title>")
def notes_center(title):
    episode, note_state, selected_modules, error_response = resolve_notes_request_state(title)
    if error_response is not None:
        return error_response

    back_url = request.args.get("back") or url_for("episode_detail", title=title)
    error = request.args.get("error", "")

    return render_template(
        "notes_center.html",
        episode=episode,
        back_url=back_url,
        modules=note_state["modules"],
        has_manifest=note_state["has_manifest"],
        available_count=note_state["available_count"],
        selected_modules=selected_modules,
        error=error,
    )


@app.route("/notes/<title>/preview")
def notes_preview(title):
    episode, note_state, selected_modules, error_response = resolve_notes_request_state(title)
    if error_response is not None:
        return error_response

    if not note_state["has_manifest"]:
        return redirect(url_for("notes_center", title=title, error=ERROR_NOTES_PREVIEW_UNAVAILABLE))

    if not selected_modules:
        return redirect(url_for("notes_center", title=title, error=ERROR_NOTES_MODULE_REQUIRED))

    back_url = url_for("notes_center", title=title, **{"module": selected_modules})
    html = build_note_preview_html(episode, note_state["manifest"], selected_modules, back_url)
    return Response(html, mimetype="text/html; charset=utf-8")


@app.route("/notes/<title>/download")
def notes_download(title):
    episode, note_state, selected_modules, error_response = resolve_notes_request_state(title)
    if error_response is not None:
        return error_response

    if not note_state["has_manifest"]:
        return redirect(url_for("notes_center", title=title, error=ERROR_NOTES_DOWNLOAD_UNAVAILABLE))

    if not selected_modules:
        return redirect(url_for("notes_center", title=title, error=ERROR_NOTES_MODULE_REQUIRED))

    back_url = url_for("notes_center", title=title, **{"module": selected_modules})
    html = build_note_preview_html(episode, note_state["manifest"], selected_modules, back_url)
    selected_suffix = "_".join(selected_modules)
    filename = f"{build_note_prefix(episode)}_{selected_suffix}.html"
    return Response(
        html,
        mimetype="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.route("/generate_notes")
def generate_notes():
    title = request.args.get("title")
    back_url = request.args.get("back") or url_for("index")

    if not title:
        return render_index_error("Missing episode title")

    return redirect(url_for("notes_center", title=title, back=back_url))


@app.route("/result")
def result():
    path = request.args.get("path")
    safe_path = resolve_safe_result_path(path)
    if safe_path and os.path.exists(safe_path):
        return send_file(safe_path)
    return render_index_error("Generation failed, please retry")


if __name__ == "__main__":
    app.run(debug=APP_DEBUG, host=APP_HOST, port=APP_PORT)


