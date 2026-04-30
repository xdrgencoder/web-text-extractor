"""临时脚本：爬取央视网页面文本 + XPath，输出到文件"""
import sys
sys.path.insert(0, '.')

import requests
import random
import re
from lxml import html as lxml_html

try:
    from playwright.sync_api import sync_playwright
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False
    print("=" * 50)
    print("⚠️ 警告: Playwright 未安装！")
    print("请在 PyCharm 终端执行: pip install playwright")
    print("=" * 50)

url = "https://news.cctv.com/2026/04/12/ARTIpLbmAJPfUXlLgb6BPUg2260412.shtml?spm=C94212.P4YnMod9m2uD.ENPMkWvfnaiV.24"

def get_xpath(element):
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

SKIP_TAGS = {'script', 'style', 'noscript', 'svg', 'path', 'meta', 'link'}

def count_nodes(tree):
    """计算有效节点数"""
    count = 0
    for el in tree.iter():
        if not isinstance(el.tag, str) or el.tag.lower() in SKIP_TAGS:
            continue
        texts = []
        if el.text and el.text.strip(): texts.append(el.text.strip())
        for c in el:
            if c.tail and c.tail.strip(): texts.append(c.tail.strip())
        combined = ' '.join(texts).strip()
        if combined and len(combined) >= 5:
            count += 1
    return count

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'

# ========== 第1步: requests 抓取 ==========
print("第1步: requests 抓取...")
headers = {
    'User-Agent': UA,
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    'Accept-Encoding': 'gzip, deflate',
}
resp = requests.get(url, headers=headers, timeout=20)
resp.encoding = resp.apparent_encoding
html_text = resp.text
tree = lxml_html.fromstring(html_text)
req_nodes = count_nodes(tree)
print(f"  requests 得到 {req_nodes} 个节点")

# ========== 第2步: 判断是否需要 Playwright ==========
mode = 'requests'
if req_nodes < 20 and HAS_PLAYWRIGHT:
    print(f"  节点数 < 20，切换 Playwright Edge...")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel='msedge', headless=True, args=['--no-sandbox'])
        except:
            browser = p.chromium.launch(headless=True)
        context = browser.new_context(user_agent=UA, viewport={'width': 1366, 'height': 768}, locale='zh-CN')
        page = context.new_page()
        page.route('**/*.{png,jpg,jpeg,gif,svg,ico,webp,woff,woff2,ttf,eot,mp4,mp3}', lambda route: route.abort())
        page.goto(url, timeout=30000, wait_until='domcontentloaded')
        try:
            page.wait_for_load_state('networkidle', timeout=3000)
        except:
            pass
        html_text = page.content()
        browser.close()
    tree = lxml_html.fromstring(html_text)
    js_nodes = count_nodes(tree)
    print(f"  Playwright 得到 {js_nodes} 个节点")
    if js_nodes > req_nodes:
        mode = 'Playwright Edge'

# ========== 第3步: 提取全部节点 ==========
title = tree.findtext('.//title', '').strip()
output_lines = []
output_lines.append(f"URL: {url}")
output_lines.append(f"抓取模式: {mode}")
output_lines.append(f"标题: {title}")
output_lines.append("")

seen = set()
count = 0
for el in tree.iter():
    if not isinstance(el.tag, str) or el.tag.lower() in SKIP_TAGS:
        continue
    texts = []
    if el.text and el.text.strip(): texts.append(el.text.strip())
    for c in el:
        if c.tail and c.tail.strip(): texts.append(c.tail.strip())
    combined = ' '.join(texts).strip()
    if not combined or len(combined) < 5:
        continue
    key = combined[:100]
    if key in seen:
        continue
    seen.add(key)
    count += 1
    xpath = get_xpath(el)
    output_lines.append(f"[{count}] <{el.tag}> ({len(combined)}字)")
    output_lines.append(f"    XPath: {xpath}")
    output_lines.append(f"    {combined}")
    output_lines.append("")

output_lines.append(f"共 {count} 个有效节点")

output_path = r'C:\Users\21996\PyCharmMiscProject\web-text-extractor\crawl_result.txt'
with open(output_path, 'w', encoding='utf-8') as f:
    f.write('\n'.join(output_lines))

print(f"\n完成！共 {count} 个节点，已保存到: {output_path}")
