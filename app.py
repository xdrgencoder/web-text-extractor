"""
Web Text Extractor — 独立版
核心后端服务：模板管理 + URL 抓取 + XPath 解析 + 批量提取 + txt 导出
"""

import os
import json
import uuid
import time
import re
import random
import traceback
from datetime import datetime
from urllib.parse import urlparse
from flask import Flask, request, jsonify, send_from_directory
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

app = Flask(__name__,
            template_folder='templates',
            static_folder='static')

# 目录配置
TEMPLATES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates_data')
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output')

os.makedirs(TEMPLATES_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ============================================================
# 反爬策略
# ============================================================

# 多套 User-Agent 轮换
USER_AGENTS = [
    # Chrome (Windows)
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
    # Chrome (Mac)
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    # Firefox (Windows)
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0',
    # Firefox (Mac)
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:125.0) Gecko/20100101 Firefox/125.0',
    # Edge
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0',
    # Safari (Mac)
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15',
]

# 常见 Referer 模板
REFERER_TEMPLATES = [
    'https://www.google.com/search?q={domain}',
    'https://www.bing.com/search?q={domain}',
    'https://www.baidu.com/s?wd={domain}',
    'https://www.google.com/',
    'https://www.baidu.com/',
]


def build_headers(url):
    """根据目标 URL 生成逼真的请求头"""
    parsed = urlparse(url)
    domain = parsed.netloc
    ua = random.choice(USER_AGENTS)

    # 随机选择 Referer
    referer = random.choice(REFERER_TEMPLATES).format(domain=domain)

    headers = {
        'User-Agent': ua,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
        'Accept-Language': random.choice([
            'zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6',
            'en-US,en;q=0.9,zh-CN;q=0.8,zh;q=0.7',
            'en-GB,en-US;q=0.9,en;q=0.8,zh-CN;q=0.7',
        ]),
        'Accept-Encoding': 'gzip, deflate',
        'Connection': 'keep-alive',
        'Referer': referer,
        'Upgrade-Insecure-Requests': '1',
        'Sec-Fetch-Dest': 'document',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Site': 'cross-site',
        'Sec-Fetch-User': '?1',
        'Cache-Control': 'max-age=0',
    }
    return headers


def random_delay(min_sec=0.5, max_sec=2.0):
    """随机延迟，模拟人类行为"""
    delay = random.uniform(min_sec, max_sec)
    time.sleep(delay)


# ============================================================
# 工具函数
# ============================================================

def get_template_path(name):
    """获取模板文件路径（安全处理名称，只保留字母数字下划线中文和连字符）"""
    safe_name = re.sub(r'[^\w\u4e00-\u9fff\-]', '_', name).strip('_')
    # 防止空名称
    if not safe_name:
        safe_name = 'untitled'
    return os.path.join(TEMPLATES_DIR, f'{safe_name}.json')


def get_folders_path():
    """获取文件夹索引文件路径"""
    return os.path.join(TEMPLATES_DIR, '_folders.json')


