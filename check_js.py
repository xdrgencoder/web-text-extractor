import asyncio
from playwright.async_api import async_playwright

async def check():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel='msedge')
        page = await browser.new_page()
        failed = []
        page.on('requestfailed', lambda req: failed.append(f'FAILED: {req.url}'))
        # 监听所有响应
        responses = []
        page.on('response', lambda resp: responses.append(f'{resp.status} {resp.url}') if resp.status != 200 else None)
        await page.goto('http://localhost:5001/', wait_until='networkidle')
        await page.wait_for_timeout(3000)
        await browser.close()
        if failed:
            print('Failed requests:')
            for f in failed:
                print(f'  {f}')
        if responses:
            print('Non-200 responses:')
            for r in responses:
                print(f'  {r}')
        if not failed and not responses:
            print('All requests OK')

asyncio.run(check())
