"""V0.8 regression: real audio and guarded cleanup, private listening and discovery."""
import os, shutil, time, unittest, json
from pathlib import Path
from unittest.mock import patch
from mutagen.flac import FLAC
from mutagen.id3 import ID3, TXXX
import app as m
import v7 as t
import v8
import test_v077

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg required')
class V080(unittest.TestCase):
    setUp=test_v077.SinglesAndGenres.setUp
    tearDown=test_v077.SinglesAndGenres.tearDown
    post=test_v077.SinglesAndGenres.post
    setup_portal=test_v077.SinglesAndGenres.setup_portal
    login=test_v077.SinglesAndGenres.login
    env=test_v077.SinglesAndGenres.env
    apply=test_v077.SinglesAndGenres.apply
    start=test_v077.SinglesAndGenres.start
    create=test_v077.SinglesAndGenres.create
    request=test_v077.SinglesAndGenres.request
    issues=test_v077.SinglesAndGenres.issues

    def test_split_album_complete_group_and_preserve_recording(self):
        self.start()
        a=self.create('A','Album','One',album='Album',release='album')
        b=self.create('A','Album','Two',album='Album',release='album',suffix='mp3')
        clean=self.create('A','Another','Three',album='Another',release='album')
        recording=FLAC(a)['musicbrainz_trackid']
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            t.scan_library()
            findings=self.issues('split albums');self.assertEqual(len(findings),2)
            plan=self.request('/v72/plan',{'ids':[findings[0]['id']],'operation':'split_album','fast':True})
            self.assertEqual(plan['eligible'],2);self.assertEqual(self.apply(plan)['status'],'complete')
            self.assertNotIn('musicbrainz_albumid',FLAC(a));self.assertNotIn('TXXX:MusicBrainz Album Id',ID3(b))
            self.assertEqual(recording,FLAC(a)['musicbrainz_trackid']);self.assertIn('musicbrainz_albumid',FLAC(clean))
            self.assertNotIn('requestarr_albumid',FLAC(a))
            t.scan_library();self.assertEqual(self.issues('split albums'),[])
            self.request('/v7/settings',{'remove_album_ids':True})
            t.scan_library();self.assertEqual(len(self.issues('split albums')),1)

    def test_distinct_id_namespaces_not_conflict(self):
        self.start()
        a=self.create('A','Album','One',album='Album',release='album')
        b=self.create('A','Album','Two',album='Album',release='album')
        for p in (a,b):
            f=FLAC(p);f['musicbrainz_albumid']=['same'];f['musicbrainz_releasegroupid']=['same-group'];f['discogsreleaseid']=['other-provider'];f.save();os.utime(p,(time.time()-1800,)*2)
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            t.scan_library();self.assertEqual(self.issues('split albums'),[])

    def test_new_unidentified_track_triggers_conflicting_album_cleanup(self):
        self.start();a=self.create('A','Album','One',album='Album',release='album')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'auto_apply':True,'auto_singles':False,'auto_single_move':False})
            t.scan_library()
            b=self.create('A','Album','Two',album='Album',release='album')
            f=FLAC(b);del f['musicbrainz_albumid'];del f['musicbrainz_releasegroupid'];f.save();os.utime(b,(time.time()-1800,)*2)
            t.scan_library(apply=True,new_only=True)
            self.assertNotIn('musicbrainz_albumid',FLAC(a));self.assertNotIn('musicbrainz_releasegroupid',FLAC(a));self.assertIn('musicbrainz_trackid',FLAC(a))

    def test_empty_cleanup_scope_and_stale_folder(self):
        self.start();self.create('A','Album','One',album='Album',release='album')
        empty=self.root/'A'/'Empty';empty.mkdir();os.utime(empty,(time.time()-1800,)*2)
        stale=self.root/'A'/'Stale';stale.mkdir();os.utime(stale,(time.time()-1800,)*2)
        singles=self.root/'A'/'Singles';singles.mkdir()
        blocked=self.root/'A'/'Blocked';blocked.mkdir();(blocked/'notes.txt').write_text('Keep')
        artist=self.root/'B';artist.mkdir()
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            t.scan_library();self.assertTrue(empty.exists())
            data=self.client.get('/api/v8/folders').json();self.assertEqual({r['path'] for r in data['rows']},{'A/Empty','A/Stale'})
            (stale/'new.flac').write_bytes(b'new file')
            j=self.request('/v8/folders/clean',{'all':True});t.process_job()
            result=t.obj('v7_jobs',j['id']);self.assertEqual(result['status'],'partial')
            self.assertFalse(empty.exists());self.assertTrue((stale/'new.flac').exists());self.assertTrue(singles.exists());self.assertTrue(artist.exists());self.assertTrue(blocked.exists())
            self.login('listener');self.assertEqual(self.client.get('/api/v8/folders').status_code,403)
            self.assertEqual(self.post('/v8/folders/clean',{'all':True}).status_code,403)

    def test_dashboard_snapshot_and_search(self):
        self.start();a=self.create('A','Album','One',album='Album',release='album')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            t.scan_library()
            d=self.client.get('/api/v8/admin/dashboard').json();self.assertEqual(d['current']['songs'],1);self.assertEqual(d['current']['genres'],{'Rock':1})
            b=self.create('A','Album','Two',album='Album',release='album')
            t.scan_library()
            self.assertEqual(self.client.get('/api/v8/admin/dashboard').json()['current']['songs'],2)
            self.assertEqual(self.client.get('/api/v8/admin/changes').json()['rows'][0]['kind'],'added')
            self.assertTrue(self.client.get('/api/v8/admin/search?q=Two').json()['files'])
            self.login('listener')
            for path in ('dashboard','jobs','changes','search?q=Two','compare'):
                self.assertEqual(self.client.get('/api/v8/admin/'+path).status_code,403)

    def test_atlas_listening_and_discovery_privacy(self):
        self.start()
        mid='92a92b16-5e3d-4a7c-9d8d-259256e2c567'
        known='c2398310-8f82-4c12-a6c7-d45111922b7b'
        album={'id':'album1','name':'Album','artist':'Existing','artistId':'artist1','genre':'Rock','playCount':10}
        def nav(req,path,params=None):
            return {'getGenres':{'genres':{'genre':[{'value':'Rock','songCount':1,'albumCount':1}]}},
                    'getArtists':{'artists':{'index':[{'artist':[{'id':'artist1','name':'Existing','albumCount':1}]}]}},
                    'getAlbumList2':{'albumList2':{'album':[album] if (params or {}).get('type')!='recent' else []}},
                    'getArtist':{'artist':{'name':'Existing','album':[album]}},
                    'getArtistInfo2':{'artistInfo2':{'similarArtist':[]}},
                    'getAlbum':{'album':album|{'song':[{'id':'song','title':'One','genre':'Rock','duration':60}]}}}[path]
        with patch.object(m,'nav_user_call',side_effect=nav),patch.object(m,'catalog',return_value=[{'artistName':'Existing','foreignArtistId':known}]),patch.object(m,'public_metadata',return_value={'artists':[{'id':known,'name':'Existing'},{'id':mid,'name':'New Artist'}]}):
            v8.CACHE.clear()
            for endpoint in ('genres','genre?genre=Rock','artist?id=artist1','album?id=album1'):
                r=self.client.get('/api/v8/atlas/'+endpoint);self.assertEqual(r.status_code,200,r.text)
            d=self.client.get('/api/v8/listening');self.assertEqual(d.status_code,200,d.text);self.assertEqual(d.json()['genres'],{'Rock':1})
            self.assertEqual(d.json()['forgotten'][0]['id'],'album1')
            r=self.client.get('/api/v8/recommendations');self.assertEqual(r.status_code,200,r.text);self.assertEqual([a['mbid'] for a in r.json()['artists']],[mid])
            self.request('/v8/discovery-history',{'mbid':mid,'name':'New Artist','action':'dismissed'})
            self.assertEqual(self.client.get('/api/v8/recommendations').json()['artists'],[])
            self.assertEqual(self.client.get('/api/v8/challenges').status_code,200)
            self.login('listener');self.assertEqual(self.client.get('/api/v8/discovery-history').json()['rows'],[])
            self.assertEqual(self.client.get('/api/v8/recommendations').json()['artists'][0]['mbid'],mid)
            self.login('owner');self.assertEqual(len(self.client.get('/api/v8/discovery-history').json()['rows']),1)
