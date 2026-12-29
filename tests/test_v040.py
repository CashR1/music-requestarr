import datetime as dt, json, unittest
from unittest.mock import patch
import app as m
import test_portal
from test_portal import MID, MID2

class V040(unittest.TestCase):
    setUp=test_portal.PortalTest.setUp
    tearDown=test_portal.PortalTest.tearDown
    post=test_portal.PortalTest.post
    setup_portal=test_portal.PortalTest.setup_portal
    login=test_portal.PortalTest.login
    def test_bulk_quota_timeline_and_migration(self):
        self.setup_portal();self.login('listener')
        self.assertEqual(self.post('/v4/bulk',{'mbids':['invalid']}).status_code,400)
        data=self.post('/v4/bulk',{'mbids':[MID,MID,MID2]}).json()['results'];self.assertEqual(len(data),2);self.assertTrue(all(r['ok'] for r in data));jid=data[0]['id']
        self.assertEqual(self.client.get('/api/v4/timeline/'+str(jid)).json()['events'][0]['state'],'pending')
        self.login('friend');self.assertEqual(self.client.get('/api/v4/timeline/'+str(jid)).status_code,404)
        self.login('owner');self.post('/admin/jobs/'+str(jid),{'action':'approve'});m.worker_step();m.worker_step()
        states=[r['state'] for r in self.client.get('/api/v4/timeline/'+str(jid)).json()['events']];self.assertIn('queued',states);self.assertIn('monitored',states)
        with m.db() as c:c.execute('DELETE FROM v4_job_events')
        m.init();self.assertEqual(len(self.client.get('/api/v4/timeline/'+str(jid)).json()['events']),1)
        self.assertEqual(m.config()['lidarr_key'],'test-secret')
    def test_bulk_respects_daily_limit(self):
        self.setup_portal();self.login('listener');self.login('owner');self.post('/admin/users/listener',{'enabled':True,'auto':False,'quota':1});self.login('listener')
        rows=self.post('/v4/bulk',{'mbids':[MID,MID2]}).json()['results'];self.assertTrue(rows[0]['ok']);self.assertFalse(rows[1]['ok']);self.assertIn('limit',rows[1]['error'])
    def test_discovery_shapes_filters_and_disabled(self):
        self.setup_portal();self.post('/requests',{'mbid':MID});m.worker_step();m.worker_step();m.ACTIVITY_CACHE.clear()
        def metadata(provider,path,params,body=None):
            if '/stats/' in path:return {'payload':{'artists':[{'artist_mbid':MID,'artist_name':'Known','listen_count':5},{'artist_mbid':MID2,'artist_name':'New','listen_count':2},{'artist_name':'Unmapped'}]}}
            if 'lb-radio' in path:return {MID2:[{'similar_artist_mbid':MID2,'similar_artist_name':'New'}],MID:[{'similar_artist_mbid':MID,'similar_artist_name':'Seed'}]}
            if provider=='mb':return {'artists':[{'id':MID,'name':'Known'},{'id':MID2,'name':'New'}]}
            return [{'artist_mbid':MID2,'total_listen_count':999},{'artist_mbid':MID,'total_listen_count':1}]
        with patch.object(m,'public_metadata',side_effect=metadata):
            self.assertEqual([x['mbid'] for x in self.client.get('/api/v4/discovery?hide=true').json()['artists']],[MID2]);self.assertEqual(len(self.client.get('/api/v4/discovery?mode=similar&q='+MID).json()['artists']),1);self.assertEqual(self.client.get('/api/v4/stats').json()['requests']['discovery_streak'],1)
            d=self.client.get('/api/v4/discovery?mode=genre_popular&q=rock').json();self.assertEqual(d['artists'][0]['mbid'],MID2);self.assertIn('within this page',d['note'])
            self.assertEqual(self.client.get('/api/v4/discovery?mode=genre&q=%22%3A').status_code,400)
        self.post('/v4/integrations',{'discovery':False});self.assertEqual(self.client.get('/api/v4/discovery').status_code,403);self.assertEqual(self.client.get('/api/v4/discovery?mode=artist&q=test').status_code,200)
    def test_slskd_secret_permissions_and_progress(self):
        self.setup_portal();r=self.post('/v4/integrations',{'slskd_url':'http://slskd:5030','slskd_key':'private-test-key'});self.assertEqual(r.status_code,200)
        self.assertNotIn('private-test-key',self.client.get('/api/v4/integrations').text);self.assertNotIn('private-test-key',self.client.get('/api/admin/export').text)
        data=[{'username':'private-peer','directories':[{'directory':'private-dir','files':[{'filename':'private-dir\\song.flac','state':'InProgress','size':100,'bytesTransferred':25,'averageSpeed':1024}]}]}]
        with patch.object(m,'call',return_value=data) as c:
            m.ACTIVITY_CACHE.clear();r=self.client.get('/api/v4/transfers');self.assertEqual(r.json()['rows'][0]['percent'],25);self.assertNotIn('private-dir',r.text);self.assertNotIn('private-peer',r.text);self.assertEqual(c.call_args.kwargs['headers']['X-API-Key'],'private-test-key')
        self.login('listener');self.assertEqual(self.client.get('/api/v4/transfers').status_code,403);self.assertEqual(self.post('/v4/integrations',{}).status_code,403)
        self.login('owner');self.post('/v4/integrations',{'slskd_url':'http://other'});self.assertFalse(self.client.get('/api/v4/integrations').json()['slskd_key_set'])
    def test_collection_user_scope(self):
        self.setup_portal();self.login('listener')
        with patch.object(m,'nav_user_call',return_value={'artists':{'index':[{'artist':[{'id':'local-id','name':'Example','musicBrainzId':MID,'albumCount':2}]}]}}) as c:
            d=self.client.get('/api/v4/collection?q=exam').json();self.assertEqual(d['total'],1);self.assertEqual(d['artists'][0]['mbid'],MID);self.assertEqual(c.call_args.args[1],'getArtists')
    def test_listening_snapshots_competitions_and_erase(self):
        self.setup_portal();self.post('/v4/competition',{'enabled':False});self.login('listener');self.post('/v4/competition',{'enabled':False});self.post('/requests',{'mbid':MID});today=dt.date(2026,12,16);album={'id':'private-album','artist':'private-artist','genre':'Rock','playCount':100}
        with patch.object(m,'day_utc',return_value=str(today-dt.timedelta(days=1))),patch.object(m,'library_albums',return_value=[album]):self.assertEqual(self.post('/v4/listening-sync',{}).status_code,200)
        with patch.object(m,'day_utc',return_value=str(today)),patch.object(m,'library_albums',return_value=[album|{'playCount':130},{'id':'new','artist':'New','genre':'Pop','playCount':900}]):
            self.post('/v4/listening-sync',{});d=self.client.get('/api/v4/stats').json();self.assertEqual(d['listening']['weekly_plays'],30);self.assertEqual(d['listening']['weekly_intervals'],1);self.assertEqual(len(d['badges']),26);self.assertNotIn('private-album',str(d));self.assertNotIn('private-artist',str(d));self.assertEqual(self.client.get('/api/v4/competition').json()['participants'],[])
            self.post('/v4/competition',{'enabled':True});self.login('friend');self.post('/v4/competition',{'enabled':False});r=self.client.get('/api/v4/competition');self.assertEqual(r.json()['participants'][0]['weekly_plays'],30);self.assertNotIn('private-album',r.text);self.assertNotIn('Rock',r.text)
            self.login('listener');self.post('/v4/competition',{'enabled':False});self.assertFalse(self.client.get('/api/v4/competition').json()['participants']);self.post('/v4/listening-clear',{'confirm':True});self.assertEqual(self.client.get('/api/v4/stats').json()['listening']['sample_days'],0)
    def test_library_health_snapshot_and_errors(self):
        self.setup_portal();m.ACTIVITY_CACHE.clear();a={'foreignArtistId':MID,'statistics':{'sizeOnDisk':123,'trackFileCount':7,'albumCount':2}}
        def fake(cfg,path,*args,**kw):
            if path=='artist':return [a]
            if path=='wanted/missing':return {'totalRecords':2,'records':[{'title':'Missing','artist':{'artistName':'A'}}]}
            raise AssertionError(path)
        event={'artist':'A','title':'B','event':'downloadFailed','date':'2026-12-16'}
        with patch.object(m,'lid',side_effect=fake),patch.object(m,'activity_history',return_value={'events':[event,event],'note':'sample'}):
            d=self.client.get('/api/v4/library-health').json();self.assertEqual(d['totals']['sizeOnDisk'],123);self.assertEqual(d['missing_count'],2);self.assertEqual(d['growth'][0]['trackFileCount'],7);self.assertEqual(d['repeated_errors'][0]['count'],2)
        self.login('listener');self.assertEqual(self.client.get('/api/v4/library-health').status_code,403)
