"""Browser regression for actual rendered sidebar and non-blank artwork fallbacks."""
import os,sys,struct,zlib
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import test_portal
import app as m
MID,MID2=test_portal.MID,test_portal.MID2
MID3='c5410e05-c5d7-43ba-88f9-377a34368c6c'
T=test_portal.PortalTest();T.setUp();T.setup_portal()
artists=[
 {'artistName':'Scott Photo','foreignArtistId':MID,'images':[{'remoteUrl':'https://assets.fanart.tv/fanart/music/test.jpg'}]},
 {'artistName':'Scott Release','foreignArtistId':MID2},
 {'artistName':'Scott No Art','foreignArtistId':MID3}]
orig=T.fake.lid
def lid(cfg,path,method='GET',params=None,data=None):
    if path=='artist/lookup':return artists
    if path in ('queue','history','wanted/missing'):return {'totalRecords':0,'records':[]}
    return orig(cfg,path,method,params,data)
def solid_png(rgb):
    def chunk(t,d):return struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',16,16,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\x00'+bytes(rgb)*16)*16))+chunk(b'IEND',b'')
try:
    with patch.multiple(m,lid=lid,public_metadata=lambda *a,**kw:{},nav_user_call=lambda *a,**kw:{}):
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
            page=b.new_page(viewport={'width':1920,'height':950});page.set_default_timeout(15000)
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            def backend(route):
                req=route.request;url=urlsplit(req.url)
                if url.hostname!='requestarr.test':route.abort();return
                if url.path=='/api/v5/photo/'+MID:route.fulfill(status=200,content_type='image/png',body=solid_png((60,140,190)));return
                if url.path=='/api/v061/album-art/'+MID2:route.fulfill(status=200,content_type='image/png',body=solid_png((160,90,60)));return
                if url.path.startswith('/api/v061/album-art/'):route.fulfill(status=404,content_type='application/json',body='{}');return
                res=T.client.request(req.method,url.path+('?' + url.query if url.query else ''),headers={k:val for k,val in req.headers.items() if k.lower() not in ('cookie','host','content-length')},content=req.post_data_buffer,follow_redirects=False)
                headers=dict(res.headers);headers.pop('content-encoding',None);headers.pop('content-length',None)
                route.fulfill(status=res.status_code,headers=headers,body=res.content)
            page.route('**/*',backend);page.goto('http://requestarr.test/')
            field=page.get_by_role('searchbox',name='Artist search');field.fill('Scott');field.press('Enter')
            card=lambda name:page.locator('article.artist').filter(has=page.get_by_role('heading',name=name,exact=True))
            card('Scott Photo').locator('img[data-real-artwork]').wait_for()
            card('Scott Release').get_by_text('Release cover · Cover Art Archive').wait_for()
            card('Scott No Art').locator('img').wait_for()
            page.wait_for_timeout(1600)
            assert card('Scott No Art').locator('img').get_attribute('src')=='/api/artwork/'+MID3
            assert card('Scott No Art').locator('img').evaluate('(im)=>im.complete&&im.naturalWidth>0')
            assert card('Scott Photo').locator('img').evaluate('(im)=>im.complete&&im.naturalWidth>0')
            for size in [{'width':1920,'height':950},{'width':1280,'height':720}]:
                page.set_viewport_size(size)
                assert page.evaluate('''() => {const h=document.querySelector('.mast').getBoundingClientRect();const n=document.querySelector('#nav');return n.scrollWidth<=n.clientWidth+1 && getComputedStyle(n).scrollbarWidth==='none' && [...n.querySelectorAll('.v6-navrow')].every(el=>{const r=el.getBoundingClientRect();return r.width>100&&r.left>=h.left&&r.right<=h.right})}''')
            assert not errors,errors
            print('V0.6.1 browser smoke passed: portrait, exact-release-cover fallback, generated fallback, scrollable sidebar at 1920 and 1280.')
            b.close()
finally:T.tearDown()
