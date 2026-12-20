import asyncio,sys
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch(); pg=await b.new_page(viewport={'width':1080,'height':1920})
        for src,dst in [('1','1_jeju_fare_heatmap'),('2','2_cheapest_dates'),('3','3_key_takeaways')]:
            await pg.goto(f'file:///home/claude/fb/reports/2026-12-20/{src}.html'); await pg.wait_for_timeout(400)
            h=await pg.evaluate('document.body.scrollHeight'); print(dst,h)
            await pg.screenshot(path=f'/home/claude/fb/reports/2026-12-20/{dst}.png')
        await b.close()
asyncio.run(main())