def load_folders():
    """加载文件夹列表"""
    fpath = get_folders_path()
    if not os.path.exists(fpath):
        return []
    try:
        with open(fpath, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return []


def save_folders(folders):
    """保存文件夹列表"""
    with open(get_folders_path(), 'w', encoding='utf-8') as f:
        json.dump(folders, f, ensure_ascii=False, indent=2)


def load_templates_list():
    """加载所有模板的元信息列表"""
    templates = []
    if not os.path.exists(TEMPLATES_DIR):
        return templates
    for fname in os.listdir(TEMPLATES_DIR):
        if fname.endswith('.json') and fname.startswith('_'):
            continue  # 跳过内部文件如 _folders.json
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
    # 按更新时间倒序
    templates.sort(key=lambda x: x.get('updated', ''), reverse=True)
    return templates


def _decode_html(resp):
    """从响应中正确解码 HTML 文本"""
    # 优先用 apparent_encoding
    resp.encoding = resp.apparent_encoding or 'utf-8'
    html_text = resp.text

    # 检测乱码（大量替换字符说明编码错误）
    if '\ufffd' in html_text[:2000] and len([c for c in html_text[:2000] if c == '\ufffd']) > 5:
        raw = resp.content
        for enc in ('utf-8', 'gbk', 'gb2312', 'iso-8859-1', 'latin-1'):
            try:
                candidate = raw.decode(enc)
                # 检查是否还乱码
                if '\ufffd' not in candidate[:2000] or len([c for c in candidate[:2000] if c == '\ufffd']) <= 2:
                    return candidate
            except (UnicodeDecodeError, LookupError):
                continue
        # 最后兜底
        return raw.decode('utf-8', errors='ignore')
    return html_text


def _check_anti_crawl(html_text):
    """检测是否被反爬拦截，返回 True/False
    只检查页面开头部分，且排除 <script> 和 <style> 标签内的内容
    """
    if len(html_text) < 200:
        return True
    # 只检查前 5000 字符（反爬页面通常在开头就显示拦截信息）
    sample = html_text[:5000]
    # 移除 script 和 style 标签内容
    import re
    sample = re.sub(r'<script[^>]*>.*?</script>', '', sample, flags=re.DOTALL | re.IGNORECASE)
    sample = re.sub(r'<style[^>]*>.*?</style>', '', sample, flags=re.DOTALL | re.IGNORECASE)

    anti_crawl_keywords = [
        'Access Denied', '403 Forbidden', '验证码',
        '检测到异常访问', 'Just a moment',
        'Checking your browser', 'Please Wait',
        'robot check', 'security check', 'are you a robot',
        'Just a moment while we verify',
    ]
    return any(kw in sample for kw in anti_crawl_keywords)


def _is_garbled(html_text):
    """检测是否是乱码（非人类可读文本）"""
    sample = html_text[:2000]
    if len(sample) < 50:
        return True
    # 统计可读字符比例
    readable = 0
    for c in sample:
        if c.isprintable() or c in '\n\r\t':
            readable += 1
    ratio = readable / len(sample)
    # 正常 HTML 应该超过 70% 可读
    if ratio < 0.5:
        return True
    # 检查是否有 HTML 结构标记
    if '<html' in sample.lower() or '<!doctype' in sample.lower() or '<head' in sample.lower():
        return False
    # 检查大量连续乱码字符（非 ASCII 非中文非常见标点）
    weird = 0
    for c in sample:
        cp = ord(c)
        if cp > 127 and cp < 0x4E00 and c not in '.,:;!?\'"()-–—…·\u201c\u201d\u2018\u2019 \n\r\t/<>':
            weird += 1
    return weird / len(sample) > 0.2


def _get_visible_text_length(html_text):
    """计算 HTML 中可见文本长度（排除 script/style 标签内容）"""
    clean = re.sub(r'<script[^>]*>.*?</script>', '', html_text, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r'<style[^>]*>.*?</style>', '', clean, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r'<[^>]+>', '', clean).strip()
    return len(clean)


def _check_error_page(html_text):
    """检测是否是错误页面（如 404、ERROR 等）
    只匹配真正的错误页面，不误判正常页面中偶然出现的 ERROR 关键词
    """
    sample = html_text[:5000]
    # 排除 script/style 内容
    sample = re.sub(r'<script[^>]*>.*?</script>', '', sample, flags=re.DOTALL | re.IGNORECASE)
    sample = re.sub(r'<style[^>]*>.*?</style>', '', sample, flags=re.DOTALL | re.IGNORECASE)
    # 转小写做匹配
    sample_lower = sample.lower()
    error_keywords = [
        '404 not found', 'page not found',
        '页面不存在', '您访问的页面不存在',
        '访问出错', '请求错误',
        '所请求的页面', '网页不存在',
    ]
    return any(kw in sample_lower for kw in error_keywords)


def fetch_page(url, timeout=20):
    """抓取网页，返回 (html_string, final_url, error, render_mode)
    策略：requests 优先 → 解析后节点太少则降级 Playwright JS 渲染
    降级判断标准：有效文本节点 < 20 个（说明正文可能被 JS 折叠/隐藏）
    """
    error_msgs = []

    # ---- 尝试1: 标准请求 ----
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
                # 先用 requests 结果解析节点，如果节点太少说明正文可能是 JS 渲染的
                tree = lxml_html.fromstring(html_text)
                nodes = extract_text_nodes(tree)
                if len(nodes) < 20 and HAS_PLAYWRIGHT:
                    # 节点太少，尝试 JS 渲染看能不能拿到更多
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

    # ---- 尝试2: 换 UA + 无 Referer 直接访问 ----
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

    # ---- 尝试3: Playwright JS 渲染（兜底）----
    if HAS_PLAYWRIGHT:
        js_html, js_url, js_err = fetch_page_js(url, timeout=timeout)
        if not js_err:
            return js_html, js_url, None, 'js'
        error_msgs.append(f'JS渲染也失败: {js_err}')

    # 全部失败
    return None, url, '抓取失败: ' + ' | '.join(error_msgs), None


def fetch_page_js(url, timeout=30):
    """使用 Playwright + 系统自带 Edge 执行 JS 渲染，返回 (html_string, final_url, error)"""
    if not HAS_PLAYWRIGHT:
        return None, url, 'Playwright 未安装'
    try:
        with sync_playwright() as p:
            # 优先用系统自带 Edge，不需要下载任何浏览器
            try:
                browser = p.chromium.launch(
                    channel='msedge',
                    headless=True,
                    args=[
                        '--no-sandbox',
                        '--disable-blink-features=AutomationControlled',
                        '--disable-infobars',
                    ]
                )
            except Exception:
                # Edge 不可用时尝试 Chromium
                browser = p.chromium.launch(headless=True)

            context = browser.new_context(
                user_agent=random.choice(USER_AGENTS),
                viewport={'width': 1366, 'height': 768},
                locale='zh-CN',
                java_script_enabled=True,
            )
            page = context.new_page()

            # 屏蔽图片/字体/媒体资源，加快加载
            page.route('**/*.{png,jpg,jpeg,gif,svg,ico,webp,woff,woff2,ttf,eot,mp4,mp3}',
                       lambda route: route.abort())

            page.goto(url, timeout=timeout * 1000, wait_until='domcontentloaded')

            # 等待页面稳定（最多额外等3秒）
            try:
                page.wait_for_load_state('networkidle', timeout=3000)
            except Exception:
                pass  # networkidle 超时不影响结果

            html_text = page.content()
            final_url = page.url
            browser.close()

        return html_text, final_url, None
    except Exception as e:
        return None, url, str(e)


def get_xpath_for_element(element, tree):
    """生成元素的 XPath 路径"""
    parts = []
    node = element
    while node is not None and isinstance(node.tag, str):
        # 计算在同标签兄弟中的位置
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


def extract_text_nodes(tree):
    """从 DOM 树中提取所有含文本的节点，扁平化列出
    返回: [{"xpath": "...", "tag": "p", "text": "...", "text_length": 50}, ...]
    """
    nodes = []
    seen_texts = set()  # 去重

    for element in tree.iter():
        if not isinstance(element.tag, str):
            continue

        # 跳过 script/style/noscript
        if element.tag.lower() in ('script', 'style', 'noscript', 'svg', 'path', 'meta', 'link'):
            continue

        # 获取直接文本内容（不含子元素文本，避免重复）
        texts = []
        if element.text and element.text.strip():
            texts.append(element.text.strip())
        for child in element:
            if child.tail and child.tail.strip():
                texts.append(child.tail.strip())

        combined_text = ' '.join(texts).strip()
        if not combined_text:
            continue

        # 过滤太短的文本（少于5个字符）
        if len(combined_text) < 5:
            continue

        # 去重：相似文本跳过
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
            'selected': False,
        })

    return nodes


