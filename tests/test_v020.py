import copy, hashlib, json, sqlite3, unittest, xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch
import test_portal
from test_portal import MID
import app as m

class UpgradeTests(unittest.TestCase):
    def test_art_pool(self):
        files=list((m.BASE/'static/art').glob('*.svg'))
        self.assertEqual(len(files),300)
        self.assertEqual(len({hashlib.sha256(f.read_bytes()).digest() for f in files}),300)
        for f in files: ET.parse(f)
        self.assertEqual(m.artwork(MID),m.artwork(MID.upper()))
        self.assertTrue((m.BASE/m.artwork(MID).lstrip('/')).exists())

class NewPortalTest(unittest.TestCase):
    setUp=test_portal.PortalTest.setUp
    tearDown=test_portal.PortalTest.tearDown
    post=test_portal.PortalTest.post
    setup_portal=test_portal.PortalTest.setup_portal
    login=test_portal.PortalTest.login
    def test_appearance_permission_and_export(self):
        self.setup_portal();self.assertEqual(self.post('/admin/appearance',{'name':'My Radio','show_developer':False,'theme':'midnight'}).status_code,200)
        b=self.client.get('/api/bootstrap').json();self.assertEqual(b['appearance']['name'],'My Radio');self.assertFalse(b['appearance']['show_developer'])
        self.assertNotIn('test-secret',str(self.client.get('/api/admin/export').json()))
        self.assertTrue(self.client.get('/api/admin/audit').json());self.login('listener');self.assertEqual(self.post('/admin/appearance',{'name':'bad'}).status_code,403);self.assertEqual(self.client.get('/api/admin/export').status_code,403)
    def test_artist_community_and_profile(self):
        self.setup_portal();self.post('/requests',{'mbid':MID});m.worker_step();m.worker_step()
        a=self.client.get('/api/artists/'+MID).json();self.assertEqual((a['total'],a['complete']),(3,1));self.assertTrue(a['request']);self.assertEqual(a['image'],m.artwork(MID))
        self.assertEqual(self.client.get('/api/community').json()['recent'][0]['mbid'],MID);self.assertEqual(self.client.get('/api/profile').json()['counts']['monitored'],1)
        self.assertEqual(self.client.get('/api/artwork/'+MID).status_code,200)
        self.assertEqual(self.post('/profile/revoke',{}).status_code,200)
    def test_nav_per_user_and_reconnect(self):
        self.setup_portal();self.login('listener')
        def fake(base,path,method,**kw):
            self.assertEqual(kw['form']['u'],'listener');self.assertIn('t',kw['form']);self.assertNotIn('p',kw['form'])
            return {'subsonic-response':{'status':'ok','albumList2':{'album':[{'id':'1','name':'Example','artist':'Artist'}]}}}
        with patch.object(m,'call',side_effect=fake):self.assertEqual(self.client.get('/api/library/recent').json()[0]['title'],'Example')
        with m.NAV_LOCK:m.NAV_SESSIONS.clear()
        self.assertEqual(self.client.get('/api/library/recent').status_code,409)
    def test_additive_database(self):
        self.setup_portal();self.post('/requests',{'mbid':MID});before=self.client.get('/api/requests').json()
        # Simulate original v0.1 tables, keeping its data and dropping v0.2 additions.
        with m.db() as c:
            c.executescript('DROP TRIGGER audit_job_insert; DROP TRIGGER audit_job_state; DROP TABLE audit; DROP TABLE appearance;')
        m.init();self.assertEqual(self.client.get('/api/requests').json(),before);self.assertTrue(self.client.get('/api/bootstrap').json()['configured']);self.assertEqual(m.config()['lidarr_key'],'test-secret')
    def test_pwa(self):
        self.assertEqual(self.client.get('/sw.js').status_code,200);self.assertEqual(self.client.get('/static/manifest.webmanifest').status_code,200)
        self.assertEqual(self.client.get('/static/favicon.svg').status_code,200)
