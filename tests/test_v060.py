import copy, json, os, shutil, subprocess, time, unittest
from pathlib import Path
from unittest.mock import patch
import app as m
import v6 as v
from test_portal import PortalTest

class V060(unittest.TestCase):
    setUp=PortalTest.setUp
    tearDown=PortalTest.tearDown
    post=PortalTest.post
    setup_portal=PortalTest.setup_portal
    login=PortalTest.login

    def services(self):
        self.setup_portal()
        artist={'id':7,'artistName':'Test Artist','monitored':True,'monitorNewItems':'all'}
        albums=[{'id':11,'artistId':7,'artist':artist.copy(),'title':'First','monitored':True},{'id':12,'artistId':7,'artist':artist.copy(),'title':'Second','monitored':False}]
        orig=self.fake.lid
        def lid(cfg,path,method='GET',params=None,data=None):
            if path=='artist/7':
                if method=='PUT':artist.update(data)
                return copy.deepcopy(artist)
            if path=='album':return copy.deepcopy(albums)
            if path=='album/monitor':
                for a in albums:
                    if a['id'] in data['albumIds']:a['monitored']=data['monitored']
                return {}
            if path in ('album/11','album/12'):return copy.deepcopy(next(a for a in albums if a['id']==int(path.split('/')[-1])))
            if path=='queue':return {'totalRecords':0,'records':[]}
            if path=='wanted/missing':
                wanted=[a for a in albums if a['monitored'] and artist['monitored']]
                return {'totalRecords':len(wanted),'records':copy.deepcopy(wanted)}
            return orig(cfg,path,method,params,data)
        return artist,albums,lid

    def test_admin_only_and_config(self):
        self.setup_portal();self.login('listener')
        for path in ('wanted','scan','issues','repairs','settings','overview'):
            self.assertEqual(self.client.get('/api/v6/'+path).status_code,403,path)
        self.assertEqual(self.post('/v6/monitor',{'kind':'artist','id':7,'action':'pause','confirm':True}).status_code,403)
        self.login('owner')
        self.assertFalse(self.client.get('/api/v6/settings').json()['auto_pause_albums'])
        self.assertEqual(self.post('/v6/settings',{'failure_limit':1}).status_code,400)
        self.assertEqual(self.post('/v6/settings',{'failure_limit':6}).json()['failure_limit'],6)

    def test_artist_none_and_restore(self):
        artist,albums,lid=self.services()
        with patch.object(m,'lid',side_effect=lid):
            self.assertEqual(self.post('/v6/monitor',{'kind':'artist','id':7,'action':'pause','confirm':False}).status_code,400)
            r=self.post('/v6/monitor',{'kind':'artist','id':7,'action':'pause','confirm':True})
            self.assertEqual(r.status_code,200,r.text);self.assertFalse(artist['monitored']);self.assertEqual(artist['monitorNewItems'],'none');self.assertFalse(albums[0]['monitored'])
            self.assertEqual(self.client.get('/api/v6/wanted').json()['total'],0)
            r=self.post('/v6/monitor',{'kind':'artist','id':7,'action':'restore','confirm':True})
            self.assertEqual(r.status_code,200,r.text);self.assertTrue(artist['monitored']);self.assertEqual(artist['monitorNewItems'],'all');self.assertEqual([a['monitored'] for a in albums],[True,False])

    def test_attempt_evidence_and_album_pause(self):
        artist,albums,lid=self.services();root=Path(self.tmp.name)/'soul';root.mkdir()
        (root/'search_attempts.json').write_text(json.dumps({'11':{'attempts':5,'last_failed':'2026-01-01T00:00:00'}}))
        with patch.object(m,'lid',side_effect=lid),patch.dict(os.environ,{'SOULARR_DATA_DIR':str(root)}):
            w=self.client.get('/api/v6/wanted').json()
            self.assertEqual(w['rows'][0]['state'],'repeated failures')
            self.assertEqual(self.post('/v6/monitor',{'kind':'album','id':11,'action':'pause','confirm':True}).status_code,200)
            self.assertFalse(albums[0]['monitored']);self.assertTrue(artist['monitored'])
            self.assertEqual(self.post('/v6/monitor',{'kind':'album','id':11,'action':'restore','confirm':True}).status_code,200)
            self.assertTrue(albums[0]['monitored'])

    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg needed for a silent synthetic test file')
    def test_single_scan_preview_repair_undo(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';folder=root/'Test Artist'/'One Track';folder.mkdir(parents=True)
        p=folder/'Track.flac'
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t','0.3','-metadata','title=Track','-metadata','artist=Wrong','-metadata','album=Original','-metadata','musicbrainz_albumtype=single','-y',str(p)],check=True)
        original=p.read_bytes();(folder/'cover.jpg').write_bytes(b'fixture')
        os.utime(p,(time.time()-1200,)*2)
        # A multi-track album is never classified as a single.
        two=root/'Test Artist'/'Two Tracks';two.mkdir();shutil.copy2(p,two/'A.flac');shutil.copy2(p,two/'B.flac')
        with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root),'MUSIC_LIBRARY_WRITE_ENABLED':'true'}),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library()
            self.assertEqual(v.scan_state()['status'],'complete')
            d=self.client.get('/api/v6/issues?kind=missed%20single').json();self.assertEqual(d['total'],1)
            r=d['rows'][0];ident=r['id']
            self.assertEqual(self.post('/v6/single',{'id':ident,'action':'preview','move':True}).json()['changes']['album'],'Singles')
            self.assertEqual(self.post('/v6/single',{'id':ident,'action':'repair','move':True,'confirm':True}).status_code,400)
            res=self.post('/v6/single',{'id':ident,'action':'repair','move':True,'confirm':True,'tagger_paused':True})
            self.assertEqual(res.status_code,200,res.text);rid=res.json()['id'];dest=root/'Test Artist'/'Singles'/'Track.flac'
            self.assertFalse(p.exists());self.assertEqual(v.tags(dest)['album'],'Singles');self.assertEqual(v.tags(dest)['albumartist'],'Test Artist')
            u=self.post('/v6/undo',{'id':rid,'confirm':True,'tagger_paused':True});self.assertEqual(u.status_code,200,u.text);self.assertFalse(dest.exists());self.assertEqual(p.read_bytes(),original)

    def test_path_escape_rejected(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';root.mkdir()
        with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root)}):
            with self.assertRaises(m.HTTPException):v.safe_path('../outside/file.mp3')
            outside=Path(self.tmp.name)/'outside';outside.mkdir();(root/'escape').symlink_to(outside,target_is_directory=True)
            with self.assertRaises(m.HTTPException):v.safe_path('escape/file.mp3')
