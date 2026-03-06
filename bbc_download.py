import os
import re
import requests
import json
import time
import concurrent.futures
from bs4 import BeautifulSoup

from cache_manager import EPISODES_DIR, AUDIO_DIR

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_FILE = os.path.join(EPISODES_DIR, "episodes_cache.json")
CACHE_TTL = 24 * 60 * 60
MIN_EPISODE_RATIO = 0.9


def load_episode_cache():
    if not os.path.exists(CACHE_FILE):
        return {"timestamp": 0, "episodes": []}

    try:
        with open(CACHE_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, dict):
            data.setdefault("timestamp", 0)
            data.setdefault("episodes", [])
            return data
    except Exception as e:
        print(f"读取缓存失败: {str(e)}")

    return {"timestamp": 0, "episodes": []}


def load_local_episodes():
    return load_episode_cache().get("episodes", [])


def merge_episode_lists(cached_episodes, fetched_episodes):
    merged = {}

    for episode in cached_episodes:
        key = episode.get("number") or episode.get("url") or episode.get("title")
        if key:
            merged[key] = dict(episode)

    for episode in fetched_episodes:
        key = episode.get("number") or episode.get("url") or episode.get("title")
        if not key:
            continue
        merged[key] = dict(episode)

    return sorted(
        merged.values(),
        key=lambda episode: episode.get("number", ""),
        reverse=True,
    )


def should_update_cache(cached_episodes, fetched_episodes):
    if not fetched_episodes:
        print("抓取结果为空，保留现有缓存")
        return False

    if not cached_episodes:
        return True

    minimum_expected = max(1, int(len(cached_episodes) * MIN_EPISODE_RATIO))
    if len(fetched_episodes) < minimum_expected:
        print(
            f"抓取结果数量异常（新抓取 {len(fetched_episodes)}，现有缓存 {len(cached_episodes)}），保留现有缓存"
        )
        return False

    return True

def fetch_remote_episodes():
    cache_data = load_episode_cache()
    cached_episodes = cache_data.get("episodes", [])

    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    }
    
    episodes = []
    
    year_urls = [
        "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english_2026",
        "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english_2025",
        "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english_2024",
        "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english_2023",
        "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english_2022",
        "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english_2021",
        "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english_2020",
        "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english_2019",
        "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english_2018",
        "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english_2017",
        "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english_2016",
        "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english_2015",
        "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english",
    ]
    
    for year_url in year_urls:
        try:
            response = requests.get(year_url, headers=headers, timeout=30)
            if response.status_code != 200:
                continue
                
            soup = BeautifulSoup(response.text, 'html.parser')
            
            links = soup.find_all('a', href=True)
            for link in links:
                href = link.get('href', '')
                text = link.get_text(strip=True)
                
                if '6-minute-english' in href and 'ep-' in href:
                    if text and text not in [ep['title'] for ep in episodes]:
                        full_url = href if href.startswith('http') else f"https://www.bbc.co.uk{href}"
                        # 提取期号
                        episode_number = ""
                        url_match = re.search(r'/ep-(\d+)', href)
                        if url_match:
                            episode_number = url_match.group(1)
                        # 提取年份
                        year = "2022"  # 默认年份
                        
                        # 1. 从期号中提取年份（如果期号格式是 YYMMDD）- 优先级最高
                        if episode_number and len(episode_number) == 6:
                            try:
                                year_prefix = episode_number[:2]
                                # 转换为完整年份（2000-2099年）
                                year = "20" + year_prefix
                            except:
                                pass
                        # 2. 从 URL 中提取年份
                        elif re.search(r'6-minute-english_(\d{4})', href):
                            year_match = re.search(r'6-minute-english_(\d{4})', href)
                            if year_match:
                                year = year_match.group(1)
                        # 3. 从 year_url 中提取年份
                        elif '_' in year_url:
                            year_match = re.search(r'_(\d{4})$', year_url)
                            if year_match:
                                year = year_match.group(1)
                        episodes.append({
                            'title': text,
                            'url': full_url,
                            'number': episode_number,
                            'year': year
                        })
                        
        except Exception as e:
            print(f"获取 {year_url} 失败: {str(e)}")
            continue
    
    if not should_update_cache(cached_episodes, episodes):
        return cached_episodes

    merged_episodes = merge_episode_lists(cached_episodes, episodes)

    # 保存缓存
    try:
        with open(CACHE_FILE, 'w', encoding='utf-8') as f:
            json.dump({
                'timestamp': time.time(),
                'episodes': merged_episodes
            }, f, ensure_ascii=False)
        print(f"节目列表已缓存到 {CACHE_FILE}")
    except Exception as e:
        print(f"保存缓存失败: {str(e)}")
    
    return merged_episodes


