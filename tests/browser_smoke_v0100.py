"""Optional browser smoke using a mock Navidrome and temporary SQLite history."""
import os, sys, time
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from test_v0100 import V0100
import app as m, v10
T=V0100();T.setUp()
a={'id':'b1','name':'Record','artist':'Artist','artistId':'a1','genre':'Rock','songCount':2,'coverArt':'al-b1','year':2025,'song':[{'id':'s1','title':'One','artist':'Artist','album':'Record','albumId':'b1','genre':'Rock','coverArt':'al-b1','playCount':10},{'id':'s2','title':'Two','artist':'Artist','album':'Record','albumId':'b1','genre':'Emo','coverArt':'al-b1','playCount':1}]}
def nav(req,path,params=None):
    if path=='getAlbumList2':return {'albumList2':{'album':[a] if not (params or {}).get('offset') else []}}
    if path=='getAlbum':return {'album':a}
    if path=='getArtist':return {'artist':{'id':'a1','name':'Artist','album':[a]}}
    if path=='getArtists':return {'artists':{'index':[{'artist':[{'id':'a1','name':'Artist'}]}]}}
    if path=='getSongsByGenre':return {'songsByGenre':{'song':a['song']}}
    if path=='getRandomSongs':return {'randomSongs':{'song':a['song']}}
    if path=='getSong':return {'song':next((s for s in a['song'] if s['id']==params['id']),{})}
    if path=='getArtistInfo2':return {'artistInfo2':{'biography':'An example artist.'}}
    if path=='createPlaylist':return {'playlist':{'id':'created'}}
    if path=='getOpenSubsonicExtensions':return {'openSubsonicExtensions':[]}
    if path=='search3':return {'searchResult3':{'song':a['song']}}
    return {}
try:
    src=T.history()
    with patch.object(v10,'source_path',return_value=src):v10.history_sync()
    with patch.multiple(m,nav_user_call=nav,public_metadata=lambda *args,**kw:{},nav_health=lambda c:{'connected':True}):
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage','--disable-gpu'])
            page=b.new_page(viewport={'width':1440,'height':950});page.set_default_timeout(15000);errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            def backend(route):
                req=route.request;url=urlsplit(req.url)
                if url.hostname!='requestarr.test':route.abort();return
                res=T.client.request(req.method,url.path+('?' + url.query if url.query else ''),headers={k:val for k,val in req.headers.items() if k.lower() not in ('cookie','host','content-length')},content=req.post_data_buffer,follow_redirects=False)
                headers=dict(res.headers);headers.pop('content-encoding',None);headers.pop('content-length',None);route.fulfill(status=res.status_code,headers=headers,body=res.content)
            page.route('**/*',backend);page.add_init_script("localStorage.setItem('mr-theme',JSON.stringify('midnight'))");page.goto('http://requestarr.test/')
            navbtn=lambda label:page.locator('#nav').get_by_role('button',name=label,exact=True)
            page.wait_for_timeout(1000);navbtn('My Music').click()
            page.get_by_text('Tracks heard',exact=True).wait_for()
            assert not page.locator('.v10-tabs').get_by_text('Watchlist').count()
            page.get_by_role('button',name='Your listening',exact=True).click()
            page.get_by_role('button',name='Generate Wrapped').wait_for()
            page.get_by_role('button',name='Generate Wrapped').click();page.get_by_role('heading',name='Your listening story',exact=True).last.wait_for()
            page.get_by_role('button',name='Continue',exact=True).click();page.get_by_text('On repeat',exact=True).wait_for()
            page.locator('dialog[open]').get_by_role('button',name='Close',exact=True).click()
            page.get_by_role('button',name='Mixes',exact=True).click();page.get_by_role('heading',name='Rock Daily Mix').wait_for()
            page.get_by_role('button',name='Save playlist',exact=True).first.click();page.get_by_role('button',name='Create playlist',exact=True).click();page.get_by_text('Playlist saved to your Navidrome account',exact=True).wait_for()
            if os.getenv('SHOT_DIR'):page.screenshot(path=str(Path(os.environ['SHOT_DIR'])/'mixes.png'),full_page=True)
            navbtn('Community').click();page.get_by_role('heading',name='Listener showcases').wait_for();page.get_by_text('@owner',exact=True).wait_for()
            navbtn('Profile').click();page.get_by_role('heading',name='Edit your profile').wait_for();page.get_by_label('Display name',exact=True).fill('Cash');page.get_by_role('button',name='Save profile').click();page.get_by_role('heading',name='Cash',exact=True).wait_for()
            if os.getenv('SHOT_DIR'):page.screenshot(path=str(Path(os.environ['SHOT_DIR'])/'profile.png'),full_page=True)
            navbtn('My Music').click();page.get_by_role('button',name='Music Atlas',exact=True).click();page.get_by_text('1 genres · 1 artists · 1 albums',exact=True).wait_for();page.get_by_role('button',name='Fit library').click()
            navbtn('Library Fixes').click();page.get_by_role('button',name='Empty folders · 0',exact=True).wait_for()
            assert not page.locator('#nav').get_by_text('Admin library search',exact=True).count()
            navbtn('Automatic Tagger').click();page.get_by_role('heading',name='Automatic Tagger').wait_for();assert not page.get_by_text('Singles migration & grouping',exact=True).count()
            page.set_viewport_size({'width':390,'height':844});page.get_by_role('button',name='Menu').click();navbtn('My Music').click();page.get_by_role('button',name='Overview',exact=True).click();page.get_by_text('Tracks heard',exact=True).wait_for()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
            if os.getenv('SHOT_DIR'):page.screenshot(path=str(Path(os.environ['SHOT_DIR'])/'mobile.png'),full_page=True)
            assert not errors,errors
            b.close();print('Browser workflow passed: historical listening, Wrapped, mixes, public profiles, Atlas worker, folder chip, and mobile layout.')
finally:T.tearDown()
