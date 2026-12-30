import copy, tempfile, unittest, uuid
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import app as m

MID='c5410e05-c5d7-43ba-88f9-377a34368c6a'
MID2='c5410e05-c5d7-43ba-88f9-377a34368c6b'
PROFILE={'id':3,'name':'Discography','primaryAlbumTypes':[{'albumType':{'name':n},'allowed':True} for n in ['Album','EP','Single']], 'secondaryAlbumTypes':[{'albumType':{'name':'Studio'},'allowed':True},{'albumType':{'name':'Live'},'allowed':False}], 'releaseStatuses':[{'releaseStatus':{'name':'Official'},'allowed':True}]}
class Fake:
    def __init__(self):self.artists={};self.albums={};self.calls=[];self.completed=True
    def auth(self,url,user,password):
        if password!='valid' or user not in ('owner','listener','friend'):raise m.ServiceError('Invalid credentials')
        return user,user=='owner'
    def lid(self,cfg,path,method='GET',params=None,data=None):
        self.calls.append((path,method,copy.deepcopy(params),copy.deepcopy(data)))
        if path=='system/status':return {'version':'3.1.2.4913'}
        if path=='qualityprofile':return [{'id':4,'name':'Preferred'}]
        if path=='rootfolder':return [{'id':1,'path':'/music'}]
        if path=='metadataprofile':return [PROFILE]
        if path=='metadataprofile/3':return PROFILE
        if path=='artist/lookup':
            mid=params['term'].removeprefix('lidarr:')
            if mid not in (MID,MID2):mid=MID
            return [{'foreignArtistId':mid,'artistName':'Example Artist','genres':['Rock'],'images':[]}]
        if path=='artist' and method=='POST':
            a=copy.deepcopy(data);a['id']=len(self.artists)+1;a['path']='/music/Example Artist';self.artists[a['id']]=a
            self.albums[a['id']]=[{'id':a['id']*10+i,'albumType':t,'secondaryTypes':s,'monitored':False,'statistics':{'totalTrackCount':1,'trackFileCount':int(i==0)}} for i,(t,s) in enumerate([('Album',[]),('EP',[]),('Single',[]),('Album',['Live'])])]
            return copy.deepcopy(a)
        if path=='artist':return copy.deepcopy([a for a in self.artists.values() if not params or a['foreignArtistId']==params.get('mbId')])
        if path.startswith('artist/'):
            aid=int(path.split('/')[-1]);
            if method=='PUT':self.artists[aid]=copy.deepcopy(data)
            return copy.deepcopy(self.artists[aid])
        if path=='command' and method=='POST':return {'id':7}
        if path=='command/7':return {'status':'completed' if self.completed else 'started'}
        if path=='album':return copy.deepcopy(self.albums[params['artistId']])
        if path=='album/monitor':
            for a in sum(self.albums.values(),[]):
                if a['id'] in data['albumIds']:a['monitored']=True
            return []
        raise AssertionError((path,method,params,data))

class PortalTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name);self.fake=Fake()
        self.patch=patch.multiple(m,DATA=p,DB=p/'db.sqlite3',SETUP_TOKEN='a'*32,SECURE=False,nav_auth=self.fake.auth,lid=self.fake.lid,soul=lambda c:{'connected':True,'failed_imports':2},worker=lambda stop:stop.wait());self.patch.start()
        self.legacy_sync=patch.dict(m.v7.DEFAULT,{'nav_move_sync':False});self.legacy_sync.start()
        self.client=TestClient(m.app);self.client.__enter__();self.h={'X-Music-Requests':'1'}
        self.body={'setup_token':'a'*32,'username':'owner','password':'valid','navidrome_url':'http://nav:4533','lidarr_url':'http://lid:8686','lidarr_key':'test-secret','soularr_url':'http://soul:8265','quality_id':4,'metadata_id':3,'root':'/music','quota':2}
    def tearDown(self):self.client.__exit__(None,None,None);self.legacy_sync.stop();self.patch.stop();self.tmp.cleanup()
    def post(self,path,body):return self.client.post('/api'+path,json=body,headers=self.h)
    def setup_portal(self):self.assertEqual(self.post('/setup',self.body).status_code,200)
    def login(self,name):self.assertEqual(self.post('/login',{'username':name,'password':'valid'}).status_code,200)
    def test_setup_guards_secrets_and_permissions(self):
        self.assertEqual(self.client.get('/api/bootstrap').json()['configured'],False)
        self.assertEqual(self.client.post('/api/setup',json=self.body).status_code,403)
        self.assertEqual(self.post('/setup',self.body|{'setup_token':'wrong'}).status_code,403)
        self.assertEqual(self.post('/setup',self.body|{'username':'listener'}).status_code,403)
        self.assertEqual(self.post('/setup/profiles',self.body).json()['metadata'][0]['compatible'],True)
        self.setup_portal();self.assertEqual(self.post('/setup',self.body).status_code,409)
        s=self.client.get('/api/admin/settings').json();self.assertNotIn('lidarr_key',s);self.assertNotIn('test-secret',str(s));self.assertTrue(s['lidarr_key_set'])
        self.login('listener');self.assertEqual(self.client.get('/api/admin/settings').status_code,403);self.assertEqual(self.client.get('/api/search?q=example').status_code,200)
        self.assertEqual(self.client.post('/api/requests',headers=self.h|{'sec-fetch-site':'cross-site'},json={'mbid':MID}).status_code,403)
    def test_request_approve_refresh_monitor_and_dedupe(self):
        self.setup_portal();self.login('listener')
        j=self.post('/requests',{'mbid':MID}).json();self.assertEqual(j['state'],'pending');jid=j['id'];m.worker_step();self.assertFalse(self.fake.artists)
        self.assertTrue(self.post('/requests',{'mbid':MID}).json()['already_requested']);self.login('friend');self.assertEqual(self.post('/requests',{'mbid':MID}).json()['id'],jid)
        self.login('owner');self.assertEqual(self.post(f'/admin/jobs/{jid}',{'action':'approve'}).status_code,200)
        m.worker_step();self.assertEqual(self.client.get('/api/admin/jobs').json()[0]['state'],'refreshing');self.fake.completed=False;m.worker_step();self.assertEqual(self.client.get('/api/admin/jobs').json()[0]['state'],'refreshing')
        self.fake.completed=True;m.worker_step();self.assertEqual(self.client.get('/api/admin/jobs').json()[0]['state'],'monitored');self.assertEqual(len(self.fake.artists),1)
        a=self.fake.artists[1];self.assertEqual(a['monitorNewItems'],'all');self.assertEqual(a['addOptions']['monitor'],'all');self.assertFalse(a['addOptions']['searchForMissingAlbums'])
        self.assertEqual([x['monitored'] for x in self.fake.albums[1]],[True,True,True,False]);self.assertFalse(any(x[0]=='command' and x[3]['name']=='MissingAlbumSearch' for x in self.fake.calls))
        self.login('listener');p=self.client.get(f'/api/requests/{jid}/progress').json();self.assertEqual((p['complete'],p['albums'],p['monitored']),(1,3,3));self.assertEqual(self.client.get('/api/requests').json()[0]['state'],'monitored')
    def test_existing_artist_preserves_quality_and_path(self):
        self.setup_portal();self.fake.lid({},'artist','POST',data={'foreignArtistId':MID,'artistName':'Existing','qualityProfileId':5,'metadataProfileId':1,'path':'/music/Original','tags':[42],'monitored':False,'monitorNewItems':'none'});self.fake.artists[1]['path']='/music/Original';self.post('/requests',{'mbid':MID});m.worker_step();m.worker_step();a=self.fake.artists[1];self.assertEqual((a['path'],a['qualityProfileId'],a['tags'],a['metadataProfileId']),('/music/Original',5,[42],3));self.assertEqual(len(self.fake.artists),1)
    def test_user_blocking_and_daily_limit(self):
        self.setup_portal();self.login('listener');self.login('owner');self.assertEqual(self.post('/admin/users/listener',{'enabled':True,'auto':True,'quota':1}).status_code,200);self.login('listener');self.assertEqual(self.post('/requests',{'mbid':MID}).json()['state'],'queued');self.assertEqual(self.post('/requests',{'mbid':MID2}).status_code,429);self.login('owner');self.post('/admin/users/listener',{'enabled':False,'auto':False,'quota':1});self.assertEqual(self.post('/login',{'username':'listener','password':'valid'}).status_code,403)
    def test_failed_job_is_retryable(self):
        self.setup_portal();j=self.post('/requests',{'mbid':MID}).json();m.worker_step();orig=self.fake.lid
        with patch.object(m,'lid',side_effect=lambda cfg,path,*a,**kw: {'status':'failed'} if path=='command/7' else orig(cfg,path,*a,**kw)):m.worker_step()
        self.assertEqual(self.client.get('/api/admin/jobs').json()[0]['state'],'failed');self.assertEqual(self.post('/admin/jobs/'+str(j['id']),{'action':'retry'}).status_code,200);m.worker_step();m.worker_step();self.assertEqual(len(self.fake.artists),1);self.assertEqual(self.client.get('/api/admin/jobs').json()[0]['state'],'monitored')
    def test_incompatible_profile(self):
        broken=copy.deepcopy(PROFILE);broken['primaryAlbumTypes'][2]['allowed']=False
        with patch.object(m,'lid',side_effect=lambda cfg,path,*a,**kw:broken if path=='metadataprofile/3' else self.fake.lid(cfg,path,*a,**kw)):
            self.assertEqual(self.post('/setup',self.body).status_code,502)
        self.assertFalse(self.client.get('/api/bootstrap').json()['configured'])
    def test_setup_rejects_auth_bypass(self):
        with patch.object(m,'nav_auth',return_value=('owner',True)):
            self.assertEqual(self.post('/setup',self.body).status_code,400)
    def test_create_dedicated_profile_does_not_edit_template(self):
        original=copy.deepcopy(PROFILE);created={}
        def fake(cfg,path,method='GET',params=None,data=None):
            if path=='metadataprofile' and method=='POST':
                created.update(copy.deepcopy(data),id=9);return created
            if path=='metadataprofile/9':return created
            return self.fake.lid(cfg,path,method,params,data)
        with patch.object(m,'lid',side_effect=fake):
            r=self.post('/setup/create-profile',self.body)
        self.assertEqual(r.status_code,200);self.assertEqual(r.json()['id'],9);self.assertEqual(PROFILE,original)
        self.assertEqual(r.json()['primary'],['album','ep','single']);self.assertEqual(r.json()['secondary'],['studio']);self.assertEqual(r.json()['statuses'],['official'])
    def test_settings_guard_active_jobs(self):
        self.setup_portal();self.post('/requests',{'mbid':MID});self.assertEqual(self.post('/admin/settings',self.body).status_code,409)
if __name__=='__main__':unittest.main()