def refresh_episode_cache(force=False):
    cache_data = load_episode_cache()
    cached_episodes = cache_data.get("episodes", [])
    if not force and cached_episodes and time.time() - cache_data.get('timestamp', 0) < CACHE_TTL:
        print("节目列表缓存仍有效，跳过远程更新")
        return cached_episodes

    return fetch_remote_episodes()


def fetch_all_episodes():
    episodes = load_local_episodes()
    if episodes:
        print("使用本地节目列表")
    else:
        print("本地节目列表为空")
    return episodes


def get_pdf_link(episode_url):
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    }
    
    try:
        response = requests.get(episode_url, headers=headers, timeout=30)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        transcript_link = None
        worksheet_link = None
        other_pdf_link = None
        
        # 提取期号用于匹配旧格式PDF链接
        episode_number = ""
        url_match = re.search(r'/ep-(\d+)', episode_url)
        if url_match:
            episode_number = url_match.group(1)
        
        for link in soup.find_all('a', href=True):
            href = link.get('href', '')
            
            if href.startswith('//'):
                href = 'https:' + href
            elif href.startswith('/'):
                href = f"https://www.bbc.co.uk{href}"
            
            href_lower = href.lower()
            
            if '.pdf' in href_lower:
                # 优先选择transcript PDF
                if 'transcript' in href_lower:
                    transcript_link = href
                    break  # 找到transcript就直接返回
                # 其次选择不包含worksheet的PDF（旧格式）
                elif 'worksheet' not in href_lower:
                    # 检查是否包含期号（旧格式链接特征）
                    if episode_number and episode_number in href:
                        other_pdf_link = href
                    # 或者包含6min路径
                    elif '6min' in href_lower:
                        other_pdf_link = href
                # 最后记录worksheet链接（作为备选）
                elif 'worksheet' in href_lower:
                    worksheet_link = href
        
        # 优先级：transcript > 其他PDF > worksheet
        if transcript_link:
            print(f"找到 Transcript PDF: {transcript_link}")
            return transcript_link
        elif other_pdf_link:
            print(f"找到 PDF: {other_pdf_link}")
            return other_pdf_link
        elif worksheet_link:
            print(f"找到 Worksheet PDF: {worksheet_link}")
            return worksheet_link
        
        print("未找到 PDF")
        return None
        
    except Exception as e:
        print(f"获取PDF链接失败: {str(e)}")
        return None

def get_cover_image(episode_url):
    """获取节目封面图片"""
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    }
    
    try:
        response = requests.get(episode_url, headers=headers, timeout=30)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # 查找封面图片
        cover_image = None
        
        # 尝试多种方式查找封面图片
        # 1. 查找meta标签中的og:image
        meta_og_image = soup.find('meta', property='og:image')
        if meta_og_image:
            cover_image = meta_og_image.get('content', '')
        
        # 2. 查找图片标签
        if not cover_image:
            # 查找带有特定类名的图片
            image_tags = soup.find_all('img')
            for img in image_tags:
                src = img.get('src', '')
                # 优先选择较大的图片
                if src and ('https://ichef.bbci.co.uk' in src or 'bbc.co.uk' in src):
                    cover_image = src
                    break
        
        # 处理相对路径
        if cover_image and not cover_image.startswith('http'):
            if cover_image.startswith('//'):
                cover_image = 'https:' + cover_image
            elif cover_image.startswith('/'):
                cover_image = f"https://www.bbc.co.uk{cover_image}"
        
        if cover_image:
            print(f"找到封面图片: {cover_image}")
            return cover_image
        else:
            print("未找到封面图片")
            return None
            
    except Exception as e:
        print(f"获取封面图片失败: {str(e)}")
        return None

