"""Optional interactive browser smoke; start server in offline demo mode first."""
import os
from playwright.sync_api import sync_playwright,expect
with sync_playwright() as p:
 browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or None,args=['--no-sandbox'])
 page=browser.new_page(viewport={'width':1440,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 page.goto(os.getenv('SMOKE_URL','http://127.0.0.1:8000'));page.get_by_role('link',name='Stock research').click()
 expect(page.locator('#stock-quality')).to_contain_text('Demo');expect(page.locator('#profile-source')).to_contain_text('Unavailable');expect(page.locator('#chart-readout')).to_contain_text('RSI')
 assert page.locator('#research-chart').evaluate('c=>c.width>100 && c.height>100')
 page.get_by_role('button',name='Zoom +',exact=True).click();page.locator('#research-chart').focus();page.keyboard.press('ArrowLeft');page.get_by_role('button',name='Reset',exact=True).click()
 page.get_by_role('button',name='5m',exact=True).click();expect(page.locator('#stock-source')).to_contain_text('5m bars');page.get_by_label('VWAP',exact=True).check()
 page.get_by_role('button',name='Load peers').click();expect(page.locator('#peer-note')).to_contain_text('tracked catalog');expect(page.locator('#peer-table')).to_contain_text('NTPC')
 page.locator('#research-symbol').fill('INFY.NS');page.get_by_role('button',name='Research stock').click();expect(page.locator('#stock-ticker')).to_have_text('INFY.NS');expect(page.locator('#stock-name')).to_contain_text('Infosys')
 page.get_by_role('button',name='Toggle dark or light theme').click();page.set_viewport_size({'width':390,'height':844});expect(page.locator('#research-chart')).to_be_visible();assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');assert not errors,errors
 if os.getenv('SMOKE_SCREENSHOT'):page.screenshot(path=os.environ['SMOKE_SCREENSHOT'],full_page=True)
 browser.close();print('Research browser smoke passed')
