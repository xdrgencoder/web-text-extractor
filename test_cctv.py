"""临时测试脚本：从央视网首页找真实链接，然后用 fetch_page 测试"""
import requests
from lxml import html as lxml_html
import sys
sys.path.insert(0, '.')
from app import fetch_page

# 1. 从首页找新闻链接
resp = requests.get('https://news.cctv.com/', headers={
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
}, timeout=20)
resp.encoding = resp.apparent_encoding
tree = lxml_html.fromstring(resp.text)
all_links = tree.xpath('//a/@href')
news_links = [l for l in all_links if 'ARTI' in l]

print(f"找到 {len(news_links)} 个新闻链接")
if not news_links:
    print("用其他链接:")
    for l in all_links[:20]:
        if l.startswith('http'):
            print(f"  {l}")

# 2. 取第一个测试
if news_links:
    test_url = news_links[0]
    if not test_url.startswith('http'):
        test_url = 'https://news.cctv.com' + test_url
    print(f"\n测试链接: {test_url}")
    html, url, err, mode = fetch_page(test_url)
    print(f"模式: {mode}")
    print(f"错误: {err}")
    if html:
        t = lxml_html.fromstring(html)
        title = t.findtext('.//title', '')
        print(f"标题: {title}")
        nodes = []
        for el in t.iter():
            if isinstance(el.tag, str) and el.tag not in ('script','style','noscript','svg','path','meta','link'):
                texts = []
                if el.text and el.text.strip(): texts.append(el.text.strip())
                for c in el:
                    if c.tail and c.tail.strip(): texts.append(c.tail.strip())
                combined = ' '.join(texts).strip()
                if combined and len(combined) >= 5:
                    nodes.append(combined)
        print(f"节点数: {len(nodes)}")
        for n in nodes[:5]:
            print(f"  {n[:80]}")