def download_cover_image(url, save_path):
    """下载封面图片"""
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    }
    
    try:
        response = requests.get(url, headers=headers, timeout=60)
        response.raise_for_status()
        
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        
        with open(save_path, 'wb') as f:
            f.write(response.content)
        
        print(f"封面图片下载成功: {save_path}")
        return save_path
        
    except Exception as e:
        print(f"封面图片下载失败: {str(e)}")
        return None

def download_cover_with_retry(episode):
    """带重试机制的封面下载"""
    max_retries = 3
    retry_delay = 2
    
    from cache_manager import COVERS_DIR, build_safe_filename
    
    episode_number = episode.get("number", "")
    safe_title = build_safe_filename(episode.get("title", "unknown"))
    
    if episode_number:
        cover_pattern = f"ep_{episode_number}_{safe_title}"
    else:
        cover_pattern = f"cover_{safe_title}"
    
    import glob
    existing_covers = glob.glob(os.path.join(COVERS_DIR, f"{cover_pattern}.*"))
    if existing_covers:
        print(f"封面图片已存在: {existing_covers[0]}")
        return True, episode['title']
    
    for attempt in range(max_retries):
        try:
            cover_url = get_cover_image(episode['url'])
            
            if cover_url:
                from cache_manager import save_cover_image
                saved_path = save_cover_image(cover_url, episode)
                if saved_path:
                    return True, episode['title']
        except Exception as e:
            print(f"下载封面失败 (尝试 {attempt+1}/{max_retries}): {str(e)}")
            time.sleep(retry_delay)
    
    return False, episode['title']

def batch_download_covers():
    """批量下载所有节目的封面图片"""
    print("开始批量下载封面图片...")
    
    # 获取所有节目
    episodes = fetch_all_episodes()
    print(f"共有 {len(episodes)} 个节目需要下载封面")
    
    # 统计信息
    success_count = 0
    fail_count = 0
    
    # 使用线程池并行下载
    max_workers = min(5, os.cpu_count() * 2)
    print(f"使用 {max_workers} 个线程并行下载")
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        # 提交所有下载任务
        future_to_episode = {executor.submit(download_cover_with_retry, episode): episode for episode in episodes}
        
        # 处理结果
        for i, future in enumerate(concurrent.futures.as_completed(future_to_episode)):
            episode = future_to_episode[future]
            try:
                success, title = future.result()
                if success:
                    success_count += 1
                else:
                    fail_count += 1
                print(f"处理节目 {i+1}/{len(episodes)}: {title} {'成功' if success else '失败'}")
            except Exception as e:
                print(f"处理节目失败: {str(e)}")
                fail_count += 1
    
    print(f"\n批量下载完成:")
    print(f"成功: {success_count}")
    print(f"失败: {fail_count}")
    print(f"总节目数: {len(episodes)}")
    
    return success_count, fail_count

def download_pdf_with_retry(episode):
    """带重试机制的PDF下载"""
    max_retries = 3
    retry_delay = 2
    
    episode_number = episode.get('number', '')
    from cache_manager import DOWNLOADS_DIR, build_safe_filename
    safe_title = build_safe_filename(episode['title'])
    
    year = episode.get("year", "2023")
    month = "01"
    
    if episode_number and len(episode_number) == 6:
        try:
            year_prefix = episode_number[:2]
            year = "20" + year_prefix
        except:
            pass
    if episode_number and len(episode_number) >= 4:
        month = episode_number[2:4]
    
    pdf_pattern = f"ep_{episode_number}_{safe_title}.pdf"
    pdf_dir = os.path.join(DOWNLOADS_DIR, year, month)
    import glob
    existing_pdfs = glob.glob(os.path.join(pdf_dir, pdf_pattern))
    if existing_pdfs:
        print(f"PDF文件已存在: {existing_pdfs[0]}")
        return 'skip', episode['title']
    
    for attempt in range(max_retries):
        try:
            pdf_link = get_pdf_link(episode['url'])
            
            if pdf_link:
                if episode_number:
                    pdf_filename = f"ep_{episode_number}_{safe_title}.pdf"
                else:
                    pdf_filename = f"episode_{safe_title}.pdf"
                
                temp_path = os.path.join(BASE_DIR, pdf_filename)
                
                downloaded_path = download_pdf(pdf_link, temp_path)
                
                if downloaded_path:
                    from cache_manager import save_episode_to_local
                    local_path = save_episode_to_local(downloaded_path, episode)
                    if local_path:
                        if os.path.exists(temp_path):
                            os.remove(temp_path)
                        return 'success', episode['title']
        except Exception as e:
            print(f"下载PDF失败 (尝试 {attempt+1}/{max_retries}): {str(e)}")
            time.sleep(retry_delay)
    
    return 'fail', episode['title']

