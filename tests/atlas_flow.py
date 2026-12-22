"""Local user flows: plates, accessibility, model warmup and six service shortcuts."""
import sys
from pathlib import Path
from web_flow import local_server
from playwright.sync_api import sync_playwright

def run(page,url,out):
    errors=[]
    sends=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('response',lambda r:errors.append(r.url) if r.status>=400 else None)
    page.on('request',lambda r:sends.append(r.url) if '/assistant/answer' in r.url or '/assistant/warm' in r.url else None)
    page.goto(url+'/#dual-screen')
    page.wait_for_selector('#consent-modal.open')
    page.click('#collection summary')
    page.wait_for_function('()=>document.querySelector("#plant").naturalWidth===1200')
    def shot(n):
        if out:
            page.mouse.move(1,1)
            page.screenshot(path=out/(n+'.png'))
    for width in [1440,1280,1024,976,920,915,802,768,390,320]:
        page.set_viewport_size(dict(width=width,height=720 if width==1280 else 900))
        page.wait_for_function("()=>document.querySelector('#plant').clientHeight>0", timeout=2500)
        rect=page.locator('#plant').bounding_box()
        print('plate',width,round(rect['width']),round(rect['height']))
        assert rect['width']>128 and rect['height']>125
        assert page.locator('.main-content').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        if width in [390,1440,1280,1024]:shot('plate'+str(width))
    page.set_viewport_size(dict(width=1440,height=900))
    page.click('#plate-detail')
    assert page.locator('.hand.detail').count()==1
    page.click('#plate-prev')
    assert page.inner_text('#plate-cn')=='垂柳'
    assert page.locator('#plate-prev:focus').count()==1
    assert page.locator('.hand.detail').count()==0
    page.click('#plate-next')
    assert page.inner_text('#plate-cn')=='铁线蕨'
    for q in ('银杏','gINKGO','银杏科'):
        page.fill('#plate-search',q)
        assert page.locator('#plate-list li:visible').count()==1
    page.click('#plate-list li:visible button')
    assert page.inner_text('#plate-cn')=='银杏'
    page.wait_for_function('()=>document.querySelector("#plant").naturalWidth===1200')
    shot('ginkgo')
    page.fill('#plate-search','xxx')
    assert '无匹配' in page.inner_text('#plate-count')
    page.click('#plate-clear')
    assert page.locator('#plate-list li:visible').count()==3
    assert not sends,sends
    actions=page.locator('.ai-purpose-bar button[data-quick-ai]')
    assert actions.count()==6
    for b in actions.all():
        route=b.evaluate("e=>e.closest('.view-section').id.slice(5)")
        page.click('[data-view='+route+']')
        b.click()
        assert page.input_value('#ai-select')==b.get_attribute('data-quick-ai')
        assert page.input_value('#ai-question')==''
        page.click('#ai-close')
    assert len(sends)==1 and sends[0].endswith('/warm'),sends
    assert not errors,errors
    print('PASS plates, focus, filters, six contextual modes, no auto-submit')

if __name__=='__main__':
    out=Path(sys.argv[1]) if len(sys.argv)>1 else None
    with local_server() as (url,_), sync_playwright() as pw:
        browser=pw.chromium.launch()
        try:run(browser.new_page(viewport=dict(width=1440,height=900)),url,out)
        finally:browser.close()
