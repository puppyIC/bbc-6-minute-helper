import os
import json
import re
import shutil       
from datetime import datetime

# 缓存目录配置
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(BASE_DIR, "cache")
DATA_DIR = os.path.join(BASE_DIR, "data")
EPISODES_DIR = os.path.join(DATA_DIR, "episodes")
TRANSCRIPTS_DIR = os.path.join(DATA_DIR, "transcripts")
NOTES_DIR = os.path.join(DATA_DIR, "notes")
NOTES_ENRICHMENTS_DIR = os.path.join(DATA_DIR, "notes_enrichments")
COVERS_DIR = os.path.join(DATA_DIR, "covers")
AUDIO_DIR = os.path.join(DATA_DIR, "audio")

DOWNLOADS_DIR = TRANSCRIPTS_DIR
OUTPUT_DIR = DATA_DIR


def build_safe_filename(value):
    allowed_chars = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")
    normalized = []
    for char in (value or "unknown").replace(" ", "_"):
        if char in allowed_chars:
            normalized.append(char)
        elif char in {"'", '"', "?", "!", "/", "\\", ":", ";", ",", ".", "&", "(", ")"}:
            continue
        else:
            normalized.append("_")

    safe_value = "".join(normalized).strip("_")
    while "__" in safe_value:
        safe_value = safe_value.replace("__", "_")
    return safe_value or "unknown"

TOPIC_RULES = [
    {
        "key": "climate",
        "label": "Climate",
        "query": "climate change",
        "queries": ["climate change", "climate"],
        "keywords": {
            "climate": 3.0,
            "carbon": 2.0,
            "environment": 2.0,
            "pollution": 2.0,
            "recycling": 1.5,
            "green": 1.2,
            "sustainable": 1.8,
            "sustainability": 1.8,
            "weather": 1.3,
            "wildlife": 1.4,
            "nature": 1.2,
            "planet": 1.5,
            "plastic": 1.6,
            "water": 1.0,
        },
    },
    {
        "key": "food",
        "label": "Food",
        "query": "food",
        "queries": ["food", "cooking", "diet"],
        "keywords": {
            "food": 3.0,
            "eat": 1.5,
            "eating": 1.5,
            "diet": 2.0,
            "meal": 1.6,
            "meat": 1.6,
            "vegan": 2.0,
            "vegetarian": 2.0,
            "recipe": 1.8,
            "flavour": 1.8,
            "snack": 1.7,
            "garlic": 1.7,
            "apple": 1.4,
            "crisp": 1.7,
            "dumpling": 1.8,
            "noodle": 1.8,
            "pepper": 1.8,
            "cook": 1.8,
            "cooking": 2.2,
        },
    },
    {
        "key": "health",
        "label": "Health",
        "query": "health",
        "queries": ["health", "healthy", "mental health"],
        "keywords": {
            "health": 3.0,
            "healthy": 2.4,
            "sleep": 2.0,
            "doctor": 2.0,
            "disease": 2.0,
            "vaccine": 2.0,
            "immune": 1.8,
            "brain": 1.6,
            "mental": 2.0,
            "anxious": 1.8,
            "loneliness": 1.8,
            "happiness": 1.6,
            "age": 1.1,
            "hearing": 1.6,
            "dyslexia": 1.8,
            "exercise": 1.8,
            "sport": 1.4,
        },
    },
    {
        "key": "technology",
        "label": "Technology",
        "query": "AI",
        "queries": ["AI", "technology", "digital"],
        "keywords": {
            "ai": 3.0,
            "artificial": 2.5,
            "technology": 3.0,
            "digital": 2.0,
            "robot": 2.2,
            "robots": 2.2,
            "internet": 2.0,
            "online": 1.6,
            "social media": 2.5,
            "smartphone": 2.0,
            "screen": 1.5,
            "nft": 1.8,
            "bitcoin": 1.8,
            "algorithm": 1.8,
            "translation": 1.4,
            "web": 1.6,
        },
    },
    {
        "key": "work",
        "label": "Work",
        "query": "work",
        "queries": ["work", "business", "jobs"],
        "keywords": {
            "work": 3.0,
            "working": 2.4,
            "business": 2.5,
            "money": 2.0,
            "career": 2.0,
            "job": 2.0,
            "jobs": 2.0,
            "office": 1.6,
            "boss": 1.4,
            "consumer": 1.6,
            "budget": 1.8,
            "billionaire": 1.8,
            "politics": 1.4,
            "citizen": 1.2,
        },
    },
    {
        "key": "culture",
        "label": "Language",
        "query": "language",
        "queries": ["language", "culture", "english"],
        "keywords": {
            "culture": 3.0,
            "language": 2.4,
            "english": 2.0,
            "museum": 2.0,
            "history": 1.8,
            "tradition": 1.8,
            "traditions": 1.8,
            "custom": 1.6,
            "art": 1.6,
            "music": 2.0,
            "song": 1.5,
            "theatre": 1.8,
            "library": 1.8,
            "agatha": 2.0,
            "christie": 2.0,
        },
    },
    {
        "key": "society",
        "label": "Friendship",
        "query": "friend",
        "queries": ["friend", "friendship", "family", "relationships"],
        "keywords": {
            "friend": 2.4,
            "friends": 2.4,
            "friendship": 2.6,
            "family": 2.2,
            "mum": 1.8,
            "parent": 1.8,
            "parents": 1.8,
            "sister": 1.9,
            "sisters": 1.9,
            "brother": 1.9,
            "brothers": 1.9,
            "relationship": 2.1,
            "relationships": 2.1,
            "jealous": 1.5,
            "politeness": 1.4,
        },
    },
]