def extract_by_xpaths(html_content, xpaths):
    """根据 XPath 规则列表从 HTML 中提取文本
    返回: [{"xpath": "...", "tag": "p", "text": "..."}, ...]
    """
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
                # 提取文本（包含子元素文本）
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
                # 去重
                key = combined[:100]
                if key in seen:
                    continue
                seen.add(key)
                results.append({
                    'xpath': xpath,
                    'tag': el.tag,
                    'text': combined,
                })
        except Exception:
            continue

    return results


def clean_text(text):
    """语料库标准文本清洗
    - HTML 实体解码（&amp; &lt; &nbsp; 等）
    - 去零宽字符 / BOM / 控制字符
    - 统一全角半角标点（中文语境保留中文标点）
    - 合并连续空白为单空格，行首行尾空白去除
    - 去除常见噪声（分享到、责任编辑、扫码关注等）
    - 全角数字/字母转半角
    """
    import html as html_mod

    # 1. HTML 实体解码
    text = html_mod.unescape(text)

    # 2. 去零宽字符、BOM、控制字符（保留换行和制表）
    text = re.sub(r'[\u200b\u200c\u200d\u200e\u200f\ufeff\u00ad\u2000-\u200a\u2028\u2029]', '', text)
    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)

    # 3. 全角数字、字母转半角
    full2half = str.maketrans(
        '０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ',
        '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
    )
    text = text.translate(full2half)

    # 4. 统一常见标点
    # 半角标点前后有中文时，转全角
    text = re.sub(r'(?<=[\u4e00-\u9fff\u3000-\u303f]),', '，', text)
    text = re.sub(r'(?<=[\u4e00-\u9fff\u3000-\u303f])\.', '。', text)
    text = re.sub(r'(?<=[\u4e00-\u9fff\u3000-\u303f]);', '；', text)
    text = re.sub(r'(?<=[\u4e00-\u9fff\u3000-\u303f]):', '：', text)
    text = re.sub(r'(?<=[\u4e00-\u9fff\u3000-\u303f])!', '！', text)
    text = re.sub(r'(?<=[\u4e00-\u9fff\u3000-\u303f])\?', '？', text)
    text = re.sub(r'(?<=[\u4e00-\u9fff\u3000-\u303f])\(', '（', text)
    text = re.sub(r'\)(?=[\u4e00-\u9fff\u3000-\u303f])', '）', text)
    # 全角引号统一
    text = re.sub(r'"', '"', text)
    text = re.sub(r'"', '"', text)
    text = re.sub(r"'", ''', text)
    text = re.sub(r"'", ''', text)

    # 5. 去除常见网页噪声文本（整行匹配）
    noise_patterns = [
        r'分享到[：:]*.*',
        r'责任编辑[：:]*\s*\S+',
        r'扫码[关注下载阅读].*',
        r'点击[进入查看阅读下载].*',
        r'返回[顶部首页目录].*',
        r'上一页|下一页|上一条|下一条',
        r'更多关于.*',
        r'相关[新闻推荐阅读].*',
        r'（责编[：:].*?）',
        r'^\s*\[.*?审核.*?\]\s*$',
        r'^\s*举报\s*$',
        r'网上有害信息举报.*',
        r'无障碍[浏览声明].*',
        r'移动端APP.*',
        r'CCTV\.\w+',
        r'央视网[客户端微博].*',
    ]
    lines = text.split('\n')
    cleaned_lines = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            cleaned_lines.append('')
            continue
        is_noise = False
        for pat in noise_patterns:
            if re.search(pat, stripped):
                is_noise = True
                break
        if not is_noise:
            cleaned_lines.append(stripped)
    text = '\n'.join(cleaned_lines)

    # 6. 合并连续空行为单空行
    text = re.sub(r'\n{3,}', '\n\n', text)

    # 7. 行内多余空白合并为单空格
    text = re.sub(r'[^\S\n]+', ' ', text)

    # 8. 去除行首行尾空白
    lines = text.split('\n')
    text = '\n'.join(line.strip() for line in lines)

    # 9. 首尾空行清理
    text = text.strip()

    return text


