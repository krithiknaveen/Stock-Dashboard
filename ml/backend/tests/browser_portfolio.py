"""Optional browser smoke: run on disposable data directory, offline, no admin token."""
import os
from playwright.sync_api import sync_playwright,expect
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or None,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(os.getenv('SMOKE_URL','http://127.0.0.1:8000')+'/#paper',timeout=10000)
    expect(page.locator('#pp-summary')).to_contain_text('10,00,000.00');f=page.locator('#pp-form');f.locator('[name=symbol]').fill('INFY.NS');f.locator('[name=quantity]').fill('10');f.locator('[name=price]').fill('100');f.get_by_role('button',name='Record virtual fill').click();expect(page.locator('#pp-trades')).to_contain_text('INFY.NS')
    page.get_by_role('link',name='Learn',exact=True).click();expect(page.locator('#learn-status')).to_contain_text('0 of 12');page.locator('#lesson-list article').first.get_by_text('Company ownership').click();page.locator('#lesson-list article').first.get_by_role('button').click();expect(page.locator('#learn-status')).to_contain_text('1 of 12');page.get_by_role('link',name='My portfolio').click();expect(page.locator('#pf-summary')).to_contain_text('Remaining cost basis');expect(page.locator('#pf-holdings')).to_contain_text('No records yet.')
    page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');assert not errors,errors
    browser.close();print('Portfolio browser smoke passed')
