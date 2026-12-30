import base64, datetime as dt, json, unittest
from unittest.mock import patch
import app as m
import test_portal
from test_portal import MID, MID2

class V030(unittest.TestCase):
    setUp=test_portal.PortalTest.setUp
    tearDown=test_portal.PortalTest.tearDown
    post=test_portal.PortalTest.post
    setup_portal=test_portal.PortalTest.setup_portal
    login=test_portal.PortalTest.login
    def test_migration_and_assets(self):
        self.setup_portal();self.post('/requests',{'mbid':MID});before=self.client.get('/api/requests').json();old=m.artwork(MID)
        with m.db() as c:c.execute('DROP TABLE community_preferences')
        m.init();self.assertEqual(before,self.client.get('/api/requests').json());self.assertEqual(old,m.artwork(MID));self.assertEqual(m.config()['lidarr_key'],'test-secret')
        self.assertIn('app.js?v=0.11.0',self.client.get('/').text);self.assertEqual(self.client.get('/static/app.js?v=0.11.0').headers['cache-control'],'no-store');self.assertEqual(self.client.get('/healthz').json()['version'],'0.11.0')
    def test_theme_login_logo(self):
        self.setup_portal();png=(m.BASE/'static/icon-192.png').read_bytes();logo='data:image/png;base64,'+base64.b64encode(png).decode()
        for theme in m.THEMES:
            self.assertEqual(self.post('/admin/appearance',{'theme':theme}).json()['theme'],theme)
        r=self.post('/admin/appearance',{'logo':'custom','custom_logo':logo,'login_title':'Welcome','login_message':'My music','login_art':'039','show_developer':False});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.client.get('/branding-icon').content,png);self.assertEqual(self.client.get('/branding-icon').headers['content-type'],'image/png');self.assertEqual(self.client.get('/api/bootstrap').json()['appearance']['login_title'],'Welcome')
        self.assertEqual(self.post('/admin/appearance',{'custom_logo':'data:image/svg+xml;base64,aaa'}).status_code,400)
        self.assertEqual(self.post('/admin/appearance',{'custom_logo':logo+'aaaa'}).status_code,400)
        self.login('listener');self.assertEqual(self.post('/admin/appearance',{'login_title':'evil'}).status_code,403)
    def test_leaderboard_opt_in_and_badges(self):
        self.setup_portal();self.post('/profile/community',{'leaderboard':False});self.login('listener');self.post('/profile/community',{'leaderboard':False});self.post('/requests',{'mbid':MID});self.assertEqual(self.client.get('/api/community/leaderboard').json()['participants'],[])
        self.assertTrue(self.client.get('/api/profile/achievements').json()['badges'][0]['earned']);self.post('/profile/community',{'leaderboard':True});self.login('friend');self.post('/profile/community',{'leaderboard':False});r=self.client.get('/api/community/leaderboard').json();self.assertEqual(r['participants'],[{'name':'listener','requests':1}]);self.assertFalse(r['opted_in']);self.login('listener');self.post('/profile/community',{'leaderboard':False});self.assertFalse(self.client.get('/api/community/leaderboard').json()['participants'])
    def test_random_calendar(self):
        self.setup_portal();self.assertIsNone(self.client.get('/api/discover/random').json()['artist']);self.post('/requests',{'mbid':MID});m.worker_step();m.worker_step();self.assertEqual(self.client.get('/api/discover/random').json()['artist']['mbid'],MID)
        future=str(dt.datetime.now(dt.timezone.utc).date()+dt.timedelta(days=2));a={'title':'Tomorrow','albumType':'Single','monitored':True,'releaseDate':future,'artist':{'artistName':'Artist','foreignArtistId':MID}}
        with patch.object(m,'lid',return_value=[a,a|{'title':'Hidden','monitored':False},a|{'title':'Other','albumType':'Other'}]):
            self.assertEqual([r['title'] for r in self.client.get('/api/calendar').json()['releases']],['Tomorrow'])
    def test_listening_and_weekly(self):
        self.setup_portal();self.login('listener');fav={'foreignArtistId':MID,'artistName':'Favorite','genres':['Rock']};candidate={'foreignArtistId':MID2,'artistName':'New band','genres':['Rock']}
        def fake(base,path,method,**kw):
            self.assertEqual(kw['form']['u'],'listener');self.assertNotIn('p',kw['form']);return {'subsonic-response':{'status':'ok','albumList2':{'album':[{'name':'Album','artist':'Favorite','playCount':12}]}}}
        with patch.object(m,'call',side_effect=fake),patch.object(m,'lid',return_value=[fav,candidate]):
            self.assertEqual(self.client.get('/api/profile/listening').json()['frequent'][0]['play_count'],12);d=self.client.get('/api/discover/weekly').json();self.assertEqual(d['artists'][0]['mbid'],MID2);self.assertEqual(d,self.client.get('/api/discover/weekly').json())
    def test_activity_permissions_and_counts(self):
        self.setup_portal();today=str(dt.datetime.now(dt.timezone.utc).date())+'T12:00:00Z';row={'id':7,'date':today,'eventType':'trackFileImported','artist':{'artistName':'Test'},'album':{'title':'Record'},'sourceTitle':'secret path','data':{'password':'sensitive'}}
        with patch.object(m,'lid',return_value={'records':[row,row,row|{'id':8,'eventType':'downloadImported'}],'totalRecords':3}),patch.object(m,'soul_log_sample',return_value={'connected':True,'events':[]}):
            m.ACTIVITY_CACHE.clear();r=self.client.get('/api/admin/activity');self.assertEqual(r.status_code,200);d=r.json();self.assertEqual(d['lidarr']['daily'][-1]['track_imports'],1);self.assertEqual(d['lidarr']['daily'][-1]['download_imports'],1);self.assertNotIn('sensitive',r.text);self.assertNotIn('secret path',r.text)
        self.login('listener');self.assertEqual(self.client.get('/api/admin/activity').status_code,403)
    def test_soul_stream_redaction(self):
        class FakeResponse:
            status_code=200;headers={'Content-Type':'text/event-stream'}
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def iter_content(self,*a):yield b'data: [INFO] 2026-01-01T11:00:00+0000 Searching token=secret\n\ndata: Download failed for /private/path\n\n'
        class FakeSession:
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def get(self,*a,**kw):return FakeResponse()
        with patch.object(m.requests,'Session',return_value=FakeSession()):
            d=m.soul_log_sample({'soularr_url':'http://soul'});self.assertTrue(d['connected']);self.assertEqual(len(d['events']),2);self.assertNotIn('secret',str(d));self.assertNotIn('/private/path',str(d))