def merge_xpaths(xpaths):
    """智能合并 XPath 列表，对每个层级独立判断索引是否需要保留

    策略：
    1. 解析所有 XPath，按层级对齐
    2. 对每一层，如果该位置在所有 XPath 中有 ≥2 个不同的索引值 → 说明是可变的，去掉索引
    3. 如果该位置始终是同一个索引值 → 保留（是固定结构定位）
    4. 单独出现的 XPath 去掉末尾索引即可

    例如：
        /html/body/table/tbody/tr[22]/td[2]/p[1]
        /html/body/table/tbody/tr[22]/td[2]/p[2]
        /html/body/table/tbody/tr[23]/td[2]/p[1]
        /html/body/table/tbody/tr[23]/td[2]/p[2]
    合并为：
        /html/body/table/tbody/tr/td[2]/p
    （tr 有多个索引 → 去掉；td[2] 始终是2 → 保留；p 有多个索引 → 去掉）
    """
    if not xpaths:
        return []

    def parse_xpath(xpath):
        """解析 XPath 为段列表，每段是 (tag, index_or_None)"""
        segments = []
        for part in xpath.strip('/').split('/'):
            m = re.match(r'^(\w+)(?:\[(\d+)\])?$', part)
            if m:
                segments.append((m.group(1), m.group(2)))
            else:
                # 通配符或其他形式，原样保留
                segments.append((part, None))
        return segments

    # 按深度分组：相同深度的 XPath 一起合并
    by_depth = {}
    for xp in xpaths:
        segs = parse_xpath(xp)
        d = len(segs)
        if d not in by_depth:
            by_depth[d] = []
        by_depth[d].append(segs)

    result = []
    for depth, segs_list in by_depth.items():
        if len(segs_list) == 1:
            # 单独一条：去掉末尾索引
            segs = segs_list[0]
            merged_segs = []
            for i, (tag, idx) in enumerate(segs):
                if i == len(segs) - 1 and idx is not None:
                    merged_segs.append(tag)
                else:
                    merged_segs.append(tag if idx is None else f'{tag}[{idx}]')
            result.append('/' + '/'.join(merged_segs))
        else:
            # 多条同深度：逐层判断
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
                    # 标签不同，说明结构不一致，保留原样
                    tag = list(tags_at_level)[0]
                    merged_segs.append(tag)
                    continue

                tag = list(tags_at_level)[0]

                if len(indices_at_level) >= 2:
                    # 多个不同索引 → 可变位置，去掉索引
                    merged_segs.append(tag)
                elif len(indices_at_level) == 1:
                    # 始终同一个索引 → 固定结构，保留
                    idx = list(indices_at_level)[0]
                    merged_segs.append(f'{tag}[{idx}]')
                else:
                    # 没有索引
                    merged_segs.append(tag)

            result.append('/' + '/'.join(merged_segs))

    # 最终去重
    seen = set()
    final = []
    for xp in result:
        if xp not in seen:
            seen.add(xp)
            final.append(xp)
    return final


