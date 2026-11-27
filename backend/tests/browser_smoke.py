"""Optional real-browser smoke test. Run against local server; use only demo credentials."""
import os
from playwright.sync_api import sync_playwright, expect
URL=os.getenv('SMOKE_URL','http://127.0.0.1:8000')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or None, args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(URL);page.locator('#q-NIFTY').wait_for();assert 'DEMO MODE' in page.locator('#banner').inner_text()
    assert page.locator('#india .quote').count()==7
    page.get_by_role('button',name='Losers').click();assert page.locator('#movers tbody tr').count()>0
    page.get_by_role('button',name='Beginner mode').click();assert page.locator('#q-NIFTY .pro-only').is_visible()
    page.get_by_role('button',name='Toggle dark or light theme').click();assert page.locator('body').evaluate("el=>el.classList.contains('light')")
    page.keyboard.press('Control+k');page.locator('#search').fill('NIFTY 50');page.locator('#results button').first.click();expect(page.locator('#q-NIFTY')).to_be_focused() 
    page.get_by_role('link',name='API settings').click();page.locator('#providers article').first.wait_for();assert page.locator('#providers article').count()==16
    up=page.locator('#providers article').filter(has=page.get_by_role('heading',name='Upstox',exact=True));up.get_by_role('button',name='Test connection').click();expect(up.locator('.message')).to_contain_text('missing')
    page.get_by_role('link',name='Quick start').click();assert page.get_by_role('heading',name='Your first steps').is_visible()
    page.get_by_role('link',name='Market overview').click();page.get_by_role('button',name='Toggle dark or light theme').click();page.get_by_role('button',name='Pro mode').click()
    if os.getenv('SMOKE_SCREENSHOT'):page.screenshot(path=os.environ['SMOKE_SCREENSHOT'],full_page=True)
    page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');page.get_by_role('button',name='Open navigation').click();page.get_by_role('link',name='API settings').click();assert page.get_by_role('heading',name='API settings').is_visible();assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');assert not errors,errors
    browser.close();print('Browser smoke passed: desktop/mobile, search, theme, mode, movers, settings and guide; no JS exceptions.')