def ensure_directories():
    dirs = [
        CACHE_DIR,
        DATA_DIR,
        EPISODES_DIR,
        os.path.join(CACHE_DIR, "analytics"),
        DOWNLOADS_DIR,
        NOTES_DIR,
        NOTES_ENRICHMENTS_DIR,
        COVERS_DIR,
    ]
    for directory in dirs:
        os.makedirs(directory, exist_ok=True)

def save_episode_to_local(pdf_path, episode_info, file_type='pdf', ext=None):
    """将节目保存到本地存储"""
    year = episode_info.get("year", "2023")
    month = "01"
    
    episode_number = episode_info.get("number", "")
    if episode_number and len(episode_number) == 6:
        try:
            year_prefix = episode_number[:2]
            year = "20" + year_prefix
        except:
            pass
    if episode_number and len(episode_number) >= 4:
        month = episode_number[2:4]
    
    if file_type == 'audio':
        base_dir = AUDIO_DIR
        if ext is None:
            ext = '.mp3'
    else:
        base_dir = DOWNLOADS_DIR
        if ext is None:
            ext = '.pdf'
    
    year_dir = os.path.join(base_dir, year)
    month_dir = os.path.join(year_dir, month)
    os.makedirs(month_dir, exist_ok=True)
    
    safe_title = build_safe_filename(episode_info.get("title", "unknown"))
    target_filename = f"ep_{episode_number}_{safe_title}{ext}"
    target_path = os.path.join(month_dir, target_filename)
    
    try:
        shutil.copy(pdf_path, target_path)
        print(f"节目已保存到本地: {target_path}")
        return target_path
    except Exception as e:
        print(f"保存节目失败: {str(e)}")
        return pdf_path

def save_cover_image(cover_url, episode_info):
    """保存封面图片到本地"""
    from bbc_download import download_cover_image
    
    # 生成安全的文件名
    episode_number = episode_info.get("number", "")
    safe_title = build_safe_filename(episode_info.get("title", "unknown"))
    
    # 从URL获取文件扩展名
    import os
    ext = os.path.splitext(cover_url)[1] if cover_url else '.jpg'
    if not ext:
        ext = '.jpg'
    
    # 生成文件名
    if episode_number:
        cover_filename = f"ep_{episode_number}_{safe_title}{ext}"
    else:
        cover_filename = f"cover_{safe_title}{ext}"
    
    # 创建保存路径
    cover_path = os.path.join(COVERS_DIR, cover_filename)
    
    # 检查文件是否已存在
    if os.path.exists(cover_path):
        print(f"封面图片已存在: {cover_path}")
        return cover_path
    
    # 下载封面图片
    try:
        saved_path = download_cover_image(cover_url, cover_path)
        print(f"封面图片已保存到: {saved_path}")
        return saved_path
    except Exception as e:
        print(f"保存封面图片失败: {str(e)}")
        return None