def get_parent_xpath(xpath):
    """获取 XPath 的父路径，用于前端分组
    例如 /html/body/div[8]/div/div[1]/span/p[1] -> /html/body/div[8]/div/div[1]/span
    """
    parts = xpath.strip('/').split('/')
    if len(parts) <= 1:
        return '/'
    return '/' + '/'.join(parts[:-1])


def get_group_label(xpath):
    """从 XPath 中提取有意义的分组标签
    例如 /html/body/div[8]/div/div[1]/span/p -> span > p
    """
    parts = xpath.strip('/').split('/')
    if len(parts) <= 2:
        return xpath
    # 取最后两级
    return ' > '.join(parts[-2:])
    """根据保存的 XPath 列表提取文本"""
    tree = lxml_html.fromstring(html_content)
    results = []

    for xpath_expr in xpaths:
        try:
            elements = tree.xpath(xpath_expr)
            for el in elements:
                # 提取元素内所有文本
                text_parts = el.itertext()
                text = '\n'.join(t.strip() for t in text_parts if t.strip()).strip()
                if text and len(text) >= 5:
                    results.append({
                        'xpath': xpath_expr,
                        'text': text,
                        'text_length': len(text),
                    })
        except Exception as e:
            results.append({
                'xpath': xpath_expr,
                'text': f'[XPath 解析错误: {str(e)}]',
                'text_length': 0,
                'error': True,
            })

    # 去重
    seen = set()
    unique_results = []
    for r in results:
        key = r['text'][:100]
        if key not in seen:
            seen.add(key)
            unique_results.append(r)

    return unique_results


# ============================================================
# 页面路由
# ============================================================

@app.route('/')
def index():
    return send_from_directory('templates', 'index.html')


# ============================================================
# API：文件夹管理
# ============================================================

@app.route('/api/folders', methods=['GET'])
def api_list_folders():
    """获取所有文件夹"""
    folders = load_folders()
    return jsonify({'folders': folders})


@app.route('/api/folders', methods=['POST'])
def api_create_folder():
    """新建文件夹"""
    data = request.get_json()
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'error': '文件夹名称不能为空'}), 400

    folders = load_folders()
    if any(f['name'] == name for f in folders):
        return jsonify({'error': f'文件夹 "{name}" 已存在'}), 409

    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    folder = {'name': name, 'created': now, 'count': 0}
    folders.append(folder)
    save_folders(folders)
    return jsonify({'message': '文件夹创建成功', 'folder': folder}), 201


