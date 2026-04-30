"""
Web Text Extractor — 桌面版核心业务逻辑
从 app.py 迁移，去除 Flask 依赖，供 main.py (tkinter/pygubu) 调用
"""

import os
import json
import re
import time
import random
import traceback
from datetime import datetime
from urllib.parse import urlparse

import requests
from lxml import html as lxml_html

try:
    import cloudscraper
    HAS_CLOUDSCRAPER = True
except ImportError:
    HAS_CLOUDSCRAPER = False

try:
    from playwright.sync_api import sync_playwright
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

# ============================================================
# 目录配置
# ============================================================

def _get_base_dir():
    """获取数据根目录（兼容 PyInstaller 打包和普通 Python 运行）"""
    if getattr(sys, 'frozen', False):
        # PyInstaller 打包后，exe 所在目录即为 BASE_DIR
        return os.path.dirname(sys.executable)
    else:
        # 开发模式：gui/ 的上一级（项目根目录）
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import sys
BASE_DIR = _get_base_dir()
TEMPLATES_DIR = os.path.join(BASE_DIR, 'templates_data')
OUTPUT_DIR = os.path.join(BASE_DIR, 'output')

os.makedirs(TEMPLATES_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ============================================================
# 反爬策略
# ============================================================

USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0',
]

REFERER_TEMPLATES = [
    'https://www.google.com/search?q={domain}',
    'https://www.bing.com/search?q={domain}',
    'https://www.baidu.com/s?wd={domain}',
]


def build_headers(url):
    parsed = urlparse(url)
    domain = parsed.netloc
    ua = random.choice(USER_AGENTS)
    referer = random.choice(REFERER_TEMPLATES).format(domain=domain)
    return {
        'User-Agent': ua,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        'Accept-Encoding': 'gzip, deflate',
        'Connection': 'keep-alive',
        'Referer': referer,
        'Sec-Fetch-Dest': 'document',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Site': 'cross-site',
    }


def random_delay(min_sec=0.5, max_sec=2.0):
    time.sleep(random.uniform(min_sec, max_sec))


# ============================================================
# 工具函数
# ============================================================

def get_template_path(name):
    safe_name = re.sub(r'[^\w\u4e00-\u9fff\-]', '_', name).strip('_')
    if not safe_name:
        safe_name = 'untitled'
    return os.path.join(TEMPLATES_DIR, f'{safe_name}.json')


def get_folders_path():
    return os.path.join(TEMPLATES_DIR, '_folders.json')