def batch_download_pdfs():
    """批量下载所有节目的PDF文件"""
    print("开始批量下载PDF文件...")
    
    # 获取所有节目
    episodes = fetch_all_episodes()
    print(f"共有 {len(episodes)} 个节目需要下载PDF")
    
    # 统计信息
    success_count = 0
    fail_count = 0
    skip_count = 0
    
    # 使用线程池并行下载
    max_workers = min(5, os.cpu_count() * 2)
    print(f"使用 {max_workers} 个线程并行下载")
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        # 提交所有下载任务
        future_to_episode = {executor.submit(download_pdf_with_retry, episode): episode for episode in episodes}
        
        # 处理结果
        for i, future in enumerate(concurrent.futures.as_completed(future_to_episode)):
            episode = future_to_episode[future]
            try:
                status, title = future.result()
                if status == 'success':
                    success_count += 1
                elif status == 'skip':
                    success_count += 1
                    skip_count += 1
                else:
                    fail_count += 1
                print(f"处理节目 {i+1}/{len(episodes)}: {title} {status}")
            except Exception as e:
                print(f"处理节目失败: {str(e)}")
                fail_count += 1
    
    print(f"\n批量下载完成:")
    print(f"成功: {success_count}")
    print(f"失败: {fail_count}")
    print(f"跳过: {skip_count}")
    print(f"总节目数: {len(episodes)}")
    
    return success_count, fail_count

def download_pdf(url, save_path):
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    }
    
    try:
        response = requests.get(url, headers=headers, timeout=60)
        response.raise_for_status()
        
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        
        with open(save_path, 'wb') as f:
            f.write(response.content)
        
        # 验证文件大小
        if os.path.getsize(save_path) == 0:
            print(f"PDF文件为空: {save_path}")
            os.remove(save_path)
            return None
        
        print(f"PDF下载成功: {save_path}")
        return save_path
        
    except Exception as e:
        print(f"PDF下载失败: {str(e)}")
        # 删除可能创建的空文件
        if os.path.exists(save_path):
            try:
                if os.path.getsize(save_path) == 0:
                    os.remove(save_path)
                    print(f"已删除空临时文件: {save_path}")
            except Exception as e:
                print(f"删除临时文件失败: {str(e)}")
        return None


def get_audio_link(episode_url):
    """从BBC页面获取音频链接"""
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    }
    
    try:
        response = requests.get(episode_url, headers=headers, timeout=30)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        audio_link = None
        
        for link in soup.find_all('a', href=True):
            href = link.get('href', '')
            
            if href.startswith('//'):
                href = 'https:' + href
            elif href.startswith('/'):
                href = f"https://www.bbc.co.uk{href}"
            
            href_lower = href.lower()
            
            if '.mp3' in href_lower or '.m4a' in href_lower or '.mp4' in href_lower or '.wav' in href_lower:
                if 'download' in href_lower or 'audio' in href_lower or '6min' in href_lower:
                    audio_link = href
                    break
        
        if not audio_link:
            for source in soup.find_all('source', src=True):
                src = source.get('src', '')
                if src.startswith('//'):
                    src = 'https:' + src
                elif src.startswith('/'):
                    src = f"https://www.bbc.co.uk{src}"
                
                src_lower = src.lower()
                if '.mp3' in src_lower or '.m4a' in src_lower or '.wav' in src_lower:
                    audio_link = src
                    break
        
        if audio_link:
            print(f"找到音频: {audio_link}")
            return audio_link
        
        print("未找到音频")
        return None
        
    except Exception as e:
        print(f"获取音频链接失败: {str(e)}")
        return None