@app.route('/api/folders/<path:name>', methods=['PUT'])
def api_update_folder(name):
    """重命名文件夹，同时更新所有模板的 folder 字段"""
    data = request.get_json()
    new_name = data.get('new_name', '').strip()
    if not new_name:
        return jsonify({'error': '新名称不能为空'}), 400

    folders = load_folders()
    folder = None
    for f in folders:
        if f['name'] == name:
            folder = f
            break
    if not folder:
        return jsonify({'error': '文件夹不存在'}), 404

    if any(f['name'] == new_name for f in folders if f['name'] != name):
        return jsonify({'error': f'文件夹名 "{new_name}" 已存在'}), 409

    # 重命名
    folder['name'] = new_name
    save_folders(folders)

    # 更新所有模板的 folder 字段
    for fname in os.listdir(TEMPLATES_DIR):
        if fname.endswith('.json') and fname.startswith('_'):
            continue
        fpath = os.path.join(TEMPLATES_DIR, fname)
        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                tdata = json.load(f)
            if tdata.get('folder') == name:
                tdata['folder'] = new_name
                with open(fpath, 'w', encoding='utf-8') as f:
                    json.dump(tdata, f, ensure_ascii=False, indent=2)
        except (json.JSONDecodeError, IOError):
            continue

    return jsonify({'message': '文件夹重命名成功', 'folder': folder})


@app.route('/api/folders/<path:name>', methods=['DELETE'])
def api_delete_folder(name):
    """删除文件夹，里面模板变为未分类"""
    folders = load_folders()
    original_len = len(folders)
    folders = [f for f in folders if f['name'] != name]
    if len(folders) == original_len:
        return jsonify({'error': '文件夹不存在'}), 404

    save_folders(folders)

    # 把该文件夹下的模板的 folder 清空
    for fname in os.listdir(TEMPLATES_DIR):
        if fname.endswith('.json') and fname.startswith('_'):
            continue
        fpath = os.path.join(TEMPLATES_DIR, fname)
        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                tdata = json.load(f)
            if tdata.get('folder') == name:
                tdata['folder'] = ''
                with open(fpath, 'w', encoding='utf-8') as f:
                    json.dump(tdata, f, ensure_ascii=False, indent=2)
        except (json.JSONDecodeError, IOError):
            continue

    return jsonify({'message': '文件夹已删除，内部模板已移至未分类'})


@app.route('/api/templates/<path:name>/move', methods=['PUT'])
def api_move_template(name):
    """移动模板到指定文件夹"""
    fpath = get_template_path(name)
    if not os.path.exists(fpath):
        return jsonify({'error': '模板不存在'}), 404

    data = request.get_json()
    folder = data.get('folder', '').strip()

    with open(fpath, 'r', encoding='utf-8') as f:
        tdata = json.load(f)
    tdata['folder'] = folder
    tdata['updated'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    with open(fpath, 'w', encoding='utf-8') as f:
        json.dump(tdata, f, ensure_ascii=False, indent=2)

    return jsonify({'message': '模板已移动'})


# ============================================================
# API：模板管理
# ============================================================

@app.route('/api/templates', methods=['GET'])
def api_list_templates():
    """获取所有模板列表"""
    templates = load_templates_list()
    folders = load_folders()
    # 统计每个文件夹的模板数量
    for folder in folders:
        folder['count'] = sum(1 for t in templates if t.get('folder') == folder['name'])
    return jsonify({'templates': templates, 'folders': folders})


@app.route('/api/templates', methods=['POST'])
def api_create_template():
    """创建新模板"""
    data = request.get_json()
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'error': '模板名称不能为空'}), 400

    fpath = get_template_path(name)
    if os.path.exists(fpath):
        return jsonify({'error': f'模板 "{name}" 已存在'}), 409

    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    template_data = {
        'name': name,
        'created': now,
        'updated': now,
        'source_url': '',
        'xpaths': [],
        'sample_urls': [],
    }

    with open(fpath, 'w', encoding='utf-8') as f:
        json.dump(template_data, f, ensure_ascii=False, indent=2)

    return jsonify({'message': '模板创建成功', 'template': template_data}), 201


@app.route('/api/templates/<path:name>', methods=['GET'])
def api_get_template(name):
    """获取模板详情"""
    fpath = get_template_path(name)
    if not os.path.exists(fpath):
        return jsonify({'error': '模板不存在'}), 404

    with open(fpath, 'r', encoding='utf-8') as f:
        data = json.load(f)
    return jsonify(data)


