"""V0.10 history, privacy, recaps, safe clones and personal mixes."""
import base64, datetime as dt, hashlib, io, os, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import app as m
import v10, v9, fileops
import test_portal

class V0100(unittest.TestCase):
    setUp=test_portal.PortalTest.setUp
    tearDown=test_portal.PortalTest.tearDown
    setup_portal=test_portal.PortalTest.setup_portal
    login=test_portal.PortalTest.login
    post=test_portal.PortalTest.post
    def get(self,path):
        r=self.client.get('/api/v10/'+path)
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def send(self,path,body):
        r=self.post('/v10/'+path,body)
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def history(self):
        self.setup_portal();self.login('listener');self.login('owner')
        path=Path(self.tmp.name)/'navidrome.db'
        with sqlite3.connect(path) as c:
            c.executescript("""
            CREATE TABLE user(id TEXT PRIMARY KEY,user_name TEXT);
            CREATE TABLE media_file(id TEXT PRIMARY KEY,title TEXT,album_artist TEXT,album_artist_id TEXT,album TEXT,album_id TEXT,genre TEXT,duration REAL,year INTEGER);
            CREATE TABLE scrobbles(id INTEGER PRIMARY KEY,media_file_id TEXT,user_id TEXT,submission_time INTEGER);
            CREATE TABLE annotation(user_id TEXT,item_id TEXT,item_type TEXT,play_count INTEGER,play_date TEXT);
            INSERT INTO user VALUES('u1','owner'),('u2','listener'),('u3','notportal');
            INSERT INTO media_file VALUES('s1','One','Artist','a1','Record','b1','Rock',180,2025),('s2','Two','Artist','a1','Record','b1','Emo',240,2025),('s3','Three','Other','a2','Else','b2','Jazz',200,2024);
            INSERT INTO annotation VALUES('u1','s1','media_file',10,'2026-12-10'),('u1','s2','media_file',1,'2026-12-11'),('u2','s3','media_file',8,'2026-12-11');
            """)
            ts=int(dt.datetime(2026,12,10,12,tzinfo=dt.timezone.utc).timestamp())
            c.executemany('INSERT INTO scrobbles VALUES(?,?,?,?)',[(1,'s1','u1',ts),(2,'s1','u1',ts+5),(3,'s2','u1',ts+86400),(4,'s3','u2',ts),(5,'s3','u3',ts)])
        return path
    def test_history_import_idempotent_readonly_and_isolated(self):
        path=self.history();before=hashlib.sha256(path.read_bytes()).hexdigest()
        with patch.object(v10,'source_path',return_value=path):
            v10.history_sync();v10.history_sync()
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),before)
        d=self.get('listening');self.assertTrue(d['historical'],v10.STATUS);self.assertEqual(d['plays'],3);self.assertEqual(d['lifetime_plays'],11);self.assertEqual(d['listened'],2);self.assertEqual(d['complete'],1)
        self.assertEqual(d['taste'],{'Rock':10,'Emo':1})
        self.assertEqual(self.get('recap?kind=monthly&date=2026-12-10')['plays'],3)
        self.assertEqual(self.get('recap?kind=daily&date=2026-12-10')['plays'],2)
        self.assertEqual(self.get('recap?kind=yearly&date=2026-12-10')['seconds'],600)
        self.assertEqual(self.get('recap?kind=weekly&date=2026-12-10')['new_songs'],2)
        self.assertEqual(self.get('recap?kind=yearly&date=2025-12-10')['plays'],0)
        self.login('listener');self.assertEqual(self.get('listening')['plays'],1);self.assertEqual(self.get('listening')['lifetime_plays'],8)
        self.assertEqual(self.client.get('/api/v10/history-status').status_code,403)
        self.assertEqual(len(v9.observations('owner')),2)
    def test_incremental_wal_history(self):
        path=self.history()
        src=sqlite3.connect(path)
        try:
            src.execute('PRAGMA journal_mode=WAL')
            with patch.object(v10,'source_path',return_value=path):
                v10.history_sync()
                ts=int(dt.datetime(2026,12,12,1,tzinfo=dt.timezone.utc).timestamp())
                src.execute('INSERT INTO scrobbles VALUES(?,?,?,?)',(6,'s1','u1',ts));src.commit()
                v10.history_sync();v10.history_sync()
            self.assertEqual(self.get('listening')['plays'],4)
            self.assertEqual(self.get('recap?kind=daily&date=2026-12-11&tz=America/New_York')['plays'],2)
        finally:src.close()
    def test_profile_privacy_images_and_wrapped(self):
        path=self.history()
        with patch.object(v10,'source_path',return_value=path):v10.history_sync()
        im=Image.new('RGB',(12,12),'red');f=io.BytesIO();im.save(f,'PNG')
        self.send('profile',{'display_name':'Cash','bio':'Music fan','avatar':base64.b64encode(f.getvalue()).decode(),'share_wrapped':True})
        self.assertEqual(self.get('profile')['display_name'],'Cash')
        self.assertEqual(self.client.get('/api/v10/profile-image?name=owner').headers['content-type'],'image/webp')
        self.assertEqual(self.post('/v10/profile',{'avatar':'not-an-image'}).status_code,400)
        self.assertEqual(self.post('/v5/preferences',{'showcase':False}).status_code,200)
        self.login('listener');self.assertEqual(self.client.get('/api/v10/profile-image?name=owner').status_code,404)
        self.assertFalse(any(p['name']=='owner' for p in self.get('community?year=2026')['wrapped']))
        self.login('owner');self.assertEqual(self.post('/v5/preferences',{'showcase':True}).status_code,200)
        self.login('listener');self.assertEqual(self.get('community?year=2026')['wrapped'][0]['plays'],3)
        self.assertIsNone(next(p for p in self.get('community')['people'] if p['name']=='owner')['match'])
    def test_mix_playlist_ownership(self):
        self.setup_portal()
        def nav(req,path,params=None):
            if path=='getRandomSongs':return {'randomSongs':{'song':[{'id':'a','title':'One','artist':'X','coverArt':'al-b','albumId':'b'}]}}
            if path=='createPlaylist':return {'playlist':{'id':'playlist'}}
            raise AssertionError(path)
        with patch.object(m,'nav_user_call',side_effect=nav):
            mixes=self.get('mixes')['mixes'];self.assertEqual(len(mixes),1)
            mid=mixes[0]['id'];self.assertTrue(self.send('playlist',{'id':mid})['created'])
            self.login('listener');self.assertEqual(self.post('/v10/playlist',{'id':mid}).status_code,404)
    def test_clone_independent_and_fallback(self):
        p=Path(self.tmp.name)/'original';q=p.with_name('copy');p.write_bytes(b'original music bytes')
        method=fileops.copy_file(p,q)['copy_method'];self.assertIn(method,('reflink','stream copy'))
        q.write_bytes(b'edited');self.assertEqual(p.read_bytes(),b'original music bytes')
        r=p.with_name('fallback')
        with patch.object(fileops,'fcntl',None):self.assertEqual(fileops.copy_file(p,r)['copy_method'],'stream copy')
        self.assertEqual(p.read_bytes(),r.read_bytes())
    def test_no_auth(self):
        for path in ('listening','recap','community','profile','mixes','history-status','profile-image?name=owner'):
            self.assertEqual(self.client.get('/api/v10/'+path).status_code,401)
