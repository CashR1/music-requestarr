import datetime as dt, json, sqlite3, unittest
from unittest.mock import patch
import test_portal
from test_portal import MID,MID2
import app as m
import v5 as v

class V050(unittest.TestCase):
    setUp=test_portal.PortalTest.setUp
    tearDown=test_portal.PortalTest.tearDown
    post=test_portal.PortalTest.post
    setup_portal=test_portal.PortalTest.setup_portal
    login=test_portal.PortalTest.login

    def test_upgrade_is_additive(self):
        self.setup_portal();self.post('/requests',{'mbid':MID})
        with m.db() as c:
            c.execute("INSERT INTO v4_badges VALUES('owner','First signal',1)")
            c.execute('DROP TABLE v5_metadata')
        m.init()
        self.assertEqual(len(self.client.get('/api/requests').json()),1)
        self.assertEqual(m.config()['lidarr_key'],'test-secret')
        with m.db() as c:self.assertEqual(c.execute('SELECT count(*) FROM v4_badges').fetchone()[0],1)
        self.assertEqual(self.client.get('/healthz').json()['version'],'0.13.0')

    def test_artist_enrichment_queue_and_attribution(self):
        self.setup_portal()
        d=self.post('/v5/metadata',{'mbids':[MID,MID]}).json()['artists'];self.assertEqual(len(d),1);self.assertTrue(d[0]['pending'])
        def public(provider,path,params,body=None):
            if provider=='mb':return {'id':MID,'name':'Example','country':'US','life-span':{'begin':'2000'},'genres':[{'name':'indie rock'}],'relations':[{'url':{'resource':'https://www.wikidata.org/wiki/Q123'}}]}
            if provider=='wd':return {'entities':{'Q123':{'sitelinks':{'enwiki':{'title':'Example (band)'}},'claims':{'P18':[{'mainsnak':{'datavalue':{'value':'Band.jpg'}}}]}}}}
            if provider=='wiki':return {'query':{'pages':{'1':{'title':'Example (band)','extract':'A music group.'}}}}
            if provider=='commons':return {'query':{'pages':{'1':{'imageinfo':[{'thumburl':'https://upload.wikimedia.org/example.jpg','extmetadata':{'Artist':{'value':'<b>Photographer</b>'},'LicenseShortName':{'value':'CC BY-SA 4.0'}}}]}}}}
            raise AssertionError(provider)
        with patch.object(m,'public_metadata',side_effect=public):v.enrich(MID)
        a=self.post('/v5/metadata',{'mbids':[MID]}).json()['artists'][0]
        self.assertEqual(a['bio'],'A music group.');self.assertEqual(a['photo_credit'],'Photographer')
        self.assertEqual(a['facts']['country'],'US');self.assertFalse(a['pending']);self.assertEqual(a['image'],'/api/v5/photo/'+MID)
        with patch.object(v,'image_bytes',return_value=(b'\xff\xd8\xfftest','image/jpeg')) as image:
            self.assertEqual(self.client.get('/api/v5/photo/'+MID).headers['content-type'],'image/jpeg')
            self.client.get('/api/v5/photo/'+MID);self.assertEqual(image.call_count,1)
        self.post('/v5/preferences',{'images':'abstract'});self.assertIsNone(self.post('/v5/metadata',{'mbids':[MID]}).json()['artists'][0]['image'])
        self.assertEqual(self.client.get('/api/v5/photo/'+MID,follow_redirects=False).status_code,307)
        self.assertEqual(v.photo_url('https://127.0.0.1/private'),'')
        self.assertEqual(v.photo_url('https://upload.wikimedia.org@evil.example/a.jpg'),'')
        self.assertEqual(v.local_cover('/MediaCover/Artists/1/poster.jpg?lastWrite=1'),'/MediaCover/Artists/1/poster.jpg')

    def test_provider_settings_override_permissions(self):
        self.setup_portal()
        self.assertEqual(self.post('/v5/override/'+MID,{'photo':'https://localhost/private'}).status_code,400)
        self.assertEqual(self.post('/v5/override/'+MID,{'bio':'<b>My bio</b>','photo':''}).status_code,200)
        self.assertEqual(self.post('/v5/metadata',{'mbids':[MID]}).json()['artists'][0]['bio'],'My bio')
        self.post('/v5/settings',{'announcement':'hello','navidrome':False,'homepage':['daily']})
        self.login('listener');self.assertEqual(self.client.get('/api/v5/preferences').json()['announcement'],'hello')
        self.assertEqual(self.post('/v5/settings',{}).status_code,403)
        self.assertEqual(self.post('/v5/override/'+MID,{}).status_code,403)
        self.assertEqual(self.post('/v5/backup',{}).status_code,403)
        self.assertEqual(self.client.get('/api/v5/nav-info/'+MID).json(),{})

    def test_bookmarks_follow_voting_notifications(self):
        self.setup_portal();self.login('listener');jid=self.post('/requests',{'mbid':MID}).json()['id']
        self.post('/v5/saved',{'mbid':MID,'bookmark':True,'follow':True,'shared':True})
        self.assertEqual(self.client.get('/api/v5/saved').json()['artists'][0]['mbid'],MID)
        self.post('/v5/vote/'+str(jid),{'enabled':True});self.post('/v5/vote/'+str(jid),{'enabled':True})
        self.assertEqual(self.client.get('/api/v5/votes').json()['requests'][0]['votes'],1)
        with m.db() as c:v.notify(c,'listener','test',MID,'New release')
        self.login('friend');self.assertEqual(self.client.get('/api/v5/saved').json()['artists'],[])
        self.assertEqual(self.client.get('/api/v5/notifications').json()['unread'],0)
        self.assertEqual(len(self.client.get('/api/v5/recommendations').json()['artists']),1)
        self.login('listener');self.assertEqual(self.client.get('/api/v5/notifications').json()['unread'],1)
        self.post('/v5/notifications',{'all':True});self.assertEqual(self.client.get('/api/v5/notifications').json()['unread'],0)
        self.post('/v5/saved',{'mbid':MID,'bookmark':False,'follow':False});self.assertFalse(self.client.get('/api/v5/recommendations').json()['artists'])

    def test_xp_competition_showcase_clubs(self):
        self.setup_portal();self.post('/v4/competition',{'enabled':False});self.post('/v5/preferences',{'showcase':False});self.login('listener');self.post('/v4/competition',{'enabled':False});self.post('/v5/preferences',{'showcase':False});self.post('/requests',{'mbid':MID})
        self.assertGreaterEqual(self.client.get('/api/v5/xp').json()['xp'],20)
        self.assertEqual(self.client.get('/api/v5/showcases').json()['profiles'],[])
        self.post('/v5/preferences',{'showcase':True,'share_taste':True})
        cid=self.post('/v5/clubs',{'name':'Emo club','description':'Music fans'}).json()['id']
        self.post('/v5/clubs/'+str(cid),{'action':'recommend','mbid':MID})
        self.post('/v4/competition',{'enabled':True})
        self.login('friend');self.post('/v4/competition',{'enabled':False});self.post('/v5/preferences',{'showcase':False})
        self.assertEqual(self.client.get('/api/v5/showcases').json()['profiles'][0]['name'],'listener')
        self.assertEqual(self.post('/v5/clubs/'+str(cid),{'action':'delete'}).status_code,403)
        self.assertEqual(self.post('/v5/clubs/'+str(cid),{'action':'join'}).status_code,200)
        self.assertEqual(self.client.get('/api/v5/clubs').json()['clubs'][0]['members'],2)
        self.assertEqual(self.client.get('/api/v5/seasons').json()['current'][0]['participants'][0]['name'],'listener')
        self.login('listener');self.post('/v4/competition',{'enabled':False});self.post('/v5/preferences',{'showcase':False})
        self.assertEqual(self.client.get('/api/v5/showcases').json()['profiles'],[])
        self.assertEqual(self.client.get('/api/v5/seasons').json()['current'][0]['participants'],[])

    def test_backup_is_real_sqlite(self):
        self.setup_portal();self.post('/requests',{'mbid':MID})
        f=self.post('/v5/backup',{}).json()['file'];p=m.DATA/'backups'/f
        self.assertTrue(p.exists())
        with sqlite3.connect(p) as c:self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertEqual(c.execute('SELECT count(*) FROM jobs').fetchone()[0],1)

    def test_discography_and_advanced_filters(self):
        self.setup_portal();m.ACTIVITY_CACHE.clear()
        def fake(provider,path,params,body=None):
            if '/release-group' in path:return {'release-groups':[{'id':MID2,'title':'Album','primary-type':'Album','first-release-date':'2024'}],'release-group-count':1}
            if provider=='mb':return {'artists':[{'id':MID,'name':'One','country':'US'},{'id':MID2,'name':'Two'}]}
            return [{'artist_mbid':MID,'total_listen_count':1000},{'artist_mbid':MID2,'total_listen_count':20}]
        with patch.object(m,'public_metadata',side_effect=fake):
            d=self.client.get('/api/v5/releases/'+MID).json();self.assertEqual(d['releases'][0]['status'],'not tracked')
            r=self.client.get('/api/v5/discovery?mode=underground&q=rock&country=US&decade=1990').json();self.assertEqual(r['artists'][0]['mbid'],MID2)
            self.assertEqual(self.client.get('/api/v5/discovery?mode=filter&country=USA').status_code,400)
        self.post('/v5/settings',{'cover_art':False})
        with patch.object(m,'public_metadata',side_effect=fake):self.assertIsNone(self.client.get('/api/v5/releases/'+MID).json()['releases'][0]['image'])

    def test_follow_detection_deduplicates(self):
        self.setup_portal();self.post('/requests',{'mbid':MID});m.worker_step();m.worker_step()
        self.post('/v5/saved',{'mbid':MID,'follow':True});m.ACTIVITY_CACHE.clear()
        v.follow_poll();a=self.client.get('/api/v5/notifications').json()['notifications'];self.assertTrue(any('imported files' in x['message'] for x in a))
        with m.db() as c:c.execute('UPDATE v5_follow_state SET checked=0')
        self.fake.albums[1].append({'id':999,'albumType':'Single','title':'New single','statistics':{'totalTrackCount':1,'trackFileCount':1}})
        v.follow_poll();a=self.client.get('/api/v5/notifications').json()['notifications'];self.assertTrue(any('New indexed release' in x['message'] for x in a))
        with m.db() as c:c.execute('UPDATE v5_follow_state SET checked=0')
        v.follow_poll();self.assertEqual(len(self.client.get('/api/v5/notifications').json()['notifications']),len(a))

if __name__=='__main__':unittest.main()
