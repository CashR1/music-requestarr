import os,sys,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT / "tests")]
from playwright.sync_api import sync_playwright
from unittest.mock import patch
import test_portal as t, app as m
from test_portal import MID,MID2
T=t.PortalTest();T.setUp();T.setup_portal();T.post('/requests',{'mbid':MID});m.worker_step();m.worker_step();T.post('/v4/integrations',{'slskd_url':'http://slskd:5030','slskd_key':'test-key'});m.ACTIVITY_CACHE.clear()
orig=T.fake.lid
art={'id':'local1','name':'Example Artist','musicBrainzId':MID,'albumCount':2}
album={'id':'localalbum','name':'Example album','artist':'Example Artist','artistId':'local1','genre':'Rock','playCount':24}
def lid(cfg,path,*a,**kw):
 if path=='history':return {'totalRecords':1,'records':[{'id':1,'eventType':'downloadFailed','date':'2026-12-16T12:00:00Z','artist':{'artistName':'Example Artist'},'album':{'title':'Example album'}}]}
 if path=='wanted/missing':return {'totalRecords':1,'records':[{'title':'Missing album','artist':{'artistName':'Example Artist'}}]}
 if path=='album' and not kw.get('params'):return []
 if path=='artist' and (not a or a[0]=='GET'):
  return [r|{'statistics':{'sizeOnDisk':123456789,'albumCount':3,'trackFileCount':7}} for r in orig(cfg,path,*a,**kw)]
 return orig(cfg,path,*a,**kw)
def nav(req,path,params=None):
 m.who(req)
 if path=='getArtists':return {'artists':{'index':[{'artist':[art]}]}}
 if path=='search3':return {'searchResult3':{'artist':[art]}}
 return {'albumList2':{'album':[album]}}
def metadata(provider,path,params,body=None):
 if '/stats/' in path:return {'payload':{'artists':[{'artist_mbid':MID,'artist_name':'Example Artist','listen_count':200},{'artist_mbid':MID2,'artist_name':'Second artist','listen_count':100}]}}
 if 'lb-radio' in path:return {MID2:[{'similar_artist_mbid':MID2,'similar_artist_name':'Second artist'}]}
 if provider=='mb':return {'artists':[{'id':MID2,'name':'Second artist'}]}
 return [{'artist_mbid':MID2,'total_listen_count':100}]
def call(base,path,*a,**kw):
 if '/transfers/' in path:return [{'directories':[{'files':[{'state':'InProgress','filename':'folder/Example.flac','size':1000,'bytesTransferred':450,'averageSpeed':1000}]}]}]
 raise m.ServiceError('Mock service not implemented')
errors=[]
try:
 with patch.multiple(m,lid=lid,nav_user_call=nav,public_metadata=metadata,call=call,soul_log_sample=lambda cfg:{'events':[],'note':'Simulated Soularr'}):
  with sync_playwright() as p:
   b=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);ctx=b.new_context(viewport={'width':1440,'height':1000});page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
   def backend(source,path,options):
    response=T.client.request(options.get('method','GET'),path,headers=options.get('headers',{}),content=options.get('body'))
    return {'status':response.status_code,'text':response.text}
   page.expose_binding('backend',backend)
   page.set_content((m.BASE/'static/index.html').read_text().replace('<script src="/static/app.js?v=0.7.2" defer></script>','').replace('<script src="/static/v6.js?v=0.7.2" defer></script>','').replace('<script src="/static/v7.js?v=0.7.2" defer></script>',''))
   page.add_style_tag(content=(m.BASE/'static/style.css').read_text())
   page.evaluate("()=>{window.fetch=async (path, options={})=>{const r=await window.backend(path,options);return {ok:r.status>=200&&r.status<300,json:async()=>JSON.parse(r.text)}};}")
   page.add_script_tag(content=(m.BASE/'static/app.js').read_text());page.add_script_tag(content=(m.BASE/'static/v6.js').read_text());page.add_script_tag(content=(m.BASE/'static/v7.js').read_text());page.locator('#nav').get_by_role('button',name='Explore',exact=True).click();page.get_by_text('Second artist',exact=True).wait_for();page.get_by_role('checkbox',name='Select Second artist').check();page.get_by_role('button',name='Review selected artists').click();page.get_by_role('button',name='Submit requests').click();page.get_by_text('Bulk request results',exact=True).wait_for();page.get_by_role('button',name='Close',exact=True).click();page.get_by_text('Second artist',exact=True).wait_for();
   page.get_by_role('button',name='Collection',exact=True).click();page.get_by_text('1 matching artists').wait_for();page.get_by_text('Artwork gallery · 300 designs').click();page.locator('.v4-gallery figure').nth(299).wait_for(state='attached');assert page.locator('.v4-gallery figure').count()==300
   page.get_by_role('button',name='My requests',exact=True).click();page.get_by_role('button',name='Request timeline').first.click();page.get_by_role('dialog').wait_for();page.get_by_role('dialog').get_by_role('button',name='Close').click()
   page.get_by_role('button',name='Profile',exact=True).click();page.get_by_role('button',name='Sync my listening snapshot').click();page.get_by_role('button',name='Rock',exact=True).wait_for();page.get_by_text('Share aggregate scores in competitions').wait_for();
   page.get_by_role('button',name='Community',exact=True).click();page.get_by_text('Competition leaderboard',exact=True).wait_for();
   page.get_by_role('button',name='System activity',exact=True).click();page.get_by_text('Example.flac',exact=True).wait_for();page.get_by_text('45% ·',exact=False).wait_for();
   page.get_by_role('button',name='Library health',exact=True).click();page.get_by_text('Missing album',exact=True).wait_for();
   page.get_by_role('button',name='Settings',exact=True).click();page.get_by_role('button',name='Save integrations',exact=True).wait_for();page.set_viewport_size({'width':390,'height':844});page.get_by_role('button',name='Menu',exact=True).click();page.locator('#nav').get_by_role('button',name='Explore',exact=True).click();page.get_by_text('Second artist',exact=True).wait_for();print('JS errors:',errors);assert not errors,errors;print('Browser smoke test passed');b.close()
finally:T.tearDown()
