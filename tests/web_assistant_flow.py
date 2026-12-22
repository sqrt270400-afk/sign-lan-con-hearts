"""Test actual loopback AI, editing, cancellation and the seven web views, with disposable settings."""
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright
from web_flow import local_server

def verify(url, browser, dest=None):
    page=browser.new_page(viewport={"width":1440,"height":900})
    errors=[]
    submits=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:submits.append(r.post_data_json) if r.url.endswith('/assistant/answer') else None)
    page.set_default_timeout(8000)
    page.goto(url+'/#dual-screen')
    page.wait_for_selector('#consent-modal.open')
    page.wait_for_selector('[data-ai-task=ask]',state='attached')
    page.click('#btn-consent-decline')
    page.wait_for_selector('#consent-modal.open',state='hidden')
    nav=lambda k:page.locator('[data-view="'+k+'"]').click()
    def shot(name):
        if dest is not None:
            dest.mkdir(exist_ok=True,parents=True)
            page.mouse.move(2,2)
            page.wait_for_timeout(220)
            page.screenshot(path=dest/(name+'.png'))
    field=page.locator('#ai-question')
    def answer():
        page.wait_for_function("()=>document.querySelector('#ai-status').textContent.includes('回答已生成')",timeout=75000)
        text=page.locator('#ai-messages article:last-of-type p:last-of-type').inner_text()
        assert text and "正在本机生成" not in text
        print("reply",submits[-1]['task'],len(text),page.locator('#ai-messages article:last-of-type small').inner_text(),flush=True)
    views=['dual-screen','text-to-sign','triage-policy','anti-hallucination','dialect-studio','privacy-audit','ollama-config']
    for view in views:
        nav(view)
        page.keyboard.press('F2')
        page.wait_for_selector('#ai-drawer[open]')
        assert page.locator('#ai-import').is_hidden()==(view in views[-2:])
        page.click('#ai-inspire')
        assert field.input_value()
        page.click('#ai-new')
        page.keyboard.press("Escape")
        page.wait_for_selector('#ai-drawer',state='hidden')
    nav('text-to-sign')
    page.fill('#staff-spoken-input','请到二楼，不要去一楼。')
    page.keyboard.press('Control+k')
    page.click('#ai-import')
    assert field.input_value()=='请到二楼，不要去一楼。'
    shot('drawer')
    page.click('#ai-expand')
    assert field.input_value()=='请到二楼，不要去一楼。' and not submits
    assert page.locator('#ai-tools button').count()==8
    page.click('#ai-new')
    shot('hub')
    assert page.locator('#ai-question').is_visible()
    page.click('#ai-back')
    assert page.input_value('#staff-spoken-input')=='请到二楼，不要去一楼。'
    page.click('#view-text-to-sign [data-quick-ai=plain]')
    assert page.input_value('#ai-select')=='plain'
    page.click('#ai-close')
    nav('ai-hub')
    page.click('#ai-new')
    for k in ('ask','clarify','plain','reverse','rehearse','dialect','compare','reply'):
        page.click('[data-ai-task='+k+']')
        page.fill('#ai-question',page.request.get(url+'/api/assistant/tasks').json()['tasks'][len([m for m in submits if not m['history']])]['example'])
        page.keyboard.press('Control+Enter')
        answer()
        assert submits[-1]['task']==k and not submits[-1]['history'] and submits[-1]['local_only']
        if k=='ask':
            page.fill('#ai-question','可以说得更简短一点吗？')
            page.click('#ai-send')
            answer()
            assert len(submits[-1]['history'])==1
            shot('answer')
    page.fill('#ai-question','我想请图书馆管理员帮我找书，怎么开口？')
    page.click('#ai-send')
    page.click('#ai-send')
    assert page.inner_text('#ai-status').startswith("已停止")
    page.click('#ai-new')
    assert page.locator('#ai-messages article').count()==0
    assert not field.input_value()
    for width,height in [(1920,1080),(1280,720),(1024,768),(390,844),(320,740)]:
        page.set_viewport_size(dict(width=width,height=height))
        for view in ['dual-screen','text-to-sign','triage-policy','ai-hub']:
            nav(view)
            assert page.locator('.main-content').evaluate('e=>e.scrollWidth<=e.clientWidth+1'),(width,view)
            if width!=320:shot(view+str(width))
        print('width',width,'no horizontal overflow',flush=True)
    assert not errors,errors
    page.close()
    print('PASS: eight tasks, follow-up, seven drawers, manual import, stop, clear, layout')

if __name__=='__main__':
    with local_server() as (url,_),sync_playwright() as pw:
        browser=pw.chromium.launch()
        verify(url,browser,Path(sys.argv[1]) if len(sys.argv)>1 else None)
        browser.close()