def load_folders():
    fpath = get_folders_path()
    if not os.path.exists(fpath):
        return []
    try:
        with open(fpath, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return []


def save_folders(folders):
    with open(get_folders_path(), 'w', encoding='utf-8') as f:
        json.dump(folders, f, ensure_ascii=False, indent=2)


def load_templates_list():
    templates = []
    if not os.path.exists(TEMPLATES_DIR):
        return templates
    for fname in os.listdir(TEMPLATES_DIR):
        if fname.endswith('.json') and fname.startswith('_'):
            continue
        if not fname.endswith('.json'):
            continue
        fpath = os.path.join(TEMPLATES_DIR, fname)
        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                data = json.load(f)
            templates.append({
                'name': data.get('name', fname[:-5]),
                'folder': data.get('folder', ''),
                'created': data.get('created', ''),
                'updated': data.get('updated', ''),
                'url_count': len(data.get('sample_urls', [])),
                'xpath_count': len(data.get('xpaths', [])),
                'source_url': data.get('source_url', ''),
            })
        except (json.JSONDecodeError, IOError):
            continue
    templates.sort(key=lambda x: x.get('updated', ''), reverse=True)
    return templates


def load_template_detail(name):
    """加载模板完整数据"""
    fpath = get_template_path(name)
    if not os.path.exists(fpath):
        return None
    with open(fpath, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_template_detail(name, data):
    """保存模板完整数据"""
    fpath = get_template_path(name)
    with open(fpath, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _decode_html(resp):
    resp.encoding = resp.apparent_encoding or 'utf-8'
    html_text = resp.text
    if '\ufffd' in html_text[:2000] and len([c for c in html_text[:2000] if c == '\ufffd']) > 5:
        raw = resp.content
        for enc in ('utf-8', 'gbk', 'gb2312', 'iso-8859-1', 'latin-1'):
            try:
                candidate = raw.decode(enc)
                if '\ufffd' not in candidate[:2000] or len([c for c in candidate[:2000] if c == '\ufffd']) <= 2:
                    return candidate
            except (UnicodeDecodeError, LookupError):
                continue
        return raw.decode('utf-8', errors='ignore')
    return html_text


def _check_anti_crawl(html_text):
    if len(html_text) < 200:
        return True
    sample = html_text[:5000]
    sample = re.sub(r'<script[^>]*>.*?</script>', '', sample, flags=re.DOTALL | re.IGNORECASE)
    sample = re.sub(r'<style[^>]*>.*?</style>', '', sample, flags=re.DOTALL | re.IGNORECASE)
    keywords = [
        'Access Denied', '403 Forbidden', '验证码',
        '检测到异常访问', 'Just a moment',
        'Checking your browser', 'Please Wait',
        'robot check', 'security check', 'are you a robot',
    ]
    return any(kw in sample for kw in keywords)


def _is_garbled(html_text):
    sample = html_text[:2000]
    if len(sample) < 50:
        return True
    readable = sum(1 for c in sample if c.isprintable() or c in '\n\r\t')
    ratio = readable / len(sample)
    if ratio < 0.5:
        return True
    if '<html' in sample.lower() or '<!doctype' in sample.lower() or '<head' in sample.lower():
        return False
    weird = 0
    for c in sample:
        cp = ord(c)
        if cp > 127 and cp < 0x4E00 and c not in '.,:;!?\'"()-–—…·\u201c\u201d\u2018\u2019 \n\r\t/<>':
            weird += 1
    return weird / len(sample) > 0.2


def fetch_page(url, timeout=20):
    """抓取网页，返回 (html_string, final_url, error, render_mode)"""
    error_msgs = []

    # 尝试1: 标准请求
    try:
        random_delay(0.3, 1.0)
        session = requests.Session()
        session.headers.update(build_headers(url))
        resp = session.get(url, timeout=timeout, allow_redirects=True)
        resp.raise_for_status()
        content_type = resp.headers.get('Content-Type', '')
        if 'text/html' not in content_type and 'application/xhtml' not in content_type:
            error_msgs.append(f'非 HTML 内容: {content_type}')
        else:
            html_text = _decode_html(resp)
            if _check_anti_crawl(html_text) or _is_garbled(html_text):
                error_msgs.append('内容被反爬拦截或为乱码')
            else:
                tree = lxml_html.fromstring(html_text)
                nodes = extract_text_nodes(tree)
                if len(nodes) < 20 and HAS_PLAYWRIGHT:
                    js_html, js_url, js_err = fetch_page_js(url, timeout=timeout)
                    if not js_err:
                        js_tree = lxml_html.fromstring(js_html)
                        js_nodes = extract_text_nodes(js_tree)
                        if len(js_nodes) > len(nodes):
                            return js_html, js_url, None, 'js'
                return html_text, resp.url, None, 'requests'
    except requests.exceptions.HTTPError as e:
        status = e.response.status_code
        if status == 403:
            error_msgs.append('403 Forbidden')
        elif status == 429:
            error_msgs.append('429 请求过于频繁')
        else:
            error_msgs.append(f'HTTP {status}')
    except requests.exceptions.ConnectionError:
        error_msgs.append('连接失败')
    except requests.exceptions.Timeout:
        error_msgs.append('请求超时')
    except requests.RequestException as e:
        error_msgs.append(str(e))

    # 尝试2: 换 UA + 无 Referer
    try:
        random_delay(2.0, 4.0)
        session2 = requests.Session()
        headers2 = build_headers(url)
        headers2['Sec-Fetch-Site'] = 'none'
        headers2['Referer'] = ''
        session2.headers.update(headers2)
        resp = session2.get(url, timeout=timeout, allow_redirects=True)
        resp.raise_for_status()
        html_text = _decode_html(resp)
        if _check_anti_crawl(html_text) or _is_garbled(html_text):
            error_msgs.append('第二次尝试仍被拦截')
        else:
            tree = lxml_html.fromstring(html_text)
            nodes = extract_text_nodes(tree)
            if len(nodes) < 20 and HAS_PLAYWRIGHT:
                js_html, js_url, js_err = fetch_page_js(url, timeout=timeout)
                if not js_err:
                    js_tree = lxml_html.fromstring(js_html)
                    js_nodes = extract_text_nodes(js_tree)
                    if len(js_nodes) > len(nodes):
                        return js_html, js_url, None, 'js'
            return html_text, resp.url, None, 'requests'
    except Exception as e:
        error_msgs.append(str(e))

    # 尝试3: Playwright JS 渲染
    if HAS_PLAYWRIGHT:
        js_html, js_url, js_err = fetch_page_js(url, timeout=timeout)
        if not js_err:
            return js_html, js_url, None, 'js'
        error_msgs.append(f'JS渲染也失败: {js_err}')

    return None, url, '抓取失败: ' + ' | '.join(error_msgs), None


def fetch_page_js(url, timeout=30):
    if not HAS_PLAYWRIGHT:
        return None, url, 'Playwright 未安装'
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(
                    channel='msedge', headless=True,
                    args=['--no-sandbox', '--disable-blink-features=AutomationControlled']
                )
            except Exception:
                browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent=random.choice(USER_AGENTS),
                viewport={'width': 1366, 'height': 768},
                locale='zh-CN',
            )
            page = context.new_page()
            page.route('**/*.{png,jpg,jpeg,gif,svg,ico,webp,woff,woff2,ttf,eot,mp4,mp3}',
                       lambda route: route.abort())
            page.goto(url, timeout=timeout * 1000, wait_until='domcontentloaded')
            try:
                page.wait_for_load_state('networkidle', timeout=3000)
            except Exception:
                pass
            html_text = page.content()
            final_url = page.url
            browser.close()
        return html_text, final_url, None
    except Exception as e:
        return None, url, str(e)


# ============================================================
# XPath 相关
# ============================================================

def get_xpath_for_element(element, tree):
    parts = []
    node = element
    while node is not None and isinstance(node.tag, str):
        parent = node.getparent()
        if parent is not None:
            siblings = [c for c in parent if c.tag == node.tag and isinstance(c.tag, str)]
            if len(siblings) > 1:
                index = siblings.index(node) + 1
                parts.insert(0, f'{node.tag}[{index}]')
            else:
                parts.insert(0, node.tag)
        else:
            parts.insert(0, node.tag)
        node = parent
    return '/' + '/'.join(parts)


def get_parent_xpath(xpath):
    parts = xpath.strip('/').split('/')
    if len(parts) <= 1:
        return '/'
    return '/' + '/'.join(parts[:-1])


def get_group_label(xpath):
    parts = xpath.strip('/').split('/')
    if len(parts) <= 2:
        return xpath
    return ' > '.join(parts[-2:])


def extract_text_nodes(tree):
    """提取所有含文本的节点"""
    nodes = []
    seen_texts = set()
    for element in tree.iter():
        if not isinstance(element.tag, str):
            continue
        if element.tag.lower() in ('script', 'style', 'noscript', 'svg', 'path', 'meta', 'link'):
            continue
        texts = []
        if element.text and element.text.strip():
            texts.append(element.text.strip())
        for child in element:
            if child.tail and child.tail.strip():
                texts.append(child.tail.strip())
        combined_text = ' '.join(texts).strip()
        if not combined_text or len(combined_text) < 5:
            continue
        text_key = combined_text[:100]
        if text_key in seen_texts:
            continue
        seen_texts.add(text_key)
        xpath = get_xpath_for_element(element, tree)
        nodes.append({
            'xpath': xpath,
            'tag': element.tag,
            'text': combined_text,
            'text_length': len(combined_text),
            'parent_xpath': get_parent_xpath(xpath),
            'group_label': get_group_label(xpath),
            'selected': False,
        })
    return nodes


def extract_by_xpaths(html_content, xpaths):
    try:
        tree = lxml_html.fromstring(html_content)
    except Exception:
        return []
    results = []
    seen = set()
    for xpath in xpaths:
        try:
            elements = tree.xpath(xpath)
            if not isinstance(elements, list):
                elements = [elements]
            for el in elements:
                if not isinstance(el.tag, str):
                    continue
                texts = []
                if el.text and el.text.strip():
                    texts.append(el.text.strip())
                for child in el:
                    if child.text and child.text.strip():
                        texts.append(child.text.strip())
                    if child.tail and child.tail.strip():
                        texts.append(child.tail.strip())
                combined = '\n'.join(texts).strip()
                if not combined:
                    continue
                key = combined[:100]
                if key in seen:
                    continue
                seen.add(key)
                results.append({'xpath': xpath, 'tag': el.tag, 'text': combined})
        except Exception:
            continue
    return results


def merge_xpaths(xpaths):
    if not xpaths:
        return []

    def parse_xpath(xpath):
        segments = []
        for part in xpath.strip('/').split('/'):
            m = re.match(r'^(\w+)(?:\[(\d+)\])?$', part)
            if m:
                segments.append((m.group(1), m.group(2)))
            else:
                segments.append((part, None))
        return segments

    by_depth = {}
    for xp in xpaths:
        segs = parse_xpath(xp)
        d = len(segs)
        by_depth.setdefault(d, []).append(segs)

    result = []
    for depth, segs_list in by_depth.items():
        if len(segs_list) == 1:
            segs = segs_list[0]
            merged_segs = []
            for i, (tag, idx) in enumerate(segs):
                if i == len(segs) - 1 and idx is not None:
                    merged_segs.append(tag)
                else:
                    merged_segs.append(tag if idx is None else f'{tag}[{idx}]')
            result.append('/' + '/'.join(merged_segs))
        else:
            length = depth
            merged_segs = []
            for level in range(length):
                tags_at_level = set()
                indices_at_level = set()
                for segs in segs_list:
                    if level < len(segs):
                        tag, idx = segs[level]
                        tags_at_level.add(tag)
                        if idx is not None:
                            indices_at_level.add(idx)
                if len(tags_at_level) != 1:
                    merged_segs.append(list(tags_at_level)[0])
                    continue
                tag = list(tags_at_level)[0]
                if len(indices_at_level) >= 2:
                    merged_segs.append(tag)
                elif len(indices_at_level) == 1:
                    idx = list(indices_at_level)[0]
                    merged_segs.append(f'{tag}[{idx}]')
                else:
                    merged_segs.append(tag)
            result.append('/' + '/'.join(merged_segs))

    seen = set()
    final = []
    for xp in result:
        if xp not in seen:
            seen.add(xp)
            final.append(xp)
    return final


# ============================================================
# 文本清洗
# ============================================================

def clean_text(text):
    import html as html_mod
    text = html_mod.unescape(text)
    text = re.sub(r'[\u200b\u200c\u200d\u200e\u200f\ufeff\u00ad\u2000-\u200a\u2028\u2029]', '', text)
    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)
    full2half = str.maketrans(
        '０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ',
        '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
    )
    text = text.translate(full2half)
    text = re.sub(r'(?<=[\u4e00-\u9fff\u3000-\u303f]),', '，', text)
    text = re.sub(r'(?<=[\u4e00-\u9fff\u3000-\u303f])\.', '。', text)
    text = re.sub(r'(?<=[\u4e00-\u9fff\u3000-\u303f]);', '；', text)
    text = re.sub(r'(?<=[\u4e00-\u9fff\u3000-\u303f]):', '：', text)
    text = re.sub(r'(?<=[\u4e00-\u9fff\u3000-\u303f])!', '！', text)
    text = re.sub(r'(?<=[\u4e00-\u9fff\u3000-\u303f])\?', '？', text)
    noise_patterns = [
        r'分享到[：:]*.*', r'责任编辑[：:]*\s*\S+', r'扫码[关注下载阅读].*',
        r'点击[进入查看阅读下载].*', r'返回[顶部首页目录].*',
        r'上一页|下一页|上一条|下一条', r'更多关于.*',
        r'相关[新闻推荐阅读].*', r'（责编[：:].*?）',
        r'网上有害信息举报.*', r'央视网[客户端微博].*',
    ]
    lines = text.split('\n')
    cleaned = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            cleaned.append('')
            continue
        is_noise = any(re.search(pat, stripped) for pat in noise_patterns)
        cleaned.append(stripped if not is_noise else '')
    text = '\n'.join(cleaned)
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r'[^\S\n]+', ' ', text)
    text = '\n'.join(line.strip() for line in text.split('\n'))
    return text.strip()


