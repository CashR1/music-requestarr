"""Synthetic regression tests for real reimports and exact release monitoring."""
import json, os, shutil, subprocess, time, unittest, uuid
from pathlib import Path
from unittest.mock import patch
from mutagen.flac import FLAC
import app as m,v7 as t,v131,release11
import test_v077

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg required')
class SinglesReimports(unittest.TestCase):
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

    def repair(self):
        t.scan_library()
        p=self.request('/v72/plan',{'kind':'missed singles','all':True,'operation':'singles_both'})
        self.assertTrue(p['eligible'])
        self.assertEqual(self.apply(p)['status'],'complete')

    def test_identical_reimport_quarantined_and_undo(self):
        self.start()
        p=self.create('A','Single (2020)','One',album='Single')
        dest=self.create('A','Singles','One')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            t.scan_library()
            self.assertTrue(any(i.get('single_collision') for i in self.issues('missed singles')))
            self.repair()
            self.assertFalse(p.exists());self.assertTrue(dest.exists())
            with m.db() as c:rows=[json.loads(r[0]) for r in c.execute('SELECT body FROM v7_repairs')]
            r=next(r for r in rows if r.get('single_collision'))
            self.assertEqual(r['status'],'quarantined');self.assertTrue((m.DATA/'v7-repair-backups'/r['backup']).exists())
            t.undo_repair(r['id'],'cash');self.assertTrue(p.exists());self.assertTrue(dest.exists())

    def test_different_audio_preserved_and_repeat_deduped(self):
        self.start()
        p=self.create('A','Single (2020)','One',album='Single')
        dest=self.create('A','Singles','One')
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t','0.25','-y',str(p)],check=True)
        data=FLAC(p);data['title']=['One'];data['artist']=['A'];data['albumartist']=['A'];data['album']=['Single'];data['musicbrainz_albumtype']=['single'];data.save()
        os.utime(p,(time.time()-1800,)*2);original=p.read_bytes()
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.repair();self.assertFalse(p.exists())
            alternatives=list(dest.parent.glob('*alternate*'));self.assertEqual(len(alternatives),1)
            self.assertEqual(FLAC(alternatives[0])['album'],['Singles'])
            p.parent.mkdir(exist_ok=True);p.write_bytes(original);os.utime(p,(time.time()-1800,)*2)
            self.repair();self.assertFalse(p.exists());self.assertEqual(len(list(dest.parent.glob('*alternate*'))),1)

    def test_verified_single_pause_only_complete_catalog_release(self):
        self.start();p=self.create('A','Release','One',album='Release')
        mid=str(uuid.uuid4());f=FLAC(p);f['musicbrainz_releasegroupid']=[mid];f.save();os.utime(p,(time.time()-1800,)*2)
        album={'id':77,'artistId':1,'foreignAlbumId':mid,'title':'Release','albumType':'single','monitored':True,'statistics':{'totalTrackCount':1}}
        artist={'id':1,'path':'/other-mount/A'}
        calls=[]
        def lid(cfg,path,method='GET',params=None,data=None):
            if path=='album/monitor':
                calls.append(data);album['monitored']=data['monitored'];return {}
            if path=='album':return [dict(album)]
            if path=='album/77':return dict(album)
            if path=='artist':return [artist]
            if path=='queue':return {'totalRecords':0,'records':[]}
            if path=='track':return [{'title':'One'}]
            raise AssertionError(path)
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',side_effect=lid):
            self.request('/v7/settings',{'auto_apply':True})
            self.repair()
            # Partial release is never unmonitored.
            album['statistics']['totalTrackCount']=2;v131.reconcile_monitoring();self.assertFalse(calls)
            album['statistics']['totalTrackCount']=1
            album['albumType']='album';v131.reconcile_monitoring();self.assertFalse(calls)
            album['albumType']='single';v131.reconcile_monitoring();self.assertEqual(calls,[{'albumIds':[77],'monitored':False}])
            self.assertIn(77,v131.reconciled_ids())

    def test_unverifiable_collision_leaves_both_and_fixes_genre(self):
        self.start()
        p=self.create('A','Single','One',album='Single',genres=('Trap',))
        dest=self.create('A','Singles','One')
        original=v131.audio_hash(dest)
        fingerprint=v131.audio_hash
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}),patch.object(v131,'audio_hash',return_value=None):
            self.request('/v7/settings',{'auto_apply':True,'auto_single_move':True,'auto_singles':True})
            t.scan_library(apply=True)
            self.assertTrue(p.exists());self.assertEqual(fingerprint(dest),original)
            self.assertEqual(FLAC(dest)['album'],['Singles'])
            self.assertEqual(FLAC(p)['album'],['Single'])
            self.assertEqual(FLAC(p)['genre'],['Hip-Hop'])
            with m.db() as c:
                self.assertTrue(c.execute('SELECT 1 FROM v12_retries WHERE path=?',(str(p.relative_to(self.root)),)).fetchone())
