import os, sys, json
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from test_v060 import V060
import app as m
import v6 as v
from playwright.sync_api import sync_playwright
T=V060();T.setUp();artist,albums,lid=T.services()
original=lid
def mock_lid(cfg,path,method='GET',params=None,data=None):
    if path=='history':return {'totalRecords':0,'records':[]}
    if path=='artist' and method=='GET':return [artist]
    return original(cfg,path,method,params,data)
root=Path(T.tmp.name)/'soul';root.mkdir();(root/'search_attempts.json').write_text(json.dumps({'11':{'attempts':5,'last_failed':'2026-01-01T00:00:00'}}))
try:
    with patch.dict(os.environ,{'SOULARR_DATA_DIR':str(root)}),patch.multiple(m,lid=mock_lid,nav_health=lambda c:{'connected':True},public_metadata=lambda *a,**kw:{},nav_user_call=lambda *a,**kw:{'scanStatus':{'scanning':False,'count':100}}):
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
            page=b.new_page(viewport={'width':1920,'height':950});page.set_default_timeout(10000)
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            def backend(route):
                req=route.request;url=urlsplit(req.url)
                if url.hostname!='requestarr.test':route.abort();return
                res=T.client.request(req.method,url.path+('?' + url.query if url.query else ''),headers={k:val for k,val in req.headers.items() if k.lower() not in ('cookie','host','content-length')},content=req.post_data_buffer,follow_redirects=False)
                headers=dict(res.headers);headers.pop('content-encoding',None);headers.pop('content-length',None)
                route.fulfill(status=res.status_code,headers=headers,body=res.content)
            page.route('**/*',backend);page.on('dialog',lambda d:d.accept());page.add_init_script("localStorage.setItem('mr-theme', JSON.stringify('midnight'))");page.goto('http://requestarr.test/')
            nav=lambda name:page.locator('#nav').get_by_role('button',name=name,exact=True)
            nav('Music Stack').click();page.get_by_text('Wanted breakdown',exact=True).wait_for()
            assert page.evaluate('''() => {const mast=document.querySelector('.mast').getBoundingClientRect(); const nav=document.querySelector('#nav'); return getComputedStyle(nav).flexWrap==='nowrap' && nav.scrollWidth<=nav.clientWidth+1 && [...nav.querySelectorAll('.v6-navrow')].every(r=>{const box=r.getBoundingClientRect();return box.left>=mast.left && box.right<=mast.right && box.width>100;})}'''), 'sidebar overflow/wrapped columns'
            if '--screenshots' in sys.argv:page.screenshot(path=str(ROOT.parent/'music-requestarr-v0.6.1-sidebar-preview.png'),full_page=False)
            nav('Wanted management').click();page.get_by_text('Artists with wanted releases',exact=True).wait_for();page.get_by_role('button',name='Set monitoring to None').click();page.get_by_role('button',name='Restore monitoring').wait_for()
            assert not artist['monitored']
            page.get_by_role('button',name='Restore monitoring').click();page.get_by_role('button',name='Set monitoring to None').wait_for()
            assert artist['monitored']
            nav('Music Tagger / Singles').click();page.get_by_text('Missed singles',exact=True).wait_for()
            nav('Issue center').click();page.get_by_text('File issues',exact=True).wait_for()
            nav('Automation rules').click();page.get_by_role('button',name='Save automation rules').wait_for();page.get_by_label('Failed attempts before review').fill('8');page.get_by_role('button',name='Save automation rules').click();page.get_by_text('Rules saved',exact=True).wait_for()
            assert v.settings()['failure_limit']==8
            nav('System logs').click();page.get_by_role('heading',name='Lidarr history').wait_for()
            page.set_viewport_size({'width':390,'height':844});page.get_by_role('button',name='Menu').click();nav('Music Stack').click();page.get_by_text('Wanted breakdown',exact=True).wait_for()
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'mobile horizontal overflow'
            if '--screenshots' in sys.argv:
                page.get_by_role('button',name='Menu').click();page.screenshot(path=str(ROOT.parent/'music-requestarr-v0.6.1-mobile-preview.png'),full_page=False)
            assert not errors,errors
            print('V0.6 browser smoke passed: navigation, monitoring to None and restore, singles, issue center, settings, logs, mobile layout.')
            b.close()
finally:T.tearDown()