def download_audio(url, save_path):
    """下载音频文件"""
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Referer': 'https://www.bbc.co.uk/',
    }
    
    try:
        response = requests.get(url, headers=headers, timeout=120, stream=True)
        response.raise_for_status()
        
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        
        with open(save_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        
        if os.path.getsize(save_path) == 0:
            print(f"音频文件为空: {save_path}")
            os.remove(save_path)
            return None
        
        print(f"音频下载成功: {save_path}")
        return save_path
        
    except Exception as e:
        print(f"音频下载失败: {str(e)}")
        if os.path.exists(save_path):
            try:
                if os.path.getsize(save_path) == 0:
                    os.remove(save_path)
            except:
                pass
        return None


def download_audio_with_retry(episode):
    """带重试机制的音频下载"""
    max_retries = 3
    retry_delay = 2
    
    episode_number = episode.get('number', '')
    from cache_manager import build_safe_filename
    safe_title = build_safe_filename(episode['title'])
    
    year = episode.get("year", "2023")
    month = "01"
    
    if episode_number and len(episode_number) == 6:
        year = "20" + episode_number[:2]
        month = episode_number[2:4]
    elif episode_number and len(episode_number) == 8:
        year = episode_number[:4]
        month = episode_number[4:6]
    
    audio_pattern = f"ep_{episode_number}_{safe_title}.*"
    audio_dir = os.path.join(AUDIO_DIR, year, month)
    import glob
    existing_audios = glob.glob(os.path.join(audio_dir, audio_pattern))
    for existing in existing_audios:
        if existing.lower().endswith(('.mp3', '.wav', '.m4a', '.mp4')):
            print(f"音频文件已存在: {existing}")
            return 'skip', episode['title']
    
    for attempt in range(max_retries):
        try:
            audio_link = get_audio_link(episode['url'])
            
            if audio_link:
                ext = '.mp3'
                audio_link_lower = audio_link.lower()
                if '.wav' in audio_link_lower:
                    ext = '.wav'
                elif '.m4a' in audio_link_lower:
                    ext = '.m4a'
                elif '.mp4' in audio_link_lower:
                    ext = '.mp4'
                
                if episode_number:
                    audio_filename = f"ep_{episode_number}_{safe_title}{ext}"
                else:
                    audio_filename = f"episode_{safe_title}{ext}"
                
                temp_path = os.path.join(BASE_DIR, audio_filename)
                
                downloaded_path = download_audio(audio_link, temp_path)
                
                if downloaded_path:
                    from cache_manager import save_episode_to_local
                    local_path = save_episode_to_local(downloaded_path, episode, 'audio', ext)
                    if local_path:
                        if os.path.exists(temp_path):
                            os.remove(temp_path)
                        return 'success', episode['title']
        except Exception as e:
            print(f"下载音频失败 (尝试 {attempt+1}/{max_retries}): {str(e)}")
            time.sleep(retry_delay)
    
    return 'fail', episode['title']


def batch_download_audios():
    """批量下载所有节目的音频文件"""
    print("开始批量下载音频文件...")
    
    episodes = fetch_all_episodes()
    print(f"共有 {len(episodes)} 个节目需要下载音频")
    
    success_count = 0
    fail_count = 0
    skip_count = 0
    failed_episodes = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        future_to_episode = {executor.submit(download_audio_with_retry, episode): episode for episode in episodes}
        
        for future in concurrent.futures.as_completed(future_to_episode):
            result, title = future.result()
            if result == 'success':
                success_count += 1
                print(f"[{success_count}] 成功: {title}")
            elif result == 'skip':
                skip_count += 1
            else:
                fail_count += 1
                failed_episodes.append(title)
                print(f"[{fail_count}] 失败: {title}")
    
    print(f"\n下载完成: 成功 {success_count}, 跳过 {skip_count}, 失败 {fail_count}")
    
    if failed_episodes:
        print("\n失败的节目列表:")
        for title in failed_episodes:
            print(f"  - {title}")
    
    return success_count, fail_count
