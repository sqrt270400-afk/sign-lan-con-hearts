"""Exercise actual video decoding, local inference and camera lifecycle with Chromium test media."""
from pathlib import Path
import sys
from web_flow import local_server
from playwright.sync_api import sync_playwright

dest = Path(sys.argv[1]) if len(sys.argv)>1 else None
root = Path(__file__).resolve().parent.parent
def shot(page, name):
    if dest:
        dest.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=dest/(name+'.png'))

with local_server() as (url,_), sync_playwright() as pw:
    browser = pw.chromium.launch(args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream'])
    page = browser.new_page(viewport={'width':1440,'height':910})
    errors = []
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(url+'/#dual-screen')
    page.wait_for_selector('#consent-modal.open')
    shot(page,'home')
    for width in (390,320,768,915,1024,1280):
        page.set_viewport_size({'width':width,'height':820})
        assert page.locator(".main-content").evaluate("e=>e.scrollWidth<=e.clientWidth+1"),width
        if width in (390,1280):shot(page,'home'+str(width))
    page.set_viewport_size({'width':1440,'height':910})
    page.locator('#btn-consent-decline').click()
    page.wait_for_selector('#consent-modal.open', state='hidden')
    video=page.locator('video#hidden-camera-video')
    def check(trigger):
        with page.expect_response('**/api/ai/vision-recognize',timeout=35000) as resp:
            trigger()
        r=resp.value
        assert r.ok,r.text()
        data=r.json()['data']
        print(data['model'],data['top3'],flush=True)
        assert len(data['top3'])==3 and 0<=data['confidence']<=1
        page.wait_for_function("()=>document.getElementById('vision-letter').textContent!=='?'")
    for sample in ('doctor','help'):
        print('import',sample,flush=True)
        with page.expect_file_chooser() as picker:
            page.click('#import-video')
        check(lambda:picker.value.set_files(root/'test'/(sample+'.mp4')))
        video.evaluate('v=>v.pause()')
        assert video.evaluate("v=>v.videoWidth>0 && v.src.startsWith('blob:')")
        check(lambda:video.evaluate("v=>{v.currentTime=v.duration/2}"))
        check(lambda:page.click('#btn-vision-recognize'))
        shot(page,'import-'+sample)
        page.click('#release-video')
        assert page.inner_text('#vision-letter')=='?'
        check(lambda:page.click('[data-sample="'+sample+'"]'))
        page.wait_for_function("()=>document.getElementById('hidden-camera-video').ended",timeout=7000)
        match=page.inner_text('#motion-result')
        print('motion',sample,match,flush=True)
        assert ('医生' if sample=='doctor' else '帮助') in match,match
        page.click('#release-video')
        page.wait_for_function("()=>document.getElementById('motion-result').textContent==='等待连续画面'")
    page.click('#btn-camera-toggle')
    check(lambda:page.click('#btn-consent-device'))
    page.evaluate('window.testTrack=document.querySelector("video#hidden-camera-video").srcObject.getVideoTracks()[0]')
    assert page.evaluate('testTrack.readyState')=='live'
    page.click('[data-view="privacy-audit"]')
    assert page.evaluate('testTrack.readyState')=='ended'
    page.click('[data-view="dual-screen"]')
    page.evaluate("() => { navigator.mediaDevices.getUserMedia=()=>Promise.reject(new DOMException('denied','NotAllowedError')); }")
    page.click('#btn-camera-toggle')
    page.click('#btn-consent-device')
    page.wait_for_function("()=>document.getElementById('vision-status').textContent==='未获摄像头权限'")
    assert video.is_hidden()
    assert page.request.get(url+'/api/samples/not-a-sample').status==404
    assert not errors,errors
    browser.close()
    print('PASS import + seek controls + two HTTP samples + fake camera + stop + denial')
