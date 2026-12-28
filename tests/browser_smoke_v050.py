"""Optional Chromium smoke test. Runs the real SPA against a mock upstream-backed TestClient."""
import os,sys, json, base64
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from playwright.sync_api import sync_playwright
from unittest.mock import patch
import app as m, v5 as v
from test_portal import PortalTest, MID, MID2
T=PortalTest();T.setUp();T.setup_portal();T.post('/requests',{'mbid':MID});m.worker_step();m.worker_step()
orig=T.fake.lid
A={'id':'nav-a','name':'Example Artist','musicBrainzId':MID,'albumCount':2}
album={'id':'sample','name':'Example album','artist':'Example Artist','artistId':'nav-a','genre':'Rock','playCount':24}
def lid(cfg,path,*args,**kw):
    if path=='queue':return {'totalRecords':1,'records':[{'status':'downloading'}]}
    if path=='wanted/missing':return {'totalRecords':0,'records':[]}
    if path=='history':return {'totalRecords':0,'records':[]}
    return orig(cfg,path,*args,**kw)
def nav(req,path,params=None):
    m.who(req)
    if path=='getArtists':return {'artists':{'index':[{'artist':[A]}]}}
    if path=='search3':return {'searchResult3':{'artist':[A]}}
    if path=='getArtistInfo2':return {'artistInfo2':{'biography':'Navidrome fallback biography'}}
    return {'albumList2':{'album':[album]}}
def metadata(provider,path,params,body=None):
    if '/release-group' in path:return {'release-group-count':1,'release-groups':[{'id':MID2,'title':'A record','primary-type':'Album','first-release-date':'2025'}]}
    if '/stats/' in path:return {'payload':{'artists':[{'artist_mbid':MID,'artist_name':'Example Artist','listen_count':100},{'artist_mbid':MID2,'artist_name':'Second artist','listen_count':20}]}}
    if 'lb-radio' in path:return {MID2:[{'similar_artist_mbid':MID2,'similar_artist_name':'Second artist'}]}
    if provider=='mb':return {'artists':[{'id':MID2,'name':'Second artist'}]}
    if provider=='wiki':return {'query':{'pages':{'1':{'title':'Rock music','extract':'A genre of music.'}}}}
    return [{'artist_mbid':MID2,'total_listen_count':20}]
# A tiny raster fixture for the image proxy; no real third-party files are used in tests.
png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+F2ioAAAAASUVORK5CYII=')
with m.db() as c:
    for mid in [MID,MID2]:
        c.execute('INSERT INTO v5_metadata VALUES(?,?,?)',(mid,json.dumps({'bio':'Verified test artist biography.','bio_provider':'Wikipedia','bio_url':'https://en.wikipedia.org/wiki/Example','bio_license':'CC BY-SA','photo':'https://upload.wikimedia.org/test.png','photo_provider':'Wikimedia Commons','photo_credit':'Test photographer','photo_license':'CC BY-SA','facts':{'country':'US','begin':'2001','members':['Example member']}}),m.now()+10000))
try:
    with patch.multiple(m,lid=lid,nav_user_call=nav,public_metadata=metadata,soul_log_sample=lambda cfg:{'events':[],'note':'Simulated Soularr'}),patch.object(v,'image_bytes',return_value=(png,'image/png')):
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
            page=b.new_page(viewport={'width':1440,'height':1000});page.set_default_timeout(10000);errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            def backend(route):
                req=route.request;url=urlsplit(req.url)
                if url.hostname!='requestarr.test':route.fulfill(status=200,content_type='image/png',body=png);return
                response=T.client.request(req.method,url.path+('?' + url.query if url.query else ''),headers={k:val for k,val in req.headers.items() if k.lower() not in ('cookie','host','content-length')},content=req.post_data_buffer,follow_redirects=False)
                headers=dict(response.headers);headers.pop('content-encoding',None);headers.pop('content-length',None)
                route.fulfill(status=response.status_code,headers=headers,body=response.content)
            page.route('**/*',backend)
            page.goto('http://requestarr.test/')
            navbtn=lambda label:page.locator('#nav').get_by_role('button',name=label,exact=True)
            page.get_by_text('Artist of the day',exact=True).wait_for()
            page.get_by_role('button',name='Explore artist',exact=True).click()
            page.get_by_text('Verified test artist biography.',exact=True).wait_for()
            page.get_by_text('A record',exact=True).wait_for()
            page.get_by_text('Test photographer',exact=False).first.wait_for()
            page.get_by_role('button',name='Bookmark artist',exact=True).click()
            page.get_by_role('button',name='Follow releases',exact=True).click()
            page.get_by_role('button',name='Recommend to community',exact=True).click()
            page.get_by_role('button',name='Stop sharing',exact=True).wait_for()
            if '--screenshots' in sys.argv:page.screenshot(path=str(ROOT.parent/'v05-artist-preview.png'),full_page=True)
            navbtn('Watchlist').click();page.get_by_role('heading',name='Example Artist').wait_for()
            navbtn('Inbox').click();page.get_by_text('No notifications yet.',exact=False).wait_for()
            page.keyboard.press('Control+k');page.get_by_role('searchbox',name='Global artist search').fill('Example')
            page.get_by_role('dialog').get_by_role('button',name='Open').first.wait_for();page.get_by_role('dialog').get_by_role('button',name='Close').click()
            navbtn('Explore').click();page.get_by_label('Discovery type').select_option('genre');page.get_by_label('Genre',exact=True).first.fill('Rock')
            page.locator('main').get_by_role('button',name='Explore',exact=True).click();page.get_by_text('A genre of music.').wait_for()
            navbtn('Profile').click();page.get_by_text('LEVEL 1',exact=False).first.wait_for()
            page.get_by_role('button',name='Sync my listening snapshot').click()
            page.get_by_label('Public profile showcase').check()
            page.get_by_role('button',name='Save preferences').click();page.get_by_text('Saved preferences',exact=True).wait_for()
            navbtn('Community').click();page.get_by_text('Listener showcases',exact=True).wait_for();page.get_by_label('Club name').fill('Test club');page.get_by_label('Description',exact=True).last.fill('Discovery fans');page.get_by_role('button',name='Create club').click();page.get_by_role('heading',name='Test club').wait_for()
            navbtn('Settings').click();page.get_by_role('button',name='Save station settings').wait_for();page.get_by_label('Server announcement').fill('Welcome listeners');page.get_by_role('button',name='Save station settings').click();page.get_by_text('Station settings saved',exact=True).wait_for()
            navbtn('System activity').click();page.get_by_text('Acquisition pipeline',exact=True).wait_for()
            page.set_viewport_size({'width':390,'height':844});page.get_by_role('button',name='Menu',exact=True).click();navbtn('Discover').click();page.get_by_text('Welcome listeners',exact=True).wait_for()
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'mobile horizontal overflow'
            if '--screenshots' in sys.argv:page.screenshot(path=str(ROOT.parent/'v05-mobile-preview.png'),full_page=True)
            assert not errors,errors
            print('V0.5 browser smoke passed: profile, discography, image attribution, bookmarks, follows, global search, genre explorer, XP, club creation, settings, activity, announcement and responsive navigation.')
            b.close()
finally:T.tearDown()
