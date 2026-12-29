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
            page=b.new_page(viewport={'width':1440,'height':950});page.set_default_timeout(12000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
            def backend(route):
                req=route.request;url=urlsplit(req.url)
                if url.hostname!='requestarr.test':route.abort();return
                res=T.client.request(req.method,url.path+('?' + url.query if url.query else ''),headers={k:val for k,val in req.headers.items() if k.lower() not in ('cookie','host','content-length')},content=req.post_data_buffer,follow_redirects=False)
                headers=dict(res.headers);headers.pop('content-encoding',None);headers.pop('content-length',None);route.fulfill(status=res.status_code,headers=headers,body=res.content)
            page.route('**/*',backend);page.add_init_script("localStorage.setItem('mr-theme',JSON.stringify('midnight'))");page.goto('http://requestarr.test/')
            nav=lambda label:page.locator('#nav').get_by_role('button',name=label,exact=True)
            nav('Connections').click();page.get_by_role('heading',name='Connection editor',exact=True).wait_for()
            page.get_by_role('textbox',name='JSON connection editor').fill('{"fanart_key":"browser-test-key"}')
            page.get_by_role('button',name='Save editor',exact=True).click();page.get_by_text('Connections saved',exact=True).wait_for()
            assert m.v71.fanart_key()=='browser-test-key'
            page.get_by_role('button',name='Check permissions',exact=True).click()
            page.get_by_role('heading',name='Library & configuration diagnostics').wait_for()
            page.get_by_role('button',name='Test temporary file permissions').click();page.get_by_text('Replace temporary destination',exact=True).wait_for()
            page.get_by_role('button',name='Close',exact=True).click()
            nav('Music Stack').click();page.get_by_role('heading',name='Music pipeline',exact=True).wait_for()
            for old in ('Tagger Activity','Library health','Artwork Manager','Job Queue','System logs','File Explorer'):assert nav(old).count()==0
            page.locator('.v74-tabs').get_by_role('button',name='Library health').click();page.get_by_role('heading',name='Library diagnostics.').wait_for()
            page.locator('.v74-tabs').get_by_role('button',name='Overview').click();page.get_by_role('heading',name='Music pipeline',exact=True).wait_for()
            page.locator('.v71-stage').first.wait_for()
            nav('Automatic Tagger').click();page.get_by_role('heading',name='Genre Manager').wait_for()
            page.get_by_role('checkbox',name='Normalize genres',exact=True).uncheck();page.get_by_role('button',name='Save configuration').click();page.get_by_text('Configuration saved',exact=True).wait_for();assert not v.settings()['genre']
            page.get_by_role('checkbox',name='Normalize genres',exact=True).check();page.get_by_role('button',name='Save configuration').click()
            page.get_by_role('heading',name='Genre distribution & corrections').wait_for();page.get_by_role('button',name='Consolidation needed · 1').click();page.get_by_role('button',name='Apply high-confidence fixes').wait_for();page.screenshot(path=str(ROOT.parent/'v076-tagger-preview.png'))
            nav('Library Fixes').click();page.get_by_role('button',name='Incorrect genres · 1').click()
            page.locator('.v75-group').first.get_by_text('Issue breakdown',exact=True).click();page.get_by_role('button',name='Fix matching',exact=True).first.wait_for();page.screenshot(path=str(ROOT.parent/'v076-group-preview.png'))
            page.get_by_label('Fix group for Example Artist').select_option('genre');page.locator('.v75-group').first.get_by_role('button',name='Apply',exact=True).click()
            page.get_by_role('heading',name='Choose approved genre').wait_for();page.get_by_label('Approved genre',exact=True).select_option('Emo');page.get_by_role('button',name='Preview genre correction').click()
            page.get_by_role('heading',name='Confirm library repair').wait_for();page.get_by_role('button',name='Cancel',exact=True).click()
            page.get_by_role('button',name='Select all matching (1)').click()
            page.get_by_text('1 selected across all matching pages',exact=True).wait_for()
            page.get_by_role('button',name='Clear selection').click();page.get_by_role('button',name='Open artist').first.click();page.get_by_role('button',name='Open album').first.click()
            page.get_by_role('button',name='Edit details').first.click();page.get_by_role('heading',name='Review file').wait_for()
            assert not page.get_by_text('Edit all metadata',exact=True).locator('..').evaluate('(el)=>el.open')
            page.get_by_role('button',name='Close',exact=True).click()
            page.get_by_role('button',name='Select all matching (1)').click();page.get_by_role('button',name='Fix selected',exact=True).click();page.get_by_role('heading',name='Confirm library repair').wait_for();page.get_by_text('1 without backup',exact=False).wait_for();page.get_by_role('button',name='Apply fixes',exact=True).click()
            page.get_by_text('Repair queued for 1 file(s)',exact=True).wait_for()
            page.screenshot(path=str(ROOT.parent/'v076-fixes-preview.png'))
            v.process_job();assert v.safe_audio_info(file)['tags']['genre']=='Emo'
            v.scan_library()
            # Exercise the new group action end-to-end, not just the confirmation dialog.
            from mutagen.flac import FLAC
            new=folder/'New.flac';new.write_bytes(file.read_bytes());f=FLAC(new);f['genre']=['Rock','Rock'];f['title']=['New'];f.save();os.utime(new,(time.time()-1800,)*2);v.scan_library()
            nav('Automatic Tagger').click();page.get_by_role('heading',name='Genre distribution & corrections').wait_for()
            page.get_by_role('button',name='Multiple genres · 1').click()
            page.get_by_role('button',name='Apply high-confidence fixes').click();page.get_by_text('Genre correction queued.',exact=True).wait_for()
            assert v.process_job();assert FLAC(new)['genre']==['Rock']
            page.get_by_role('button',name='Multiple genres · 0').wait_for()
            page.get_by_role('heading',name='Tagger Activity').wait_for()
            page.get_by_label('Activity type').select_option('manual');page.get_by_text('Emo',exact=True).first.wait_for()
            nav('System Activity').click();page.locator('.v74-tabs').get_by_role('button',name='System logs',exact=True).click()
            page.get_by_text('Automatic Tagger · Live',exact=True).wait_for();page.get_by_text('Last repair',exact=True).wait_for();page.get_by_text('Maintenance jobs',exact=True).click();assert page.get_by_text('Maintenance jobs',exact=True).locator('..').evaluate('(el)=>el.open')
            page.get_by_text('Maintenance jobs',exact=True).click();assert not page.get_by_text('Maintenance jobs',exact=True).locator('..').evaluate('(el)=>el.open')
            page.locator('.v74-tabs').get_by_role('button',name='Job Queue',exact=True).click();page.get_by_text('complete',exact=True).first.wait_for()
            nav('Music Stack').click();page.locator('.v74-tabs').get_by_role('button',name='File Explorer').click();page.get_by_role('button',name='Open',exact=True).first.click();page.get_by_role('button',name='Open',exact=True).first.click();page.get_by_role('button',name='Edit',exact=True).first.click();page.get_by_role('heading',name='Review file').wait_for()
            nav('Library Fixes').click();page.get_by_role('heading',name='Library Fixes').wait_for()
            page.get_by_label('Bulk repair action').select_option('metadata_normalize')
            page.get_by_role('button',name='Apply to all matching artists').click()
            page.get_by_role('heading',name='Confirm library repair').wait_for();page.get_by_role('button',name='Apply fixes',exact=True).click()
            page.get_by_text('Repair queued for',exact=False).first.wait_for()
            assert v.process_job()
            assert FLAC(file)['artist']==['Example Artist']
            v.scan_library()
            nav('Music Stack').click();page.locator('.v74-tabs').get_by_role('button',name='Metadata Editor').click()
            page.get_by_role('heading',name='Metadata Editor',exact=True).wait_for()
            page.get_by_role('button',name='Select all matching',exact=True).click()
            page.get_by_role('textbox',name='Artist',exact=True).fill('Edited Artist')
            page.get_by_role('button',name='Save selected tags',exact=True).click()
            page.get_by_role('heading',name='Confirm library repair').wait_for();page.get_by_role('button',name='Apply fixes',exact=True).click()
            page.get_by_text('Metadata repair queued',exact=True).wait_for()
            assert v.process_job()
            assert FLAC(file)['artist']==['Edited Artist'] and FLAC(new)['artist']==['Edited Artist']
            v.scan_library();page.get_by_role('button',name='Refresh list').click();page.evaluate('window.scrollTo(0,0)');page.screenshot(path=str(ROOT.parent/'v076-editor-preview.png'))
            page.set_viewport_size({'width':390,'height':844});page.screenshot(path=str(ROOT.parent/'v076-editor-mobile.png'))
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
            page.set_viewport_size({'width':1440,'height':950})
            nav('Music Stack').click();page.locator('.v74-tabs').get_by_role('button',name='Artwork Manager').click();page.get_by_text('Manual artwork locked',exact=True).wait_for();assert page.locator('.v7-art-card img').first.evaluate('(im)=>im.complete&&im.naturalWidth>0')
            page.keyboard.press('Control+k');page.get_by_role('dialog').wait_for();page.get_by_role('button',name='Close',exact=True).click()
            page.get_by_role('button',name='Collapse sidebar').click();assert page.locator('body').evaluate("(el)=>el.classList.contains('v7-compact')");page.get_by_role('button',name='Expand sidebar').click()
            for size in [{'width':390,'height':844},{'width':360,'height':800}]:
                page.set_viewport_size(size);page.get_by_role('button',name='Menu').click();nav('Automatic Tagger').click();page.get_by_role('heading',name='Genre distribution & corrections').wait_for();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), 'mobile tagger overflow';page.get_by_role('button',name='Menu').click();nav('Connections').click();page.get_by_role('heading',name='Connection editor',exact=True).wait_for()
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), 'mobile connection overflow'
                page.get_by_role('button',name='Menu').click();nav('Library Fixes').click();page.get_by_role('heading',name='Library Fixes').wait_for()
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), 'mobile overflow'
                page.get_by_role('button',name='Open artist').first.click();page.get_by_role('button',name='Open album').first.click();page.get_by_role('button',name='Edit details').first.click();page.get_by_role('heading',name='Review file').wait_for()
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), 'mobile repair editor overflow'
                if size['width']==390:page.screenshot(path=str(ROOT.parent/'v076-mobile-preview.png'))
                page.get_by_role('button',name='Close',exact=True).click()
            T.login('listener');page.reload();page.get_by_role('button',name='Menu').click();page.get_by_role('button',name='Discover',exact=True).wait_for();assert page.locator('#nav').get_by_role('button',name='Automatic Tagger',exact=True).count()==0
            assert not errors,errors
            print('V0.7.6 browser passed: settings, one-click genre batches, global artist normalization, metadata editor, queue, file explorer, artwork, Ctrl+K, sidebar, mobile 390/360, listener restrictions.')
            b.close()
finally:T.tearDown()
