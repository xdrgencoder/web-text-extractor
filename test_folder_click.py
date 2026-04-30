import asyncio
from playwright.async_api import async_playwright

async def test():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel='msedge')
        page = await browser.new_page()
        
        # 监听控制台错误
        errors = []
        page.on('console', lambda msg: errors.append(f'{msg.type}: {msg.text}') if msg.type == 'error' else None)
        page.on('pageerror', lambda err: errors.append(f'PageError: {err}'))
        
        await page.goto('http://localhost:5001/', wait_until='networkidle')
        await page.wait_for_timeout(2000)
        
        # 看看有没有文件夹
        folders = await page.query_selector_all('[data-action="open-folder"]')
        print(f'Found {len(folders)} folder items')
        
        if len(folders) > 0:
            # 获取第一个文件夹的名称
            name = await folders[0].get_attribute('data-name')
            print(f'First folder name: {name}')
            
            # 点击文件夹
            await folders[0].click()
            await page.wait_for_timeout(1000)
            
            # 检查 currentFolder 是否通过面包屑更新了
            bc_text = await page.inner_text('#breadcrumb')
            print(f'Breadcrumb after click: {bc_text}')
            
            if errors:
                print('Errors:')
                for e in errors:
                    print(f'  {e}')
        else:
            print('No folders found on page')
            # 打印页面内容看看
            content = await page.inner_text('#templateList')
            print(f'Template list content: {content[:500]}')
        
        await browser.close()

asyncio.run(test())
