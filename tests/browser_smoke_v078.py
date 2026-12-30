"""Optional Chromium regression with mock services and temporary silent audio files."""
import os,sys,subprocess,time,io
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from test_portal import PortalTest,MID
import app as m, v7 as v, art7 as art
T=PortalTest()
with patch.object(v,'maintenance',lambda stop:stop.wait()):T.setUp()
T.setup_portal()
root=Path(T.tmp.name)/'music';folder=root/'Example Artist'/'Single';folder.mkdir(parents=True)
file=folder/'Track.flac'
subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t','1','-metadata','title=Track','-metadata','artist=Wrong','-metadata','album=Single','-metadata','genre=Midwest Emo','-y',str(file)],check=True)
os.utime(file,(time.time()-1800,)*2)
a={'id':7,'artistName':'Example Artist','foreignArtistId':MID,'monitored':True,'path':'/music/Example Artist','statistics':{'trackFileCount':1,'albumCount':1}}
orig=T.fake.lid
def lid(cfg,path,method='GET',params=None,data=None):
    if path=='artist' and method=='GET':return [a]
    if path=='artist/lookup':return [a]
    if path in ('queue','history','wanted/missing'):return {'totalRecords':0,'records':[]}
    return orig(cfg,path,method,params,data)
try:
    with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root),'MUSIC_LIBRARY_WRITE_ENABLED':'true'}),patch.multiple(m,lid=lid,public_metadata=lambda *args,**kw:{},nav_health=lambda c:{'connected':True},nav_user_call=lambda *args,**kw:{}),patch.object(v,'rescan',return_value=True):
        v.scan_library()
        im=Image.new('RGB',(130,130),'#DDBBAA');ImageDraw.Draw(im).rectangle((0,0,60,130),fill='#234567');raw=io.BytesIO();im.save(raw,format='PNG');art.save(MID,'Example Artist',raw.getvalue(),'Manual upload',[],True)
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
            page=b.new_page(viewport={'width':1440,'height':950});page.set_default_timeout(12000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));dialogs=[];page.on('dialog',lambda d:(dialogs.append(d.message),d.dismiss()))
            def backend(route):
                req=route.request;url=urlsplit(req.url)
                if url.hostname!='requestarr.test':route.abort();return
                res=T.client.request(req.method,url.path+('?' + url.query if url.query else ''),headers={k:val for k,val in req.headers.items() if k.lower() not in ('cookie','host','content-length')},content=req.post_data_buffer,follow_redirects=False)
                headers=dict(res.headers);headers.pop('content-encoding',None);headers.pop('content-length',None);route.fulfill(status=res.status_code,headers=headers,body=res.content)
            page.route('**/*',backend);page.add_init_script("localStorage.setItem('mr-theme',JSON.stringify('midnight'))");page.goto('http://requestarr.test/')
            nav=lambda label:page.locator('#nav').get_by_role('button',name=label,exact=True)

            nav('Library Fixes').click()
            page.get_by_role('heading',name='Library Fixes').wait_for()
            page.get_by_role('button',name='Metadata · 1').click()
            page.get_by_role('checkbox',name='Select Example Artist',exact=True).check()
            page.get_by_text('1 selected',exact=True).wait_for()
            page.get_by_label('Bulk repair action').select_option('metadata_normalize')
            page.get_by_role('button',name='Apply to selected',exact=True).click()
            page.get_by_text('Repair queued for 1 file(s)',exact=True).wait_for()
            assert page.get_by_role('dialog').count()==0
            assert v.process_job()
            from mutagen.flac import FLAC
            assert FLAC(file)['artist']==['Example Artist']
            nav('Library Fixes').click()
            page.get_by_role('button',name='Missed singles · 1').click()
            page.get_by_label('Bulk repair action').select_option('singles_both')
            page.get_by_role('button',name='Apply to all matching artists').click()
            page.get_by_text('Repair queued for 1 file(s)',exact=True).wait_for()
            assert v.process_job()
            dest=root/'Example Artist'/'Singles'/'Track.flac'
            assert dest.exists() and not file.exists()
            assert FLAC(dest)['album']==['Singles']
            assert 'requestarr_albumid' not in FLAC(dest)
            page.screenshot(path=str(ROOT.parent/'v078-fixes-preview.png'))
            nav('Automatic Tagger').click()
            page.get_by_role('heading',name='Genre distribution & corrections').wait_for()
            page.screenshot(path=str(ROOT.parent/'v078-tagger-preview.png'))
            page.set_viewport_size({'width':390,'height':844})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
            page.get_by_role('button',name='Menu').click();nav('Library Fixes').click()
            page.get_by_role('heading',name='Library Fixes').wait_for()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
            page.screenshot(path=str(ROOT.parent/'v078-fixes-mobile.png'))
            assert not errors, errors
            assert not dialogs, dialogs
            print('V0.7.8 browser passed: group checkbox, bulk normalize artist, one-click Singles move, no confirmation dialog, mobile layout.')
            b.close()
finally:T.tearDown()