@app.route('/api/templates/<path:name>', methods=['PUT'])
def api_update_template(name):
    """更新模板"""
    fpath = get_template_path(name)
    if not os.path.exists(fpath):
        return jsonify({'error': '模板不存在'}), 404

    data = request.get_json()
    with open(fpath, 'r', encoding='utf-8') as f:
        template_data = json.load(f)

    # 允许更新的字段
    for field in ('xpaths', 'source_url', 'sample_urls'):
        if field in data:
            template_data[field] = data[field]

    # 如果改了名
    new_name = data.get('new_name', '').strip()
    if new_name and new_name != name:
        new_fpath = get_template_path(new_name)
        if os.path.exists(new_fpath):
            return jsonify({'error': f'模板名 "{new_name}" 已存在'}), 409
        template_data['name'] = new_name
        fpath = new_fpath

    template_data['updated'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    with open(fpath, 'w', encoding='utf-8') as f:
        json.dump(template_data, f, ensure_ascii=False, indent=2)

    return jsonify({'message': '模板更新成功', 'template': template_data})


@app.route('/api/templates/<path:name>', methods=['DELETE'])
def api_delete_template(name):
    """删除模板"""
    fpath = get_template_path(name)
    if not os.path.exists(fpath):
        return jsonify({'error': '模板不存在'}), 404

    os.remove(fpath)
    return jsonify({'message': '模板已删除'})


# ============================================================
# API：URL 抓取 + XPath 节点展示
# ============================================================

@app.route('/api/fetch', methods=['POST'])
def api_fetch_url():
    """抓取 URL，返回扁平化的文本节点列表（含 XPath）"""
    try:
        data = request.get_json(force=True, silent=True) or {}
        url = data.get('url', '').strip()
        if not url:
            return jsonify({'error': 'URL 不能为空'}), 400

        # 补全协议
        if not url.startswith(('http://', 'https://')):
            url = 'https://' + url

        html_content, final_url, error, render_mode = fetch_page(url)
        if error:
            return jsonify({'error': f'抓取失败: {error}'}), 400

        tree = lxml_html.fromstring(html_content)
        nodes = extract_text_nodes(tree)

        # 给每个节点添加分组信息
        for node in nodes:
            node['parent_xpath'] = get_parent_xpath(node['xpath'])
            node['group_label'] = get_group_label(node['xpath'])

        return jsonify({
            'url': final_url,
            'title': tree.findtext('.//title', '').strip(),
            'node_count': len(nodes),
            'nodes': nodes,
            'render_mode': render_mode,  # 'requests' 或 'js'
        })
    except Exception as e:
        traceback.print_exc()
        return jsonify({'error': f'服务器错误: {str(e)}'}), 500


# ============================================================
# API：批量提取
# ============================================================

@app.route('/api/import-urls', methods=['POST'])
def api_import_urls():
    """从上传的文件中提取 URL（支持 docx/csv/xlsx）"""
    if 'file' not in request.files:
        return jsonify({'error': '未上传文件'}), 400
    f = request.files['file']
    if not f.filename:
        return jsonify({'error': '文件名为空'}), 400

    ext = f.filename.rsplit('.', 1)[-1].lower()
    text = ''

    if ext == 'docx':
        try:
            import docx
            doc = docx.Document(f)
            for para in doc.paragraphs:
                text += para.text + '\n'
            # 也检查表格
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        text += cell.text + '\n'
        except ImportError:
            return jsonify({'error': '服务端未安装 python-docx，无法解析 .docx'}), 500
    elif ext == 'csv':
        content = f.read().decode('utf-8-sig', errors='replace')
        text = content
    elif ext == 'xlsx':
        try:
            import openpyxl
            wb = openpyxl.load_workbook(f, read_only=True)
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    for cell in row:
                        if cell:
                            text += str(cell) + '\n'
            wb.close()
        except ImportError:
            return jsonify({'error': '服务端未安装 openpyxl，无法解析 .xlsx'}), 500
    elif ext == 'txt':
        text = f.read().decode('utf-8', errors='replace')
    else:
        return jsonify({'error': f'不支持的格式: .{ext}'}), 400

    # 提取 URL
    urls = re.findall(r'https?://[^\s<>\\"\')\]）]+', text)
    # 去重并保持顺序
    seen = set()
    unique_urls = []
    for u in urls:
        # 去掉末尾的标点
        u = re.sub(r'[,;。，；！？!?\.\s]+$', '', u)
        if u not in seen:
            seen.add(u)
            unique_urls.append(u)

    return jsonify({'urls': unique_urls})


@app.route('/api/extract', methods=['POST'])
def api_extract():
    """使用模板的 XPath 规则，从一个或多个 URL 提取文本"""
    data = request.get_json()
    template_name = data.get('template_name', '').strip()
    urls = data.get('urls', [])

    if not template_name:
        return jsonify({'error': '请指定模板'}), 400

    if isinstance(urls, str):
        urls = [u.strip() for u in urls.split('\n') if u.strip()]

    if not urls:
        return jsonify({'error': '请输入至少一个 URL'}), 400

    # 补全协议
    urls = [u if u.startswith(('http://', 'https://')) else f'https://{u}' for u in urls]

    # 加载模板
    fpath = get_template_path(template_name)
    if not os.path.exists(fpath):
        return jsonify({'error': f'模板 "{template_name}" 不存在'}), 404

    with open(fpath, 'r', encoding='utf-8') as f:
        template = json.load(f)

    xpaths = template.get('xpaths', [])
    if not xpaths:
        return jsonify({'error': '模板中没有 XPath 规则，请先配置'}), 400

    # 逐个 URL 提取
    all_results = []
    errors = []

    for i, url in enumerate(urls):
        # 批量爬取时，每个 URL 之间随机延迟 2~5 秒
        if i > 0:
            random_delay(2, 5)

        html_content, final_url, error, _ = fetch_page(url)
        if error:
            errors.append({'url': url, 'error': error})
            continue

        extracted = extract_by_xpaths(html_content, xpaths)
        all_results.append({
            'url': final_url,
            'title': '',
            'texts': extracted,
            'text_count': len(extracted),
        })

    # 保存到输出文件（文件名只保留安全字符）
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

    return jsonify({
        'template_name': template_name,
        'total_urls': len(urls),
        'success_count': len(all_results),
        'error_count': len(errors),
        'total_texts': sum(r['text_count'] for r in all_results),
        'results': all_results,
        'errors': errors,
        'output_file': output_filename,
    })


# ============================================================
# API：导出下载
# ============================================================

@app.route('/api/download/<filename>')
def api_download(filename):
    """下载提取结果文件"""
    # 安全校验文件名，防止路径遍历
    safe_name = os.path.basename(filename)
    filepath = os.path.join(OUTPUT_DIR, safe_name)
    if not os.path.exists(filepath):
        return jsonify({'error': '文件不存在'}), 404
    return send_from_directory(OUTPUT_DIR, safe_name, as_attachment=True)


# ============================================================
# API：XPath 合并
# ============================================================

@app.route('/api/merge-xpaths', methods=['POST'])
def api_merge_xpaths():
    """合并 XPath 列表，去掉不必要的序号索引"""
    data = request.get_json()
    xpaths = data.get('xpaths', [])
    if not xpaths:
        return jsonify({'merged': [], 'original_count': 0, 'merged_count': 0})

    merged = merge_xpaths(xpaths)
    return jsonify({
        'merged': merged,
        'original_count': len(xpaths),
        'merged_count': len(merged),
    })




# ============================================================
# 全局异常处理：确保所有错误都返回 JSON
# ============================================================

@app.errorhandler(Exception)
def handle_error(e):
    return jsonify({'error': f'服务器内部错误: {str(e)}'}), 500


# ============================================================
# 全局错误处理（确保所有错误都返回 JSON 而非 HTML）
# ============================================================

@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(405)
@app.errorhandler(500)
def handle_error(e):
    return jsonify({'error': str(e)}), getattr(e, 'code', 500)


@app.errorhandler(Exception)
def handle_exception(e):
    traceback.print_exc()
    return jsonify({'error': f'服务器内部错误: {str(e)}'}), 500


# ============================================================
# 启动
# ============================================================

if __name__ == '__main__':
    print('=' * 50)
    print('  Web Text Extractor')
    print('  访问 http://127.0.0.1:5001')
    print('=' * 50)
    app.run(debug=True, port=5001)