# 检查本地存储
def check_local_storage(episode_title):
    """检查节目是否已在本地存储"""
    safe_title = build_safe_filename(episode_title)
    
    for root, dirs, files in os.walk(DOWNLOADS_DIR):
        for file in files:
            if file.endswith('.pdf'):
                normalized_file = file
                while "__" in normalized_file:
                    normalized_file = normalized_file.replace("__", "_")
                if safe_title in normalized_file:
                    return os.path.join(root, file)
    return None

# 记录访问统计
def record_analytics(episode_title):
    """记录节目访问统计"""
    analytics_file = os.path.join(CACHE_DIR, "analytics", "access.json")
    
    # 读取现有统计
    analytics = {}
    if os.path.exists(analytics_file):
        try:
            with open(analytics_file, 'r', encoding='utf-8') as f:
                analytics = json.load(f)
        except Exception as e:
            print(f"读取统计失败: {str(e)}")
    
    # 更新统计
    if episode_title not in analytics:
        analytics[episode_title] = {
            "count": 0,
            "last_access": ""
        }
    
    analytics[episode_title]["count"] += 1
    analytics[episode_title]["last_access"] = datetime.now().isoformat()
    
    # 保存统计
    try:
        with open(analytics_file, 'w', encoding='utf-8') as f:
            json.dump(analytics, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"保存统计失败: {str(e)}")

# 获取热门节目
def get_popular_episodes(limit=10):
    """获取热门节目"""
    analytics_file = os.path.join(CACHE_DIR, "analytics", "access.json")
    
    if not os.path.exists(analytics_file):
        return []
    
    try:
        with open(analytics_file, 'r', encoding='utf-8') as f:
            analytics = json.load(f)
    except Exception as e:
        print(f"读取统计失败: {str(e)}")
        return []
    
    # 按访问次数排序
    sorted_episodes = sorted(analytics.items(), key=lambda x: x[1]["count"], reverse=True)
    return [episode[0] for episode in sorted_episodes[:limit]]

# 生成热门标签
def generate_trending_tags(limit=10):
    """生成热门主题标签"""
    from collections import Counter

    from bbc_download import load_local_episodes
    episodes = load_local_episodes()

    analytics_file = os.path.join(CACHE_DIR, "analytics", "access.json")
    analytics = {}
    if os.path.exists(analytics_file):
        try:
            with open(analytics_file, 'r', encoding='utf-8') as f:
                analytics = json.load(f)
        except Exception as e:
            print(f"读取统计失败: {str(e)}")

    topic_scores = Counter()

    for episode in episodes:
        episode_topic_scores = score_episode_topics(episode.get("title", ""))

        if not episode_topic_scores:
            continue

        analytics_boost = analytics.get(episode.get("title", ""), {}).get("count", 0) * 0.5
        top_topics = sorted(
            episode_topic_scores.items(),
            key=lambda item: item[1],
            reverse=True,
        )[:2]

        for topic_key, score in top_topics:
            topic_scores[topic_key] += score + analytics_boost

    if not topic_scores:
        fallback_keys = ["climate", "food", "health", "technology", "culture"][:limit]
        topic_map = {topic["key"]: topic for topic in TOPIC_RULES}
        return [topic_map[key] for key in fallback_keys if key in topic_map]

    sorted_keys = [topic_key for topic_key, _ in topic_scores.most_common(limit)]
    topic_map = {topic["key"]: topic for topic in TOPIC_RULES}
    return [topic_map[key] for key in sorted_keys if key in topic_map]


def get_topic_by_key(topic_key):
    for topic in TOPIC_RULES:
        if topic["key"] == topic_key:
            return topic
    return None


def score_episode_topics(title):
    normalized_title = f" {re.sub(r'[^a-z0-9]+', ' ', title.lower())} "
    episode_topic_scores = {}

    for topic in TOPIC_RULES:
        score = 0
        for keyword, weight in topic["keywords"].items():
            normalized_keyword = f" {re.sub(r'[^a-z0-9]+', ' ', keyword.lower()).strip()} "
            if normalized_keyword.strip() and normalized_keyword in normalized_title:
                score += weight
        if score > 0:
            episode_topic_scores[topic["key"]] = score

    return episode_topic_scores

# 初始化
def initialize_cache():
    ensure_directories()
    if not os.path.exists(os.path.join(EPISODES_DIR, "episodes_cache.json")):
        print("本地节目列表缓存不存在，请手动执行更新脚本")

# 测试
if __name__ == "__main__":
    initialize_cache()
    print("缓存系统初始化完成")

