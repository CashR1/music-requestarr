"""Regression tests derived from the real reimport and lost-finding report."""
import json, os, time, shutil, uuid, unittest
from unittest.mock import patch
from pathlib import Path
from mutagen.flac import FLAC
import app as m,v7 as t,v131,v132,release11,v12auto,v72
import test_v0131

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg required')
class SinglesRecovery(unittest.TestCase):
    setUp=test_v0131.SinglesReimports.setUp
    tearDown=test_v0131.SinglesReimports.tearDown
    setup_portal=test_v0131.SinglesReimports.setup_portal
    login=test_v0131.SinglesReimports.login
    post=test_v0131.SinglesReimports.post
    start=test_v0131.SinglesReimports.start
    create=test_v0131.SinglesReimports.create
    env=test_v0131.SinglesReimports.env
    request=test_v0131.SinglesReimports.request
    issues=test_v0131.SinglesReimports.issues
    apply=test_v0131.SinglesReimports.apply

    def test_previously_indexed_reimport_recovers_without_change_or_pending_work(self):
        self.start();p=self.create('Gunna','One (2020)','One',album='One');dest=self.create('Gunna','Singles','One')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'auto_apply':True,'auto_singles':True,'auto_single_move':True})
            t.scan_library()
            rel=str(p.relative_to(self.root))
            # Reproduce a stable index, missing finding and empty pending queue.
            with m.db() as c:
                c.execute('DELETE FROM v7_issues')
                c.execute('DELETE FROM v73_pending_auto')
            t.scan_library(apply=True,new_only=True)
            self.assertFalse(p.exists());self.assertTrue(dest.exists())
            with m.db() as c:self.assertTrue(c.execute("SELECT 1 FROM v7_repairs WHERE json_extract(body,'$.single_collision')=1").fetchone())

    def test_one_file_folder_safeguards_and_toggle(self):
        self.start()
        p=self.create('A','Song (2020)','Song',album='Song',release='')
        incomplete=self.create('A','Album (2020)','Album',album='Album',release='',track='1/12')
        album=self.create('A','Real (2020)','Real',album='Real',release='album')
        unknown=self.create('A','Unknown (2020)','Different',album='Unknown',release='')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'auto_apply':True,'auto_singles':True,'auto_single_move':True,'single_folder_heuristic':False})
            t.scan_library()
            self.assertTrue(next(i for i in self.issues('missed singles') if i['path']==str(p.relative_to(self.root)))['review_single'])
            self.request('/v7/settings',{'single_folder_heuristic':True})
            t.scan_library(apply=True,only='singles')
            self.assertTrue((self.root/'A'/'Singles'/'Song.flac').exists())
            for file in (incomplete,album,unknown):self.assertTrue(file.exists())

    def test_legacy_monitor_uses_exact_scoped_catalog_when_global_fails(self):
        self.start()
        p=self.create('A','Release (2020)','One',album='Release')
        mid=str(uuid.uuid4())
        album={'id':77,'artistId':1,'foreignAlbumId':mid,'title':'Release','albumType':'Single','monitored':True,'statistics':{'totalTrackCount':1}}
        artist={'id':1,'path':'/other/A'}
        calls=[]
        def lid(cfg,path,method='GET',params=None,data=None):
            if path=='artist':return [artist]
            if path=='album':
                if params!={'artistId':1}:raise m.ServiceError('Global response too large')
                return [dict(album)]
            if path=='album/77':return dict(album)
            if path=='track':return [{'title':'One'}]
            if path=='queue':return {'totalRecords':0,'records':[]}
            if path=='album/monitor':
                calls.append(data);album['monitored']=data['monitored'];return {}
            raise AssertionError(path)
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',side_effect=lid):
            self.request('/v7/settings',{'auto_apply':True,'auto_singles':True,'auto_single_move':True})
            t.scan_library(apply=True,only='singles')
            self.assertFalse(p.exists())
            # Previous move has no valid MusicBrainz release group UUID.
            v131.reconcile_monitoring()
            self.assertEqual(calls,[{'albumIds':[77],'monitored':False}])
            self.assertIn(77,v131.reconciled_ids())

    def test_failure_has_durable_retry_and_independent_issue_remains(self):
        self.start()
        p=self.create('A','Release','One',album='Release',genres=('Trap',))
        self.create('A','Singles','One')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}),patch.object(v131,'audio_hash',return_value=None):
            self.request('/v7/settings',{'auto_apply':True,'auto_single_move':True,'auto_singles':True})
            t.scan_library(apply=True,only='all')
            rel=str(p.relative_to(self.root))
            self.assertEqual(FLAC(p)['genre'],['Hip-Hop'])
            self.assertTrue(any(i['path']==rel for i in self.issues('missed singles')))
            with m.db() as c:
                self.assertTrue(c.execute('SELECT 1 FROM v73_pending_auto WHERE path=?',(rel,)).fetchone())
                self.assertTrue(c.execute('SELECT 1 FROM v12_retries WHERE path=?',(rel,)).fetchone())

    def test_local_metadata_without_lidarr_and_migration(self):
        self.start();p=self.create('A','Album','Song',album='Album',release='album',genres=('Trap',))
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',side_effect=m.ServiceError('offline')):
            self.request('/v7/settings',{'auto_apply':True,'protect_imports':True})
            with m.db() as c:c.execute("DELETE FROM v7_runtime WHERE id='v132-migration'")
            v132.migrate();self.assertFalse(t.settings()['protect_imports'])
            self.assertTrue(v132.needs_full())
            t.scan_library(full=True,apply=True,only='genre')
            self.assertEqual(FLAC(p)['genre'],['Hip-Hop'])
            self.assertFalse(v132.needs_full())

    def test_catalog_protects_an_incomplete_album_without_release_type(self):
        self.start()
        p=self.create('A','Song (2020)','Song',album='Song',release='')
        mid=str(uuid.uuid4())
        def lid(cfg,path,method='GET',params=None,data=None):
            if path=='artist':return [{'id':1,'path':'/other/A'}]
            if path=='album' and params=={'artistId':1}:
                return [{'id':8,'artistId':1,'foreignAlbumId':mid,'title':'Song','albumType':'Album'}]
            if path=='queue':return {'totalRecords':0,'records':[]}
            return []
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',side_effect=lid),patch.object(release11,'_artist_album_cache',{}):
            self.request('/v7/settings',{'auto_apply':True,'auto_singles':True,'auto_single_move':True})
            t.scan_library(full=True,apply=True,only='singles')
            self.assertTrue(p.exists());self.assertEqual(FLAC(p)['album'],['Song'])

    def test_tag_only_then_move_without_release_type(self):
        self.start()
        p=self.create('A','Song (2020)','Song',album='Song',release='')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'auto_apply':True,'auto_singles':True,'auto_single_move':False})
            t.scan_library(apply=True,only='singles')
            self.assertTrue(p.exists());self.assertEqual(FLAC(p)['album'],['Singles'])
            self.request('/v7/settings',{'auto_single_move':True})
            t.scan_library(apply=True,new_only=True,only='singles')
            dest=self.root/'A'/'Singles'/'Song.flac'
            self.assertTrue(dest.exists());self.assertFalse(p.parent.exists())