# ============================================================
# 模板/文件夹 CRUD
# ============================================================

def create_template(name):
    fpath = get_template_path(name)
    if os.path.exists(fpath):
        return False, f'模板 "{name}" 已存在'
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    data = {
        'name': name, 'created': now, 'updated': now,
        'source_url': '', 'xpaths': [], 'sample_urls': [], 'folder': '',
    }
    save_template_detail(name, data)
    return True, data


def delete_template(name):
    fpath = get_template_path(name)
    if not os.path.exists(fpath):
        return False, '模板不存在'
    os.remove(fpath)
    return True, '模板已删除'


def update_template_xpaths(name, xpaths, source_url=''):
    data = load_template_detail(name)
    if not data:
        return False, '模板不存在'
    data['xpaths'] = xpaths
    if source_url:
        data['source_url'] = source_url
    data['updated'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    save_template_detail(name, data)
    return True, data


def create_folder(name):
    folders = load_folders()
    if any(f['name'] == name for f in folders):
        return False, f'文件夹 "{name}" 已存在'
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    folder = {'name': name, 'created': now, 'count': 0}
    folders.append(folder)
    save_folders(folders)
    return True, folder


def rename_folder(old_name, new_name):
    folders = load_folders()
    folder = next((f for f in folders if f['name'] == old_name), None)
    if not folder:
        return False, '文件夹不存在'
    if any(f['name'] == new_name for f in folders if f['name'] != old_name):
        return False, f'文件夹名 "{new_name}" 已存在'
    folder['name'] = new_name
    save_folders(folders)
    # 更新模板 folder 字段
    for fname in os.listdir(TEMPLATES_DIR):
        if fname.endswith('.json') and fname.startswith('_'):
            continue
        try:
            fpath = os.path.join(TEMPLATES_DIR, fname)
            with open(fpath, 'r', encoding='utf-8') as f:
                tdata = json.load(f)
            if tdata.get('folder') == old_name:
                tdata['folder'] = new_name
                with open(fpath, 'w', encoding='utf-8') as f:
                    json.dump(tdata, f, ensure_ascii=False, indent=2)
        except (json.JSONDecodeError, IOError):
            continue
    return True, folder


def delete_folder(name):
    folders = load_folders()
    original_len = len(folders)
    folders = [f for f in folders if f['name'] != name]
    if len(folders) == original_len:
        return False, '文件夹不存在'
    save_folders(folders)
    for fname in os.listdir(TEMPLATES_DIR):
        if fname.endswith('.json') and fname.startswith('_'):
            continue
        try:
            fpath = os.path.join(TEMPLATES_DIR, fname)
            with open(fpath, 'r', encoding='utf-8') as f:
                tdata = json.load(f)
            if tdata.get('folder') == name:
                tdata['folder'] = ''
                with open(fpath, 'w', encoding='utf-8') as f:
                    json.dump(tdata, f, ensure_ascii=False, indent=2)
        except (json.JSONDecodeError, IOError):
            continue
    return True, '文件夹已删除'


def move_template(name, folder):
    data = load_template_detail(name)
    if not data:
        return False, '模板不存在'
    data['folder'] = folder
    data['updated'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    save_template_detail(name, data)
    return True, '已移动'


# ============================================================
# 批量提取
# ============================================================

def batch_extract(template_name, urls, callback=None):
    """批量提取，callback(msg) 用于更新进度"""
    fpath = get_template_path(template_name)
    if not os.path.exists(fpath):
        return None, f'模板 "{template_name}" 不存在'
    with open(fpath, 'r', encoding='utf-8') as f:
        template = json.load(f)
    xpaths = template.get('xpaths', [])
    if not xpaths:
        return None, '模板中没有 XPath 规则'

    all_results = []
    errors = []

    for i, url in enumerate(urls):
        if callback:
            callback(f'正在提取 {i+1}/{len(urls)}: {url}')
        if i > 0:
            random_delay(2, 5)

        html_content, final_url, error, _ = fetch_page(url)
        if error:
            errors.append({'url': url, 'error': error})
            continue
        extracted = extract_by_xpaths(html_content, xpaths)
        all_results.append({
            'url': final_url,
            'texts': extracted,
            'text_count': len(extracted),
        })

    # 保存到输出文件
    safe_name = re.sub(r'[^\w\u4e00-\u9fff\-]', '_', template_name).strip('_')
    output_filename = f"{safe_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    output_path = os.path.join(OUTPUT_DIR, output_filename)

    with open(output_path, 'w', encoding='utf-8') as f:
        for i, result in enumerate(all_results):
            if i > 0:
                f.write('\n' + '=' * 80 + '\n\n')
            f.write(f"URL: {result['url']}\n")
            f.write('-' * 40 + '\n\n')
            cleaned_parts = []
            for item in result['texts']:
                ct = clean_text(item['text'])
                if ct:
                    cleaned_parts.append(ct)
            f.write('\n\n'.join(cleaned_parts) + '\n')

    return {
        'template_name': template_name,
        'total_urls': len(urls),
        'success_count': len(all_results),
        'error_count': len(errors),
        'total_texts': sum(r['text_count'] for r in all_results),
        'results': all_results,
        'errors': errors,
        'output_file': output_path,
        'output_filename': output_filename,
    }, None


def get_output_files():
    """获取 output 目录下所有 txt 文件"""
    files = []
    if not os.path.exists(OUTPUT_DIR):
        return files
    for fname in sorted(os.listdir(OUTPUT_DIR), reverse=True):
        if fname.endswith('.txt'):
            fpath = os.path.join(OUTPUT_DIR, fname)
            stat = os.stat(fpath)
            files.append({
                'name': fname,
                'size': stat.st_size,
                'modified': datetime.fromtimestamp(stat.st_mtime).strftime('%Y-%m-%d %H:%M:%S'),
            })
    return files
