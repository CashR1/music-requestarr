"""Regression tests for release evidence, album restoration and persistent genres."""
import json,os,shutil,time,unittest
from pathlib import Path
from unittest.mock import patch
from mutagen.flac import FLAC
import app as m, release11, v7 as t, v10,v11
import test_v077
import test_v0100

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg needed for synthetic audio fixtures')
class V0110(unittest.TestCase):
    setUp=test_v077.SinglesAndGenres.setUp
    tearDown=test_v077.SinglesAndGenres.tearDown
    setup_portal=test_v077.SinglesAndGenres.setup_portal
    login=test_v077.SinglesAndGenres.login
    post=test_v077.SinglesAndGenres.post
    start=test_v077.SinglesAndGenres.start
    create=test_v077.SinglesAndGenres.create
    env=test_v077.SinglesAndGenres.env
    request=test_v077.SinglesAndGenres.request
    issues=test_v077.SinglesAndGenres.issues
    apply=test_v077.SinglesAndGenres.apply

    def test_verified_single_multi_and_partial_album_protection(self):
        self.start()
        a=self.create('A','Single (2025)','Original',album='Original',release='single')
        b=self.create('A','Single (2025)','Remix',album='Original',release='single')
        for p in (a,b):
            f=FLAC(p);f['musicbrainz_releasegroupid']=['same-single-release'];f.save();os.utime(p,(time.time()-1800,)*2)
        album=self.create('A','Full album (2024)','Album track',album='Singles',release='album',track='1/10')
        unknown=self.create('A','Incomplete','Unknown track',album='Incomplete',release='')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            t.scan_library()
            rows={r['path']:r for r in self.issues('missed singles')}
            self.assertTrue(rows[str(a.relative_to(self.root))]['single_move'])
            self.assertTrue(rows[str(album.relative_to(self.root))]['restore_album'])
            self.assertTrue(rows[str(unknown.relative_to(self.root))]['review_single'])
            plan=self.request('/v72/plan',{'kind':'missed singles','all':True,'operation':'singles_both'})
            self.assertEqual(plan['eligible'],3);self.assertEqual(self.apply(plan)['status'],'complete')
            self.assertTrue((self.root/'A'/'Singles'/'Original.flac').exists())
            self.assertTrue((self.root/'A'/'Singles'/'Remix.flac').exists())
            self.assertFalse(a.parent.exists());self.assertTrue(unknown.exists())
            self.assertTrue(album.exists());self.assertEqual(FLAC(album)['album'],['Full album'])
            self.assertNotIn('requestarr_albumid',FLAC(album))
    def test_memory_survives_clear_and_can_reassign(self):
        self.start();p=self.create('A','Album','Ambiguous',genres=('Unknown Style Q','Unknown Style Z'),album='Album',release='album')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'auto_apply':True,'genre_strip_unresolved':True,'genre_from_artist':False,'genre_from_library':False})
            t.scan_library(apply=True,only='genre')
            self.assertNotIn('genre',FLAC(p))
            d=self.client.get('/api/v76/genre-report?kind=multiple').json();g=next(r for r in d['rows'] if 'Unknown Style Q' in r['genre'])
            self.assertEqual(g['remembered'],1);self.assertEqual(g['strip_tracks'],0)
            job=self.request('/v76/genre-batch',{'mode':'manual','groups':[{'id':g['id'],'target':'Rock'}],'learn':True})['job']
            t.process_job();self.assertEqual(t.obj('v7_jobs',job['id'])['status'],'complete')
            self.assertEqual(FLAC(p)['genre'],['Rock'])
            with m.db() as c:self.assertFalse(v11.genre_memory(c))
            self.assertIn('Rock',t.settings()['genre_combinations'].values())
    def test_restore_move_requires_exact_record(self):
        self.start();p=self.create('A','Singles','Track',album='Singles',release='album')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            rel=str(p.relative_to(self.root));info=t.current_info(p)
            record={'id':'legacy','path':'A/Original (2020)/Track.flac','destination':rel,'status':'complete','move':True,'after':info['signature'],'current_values':{'title':['Track'],'album':['Original']}}
            t.put('v7_repairs','legacy',record)
            t.scan_library();r=next(x for x in self.issues('missed singles') if x['path']==rel)
            self.assertEqual(r['restore_destination'],record['path'])
            plan=self.request('/v72/plan',{'kind':'missed singles','all':True,'operation':'singles_both'})
            self.assertEqual(self.apply(plan)['status'],'complete')
            dest=self.root/record['path'];self.assertTrue(dest.exists());self.assertEqual(FLAC(dest)['album'],['Original']);self.assertFalse(p.exists())
    def test_catalog_album_overrides_single_tag(self):
        info={'values':{'album':['Singles']},'singles_identity':{'release_types':['single'],'release_values':{'musicbrainz_releasegroupid':['abc']}}}
        release11.catalog_hint(info,{'abc':('album','Real Album')})
        self.assertEqual(release11.classify('A/Release/One.flac',info,[info]),'album')
        self.assertEqual(release11.restore_title('A/Release/One.flac',info,[info]),'Real Album')

class V0110Listening(unittest.TestCase):
    setUp=test_v0100.V0100.setUp
    tearDown=test_v0100.V0100.tearDown
    setup_portal=test_v0100.V0100.setup_portal
    login=test_v0100.V0100.login
    post=test_v0100.V0100.post
    history=test_v0100.V0100.history
    def test_history_levels_and_explicit_privacy(self):
        src=self.history()
        with patch.object(v10,'source_path',return_value=src):v10.history_sync();a=v11.listener_level('owner');v10.history_sync();b=v11.listener_level('owner')
        self.assertEqual(a['xp'],b['xp']);self.assertGreater(a['xp'],0)
        self.assertTrue(self.client.get('/api/v10/profile').json()['share_wrapped'])
        self.assertEqual(self.post('/v10/profile',{'share_wrapped':False}).status_code,200)
        self.assertFalse(self.client.get('/api/v10/profile').json()['share_wrapped'])
        self.login('listener');self.assertNotIn('owner',[r['name'] for r in self.client.get('/api/v10/community?year=2026').json()['wrapped']])
    def test_playlist_saved_once_and_owned(self):
        self.setup_portal();mix=v10.save_mix('owner',m.day_utc(),'Rock Mix','Test',[{'id':'s1'}])
        with patch.object(m,'nav_user_call',return_value={'playlist':{'id':'p1'}}) as nav:
            r=self.post('/v11/playlist',{'id':mix['id']});self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(self.post('/v11/playlist',{'id':mix['id']}).json()['already_saved'],True)
            self.assertEqual(nav.call_count,1)
            self.assertEqual(self.post('/v11/playlist',{'id':mix['id'],'update':True}).status_code,200)
            self.assertEqual(nav.call_args.args[2]['playlistId'],'p1')
            self.login('listener');self.assertEqual(self.post('/v11/playlist',{'id':mix['id']}).status_code,404)
            self.assertEqual(self.client.get('/api/v11/playlist-status').json()['saved'],{})
