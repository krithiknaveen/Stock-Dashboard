"""Actual browser smoke test against disposable local server or deployed HTTPS site.
Set SMOKE_URL, SMOKE_EMAIL and SMOKE_PASSWORD for an existing test account.
Never run against an account with real holdings; creates a watchlist entry.
"""
import os
from playwright.sync_api import sync_playwright,expect
url=os.getenv('SMOKE_URL','http://127.0.0.1:8000').rstrip('/')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or None,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(url+'/',timeout=15000);expect(page.get_by_role('heading',name='Sign in')).to_be_visible()
    page.get_by_label('Email').fill(os.environ['SMOKE_EMAIL']);page.get_by_label('Password').fill(os.environ['SMOKE_PASSWORD']);page.get_by_role('button',name='Sign in').click()
    expect(page.get_by_role('heading',name='Market overview')).to_be_visible(timeout=15000)
    expect(page.locator('#banner')).not_to_contain_text('Connecting to data service',timeout=15000)
    page.get_by_role('link',name='Watchlist & alerts').click();page.locator('#wl-form [name=symbol]').fill('INFY.NS');page.locator('#wl-form [name=note]').fill('Browser test');page.locator('#wl-form button').click();expect(page.locator('#wl-table')).to_contain_text('INFY.NS')
    page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.get_by_role('button',name='Sign out').click();expect(page.get_by_role('heading',name='Sign in')).to_be_visible();assert not errors,errors
    browser.close();print('Authenticated browser smoke passed')
