"""诊断脚本 - 查看各网站实际页面结构"""
import asyncio, re, sys, os
from pathlib import Path
os.chdir(Path(__file__).resolve().parent.parent)
from playwright.async_api import async_playwright

async def diagnose():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=[
            '--disable-blink-features=AutomationControlled','--no-sandbox',
            '--disable-dev-shm-usage',
        ])
        ctx = await browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            user_agent='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36',
            locale='en-US',
        )

        # Test Alibaba
        print('=== ALIBABA ===')
        page = await ctx.new_page()
        try:
            await page.goto('https://www.alibaba.com/trade/search?searchText=RTX+5090',
                          wait_until='domcontentloaded', timeout=30000)
            await page.wait_for_timeout(5000)
            content = await page.content()

            for sel in ['[class*="card"]', '[class*="product"]', '[class*="offer"]',
                         '[class*="item"]', 'a[href*="product"]', '[class*="list"]',
                         '[class*="grid"]', 'h2', 'h3']:
                try:
                    count = await page.evaluate(f'document.querySelectorAll(\"{sel}\").length')
                    if count > 0:
                        print(f'  {sel}: {count}')
                except: pass

            # Find price-like content
            for pattern in [r'\$\d[\d,]*\.?\d*', r'US\s*\$\d', r'price', r'Price']:
                matches = re.findall(pattern, content)
                if matches:
                    print(f'  pattern "{pattern}": {len(matches)} matches, sample: {matches[:5]}')

            # Check if RTX or 5090 appears
            for text in ['RTX', '5090', 'NVIDIA', 'GeForce']:
                c = content.count(text)
                if c > 0:
                    print(f'  "{text}": {c} occurrences')

            # Look at page title
            title = await page.title()
            print(f'  Page title: {title[:200]}')

            # Check if we got blocked
            if 'captcha' in content.lower() or 'verify' in content.lower():
                print('  WARNING: Possible CAPTCHA/bot detection!')
        except Exception as e:
            print(f'  Error: {e}')
        finally:
            await page.close()

        # Test Newegg
        print()
        print('=== NEWEGG ===')
        page = await ctx.new_page()
        try:
            await page.goto('https://www.newegg.com/p/pl?d=RTX+5090',
                          wait_until='domcontentloaded', timeout=30000)
            await page.wait_for_timeout(3000)
            content = await page.content()

            for sel in ['.item-cell', '[class*="item"]', '[class*="product"]',
                         '.price-current', 'a[title]', '[class*="title"]', '[class*="card"]']:
                try:
                    count = await page.evaluate(f'document.querySelectorAll(\"{sel}\").length')
                    if count > 0:
                        print(f'  {sel}: {count}')
                except: pass

            for pattern in [r'\$\d[\d,]*\.?\d*', r'price', r'Price', r'RTX', r'5090']:
                matches = re.findall(pattern, content)
                if matches:
                    print(f'  pattern "{pattern}": {len(matches)} matches, sample: {matches[:3]}')

            title = await page.title()
            print(f'  Page title: {title[:200]}')

            if 'captcha' in content.lower() or 'verify' in content.lower():
                print('  WARNING: Possible CAPTCHA/bot detection!')

        except Exception as e:
            print(f'  Error: {e}')
        finally:
            await page.close()

        await browser.close()

asyncio.run(diagnose())
