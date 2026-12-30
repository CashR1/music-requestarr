"""Regression suite for strict metadata repairs and no-custom-ID migration."""
import os, time, shutil, unittest
from pathlib import Path
from unittest.mock import patch
from mutagen.flac import FLAC
from mutagen.id3 import ID3, TCOM, TEXT, TXXX
from mutagen.mp4 import MP4, MP4FreeForm
import app as m
import v7 as t
import v78
import test_v077

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg required')
class RepairV78(unittest.TestCase):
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

    def test_strict_credit_cleanup_three_formats(self):
        self.start()
        a=self.create('Lil Baby','Album','One',album='Album',release='album',track='1/12')
        b=self.create('Lil Baby','Album','Two',suffix='mp3',album='Album',release='album')
        c=self.create('Lil Baby','Album','Three',suffix='m4a',album='Album')
        f=FLAC(a)
        for k,x in [('composer','Dominique Jones'),('producer','Producer A'),('performer','Other'),('artist','Wrong'),('albumartist','Wrong album artist'),('musicbrainz_artistid','artist-id'),('album artist','Alias'),('lyricist','Writer'),('remixer','Remixer')]:f[k]=[x]
        recording=f['musicbrainz_trackid'];f.save()
        f=ID3(b);f.add(TCOM(encoding=3,text=['Composer']));f.add(TEXT(encoding=3,text=['writer']));f.add(TXXX(encoding=3,desc='MusicBrainz Artist Id',text=['artist-id']));f.save(b)
        f=MP4(c);f['©wrt']=['Composer'];f['----:com.apple.iTunes:MusicBrainz Album Artist Id']=[MP4FreeForm(b'id')];f.save()
        for p in (a,b,c):os.utime(p,(time.time()-1800,)*2)
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'singles':False})
            t.scan_library()
            rows=self.issues('metadata');self.assertEqual(len(rows),3)
            plan=self.request('/v72/plan',{'all':True,'kind':'metadata','operation':'metadata_normalize','fast':True})
            self.assertEqual(plan['eligible'],3);self.assertEqual(self.apply(plan)['status'],'complete')
            for p in (a,b,c):
                info=t.safe_audio_info(p)
                self.assertEqual(info['values']['artist'],['Lil Baby']);self.assertEqual(info['values']['albumartist'],['Lil Baby'])
                self.assertEqual(info['extra'],[])
            self.assertEqual(FLAC(a)['musicbrainz_trackid'],recording)
            self.assertIn('musicbrainz_albumid',FLAC(a))
            t.scan_library();self.assertEqual(self.issues('metadata'),[])
            self.login('listener');self.assertEqual(self.post('/v78/export-findings',{'all':True}).status_code,403)

    def test_collision_and_protected_album(self):
        self.start()
        a=self.create('A','Release','One',album='Original')
        existing=self.create('A','Singles','One')
        protected=self.create('A','Album','AlbumSong',album='Album',release='album',track='1/8')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'resolve_single_collisions':False})
            t.scan_library()
            self.assertNotIn(protected.relative_to(self.root).as_posix(),[x['path'] for x in self.issues('missed singles')])
            row=next(x for x in self.issues('missed singles') if x['path']==a.relative_to(self.root).as_posix())
            before=a.read_bytes();other=existing.read_bytes()
            p=self.request('/v72/plan',{'ids':[row['id']],'operation':'singles_both','move_singles':True})
            self.assertEqual(self.apply(p)['status'],'failed')
            self.assertEqual(a.read_bytes(),before);self.assertEqual(existing.read_bytes(),other)

    def test_auto_contributors_toggle_and_no_backup_move(self):
        self.start();a=self.create('A','Release','One',album='Original')
        f=FLAC(a);f['composer']=['Other'];f['producer']=['Producer'];f.save();os.utime(a,(time.time()-1800,)*2)
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'auto_apply':True,'auto_singles':True,'auto_single_move':True,'remove_composer':True,'autofix_remove_composer':True,'remove_producer':False,'backup_mode':'none'})
            t.scan_library(apply=True)
            dest=self.root/'A'/'Singles'/'One.flac';self.assertTrue(dest.exists())
            f=FLAC(dest)
            self.assertNotIn('composer',f);self.assertIn('producer',f)
            self.assertNotIn('requestarr_albumid',f)
            with m.db() as c:
                import json
                rec=json.loads(c.execute('select body from v7_repairs').fetchone()[0])
            self.assertIsNone(rec['backup']);self.assertEqual(rec['status'],'complete')

    def test_bulk_controls_and_explicit_scope(self):
        self.start()
        for i in range(4):self.create('A','Album',str(i),genres=('Rock',),album='Album',release='album')
        a=self.create('A','Other','Unknown',genres=(),album='Unknown',release='album')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            conf=self.request('/v7/settings',{'singles':False})
            t.scan_library()
            p=self.request('/v72/plan',{'all':True,'kind':'missing genres','operation':'genre_artist'})
            self.assertEqual(p['eligible'],1);self.assertEqual(self.apply(p)['status'],'complete')
            self.assertEqual(FLAC(a)['genre'],['Rock'])
            # Empty/invalid fields are not silently accepted.
            self.assertEqual(self.post('/v72/plan',{'all':True,'operation':'bulk_edit','changes':{'genre':'Not approved'}}).status_code,400)

    def test_sidecar_preservation_and_multi_file_review(self):
        from PIL import Image
        self.start()
        a=self.create('A','Release','One',album='Original')
        Image.new('RGB',(40,40),'red').save(a.parent/'cover.png')
        b=self.create('B','Some release','One',album='Singles',release='')
        self.create('B','Some release','Two',album='Singles',release='')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            t.scan_library()
            rows=self.issues('missed singles')
            self.assertTrue(any(x['path']==b.relative_to(self.root).as_posix() and not x['single_move'] and not x.get('single_group') for x in rows))
            plan=self.request('/v72/plan',{'kind':'missed singles','all':True,'operation':'singles_both','move_singles':True})
            self.assertEqual(plan['eligible'],1)
            self.assertEqual(self.apply(plan)['status'],'complete')
            moved=self.root/'A'/'Singles'/'One.flac'
            self.assertTrue(FLAC(moved).pictures);self.assertFalse(a.parent.exists());self.assertTrue(list((m.DATA/'v8-sidecars').rglob('*-cover.png')))
            self.assertTrue(b.exists());self.assertIn('musicbrainz_albumid',FLAC(b))
            ledger=self.client.get('/api/v78/moved-files').json();self.assertEqual(ledger['total'],1)
            self.assertEqual(ledger['rows'][0]['destination'],'A/Singles/One.flac')

    def test_page_selection_exact_group_and_old_index_refresh(self):
        import json
        self.start()
        a=self.create('A','Release','One',album='Original')
        b=self.create('AB','Release','Two',album='Original')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            t.scan_library()
            rel=a.relative_to(self.root).as_posix()
            with m.db() as c:
                info=json.loads(c.execute('SELECT body FROM v7_files WHERE path=?',(rel,)).fetchone()[0])
                info['singles_identity']['version']=1
                c.execute('UPDATE v7_files SET body=? WHERE path=?',(json.dumps(info),rel))
            t.scan_library()
            with m.db() as c:
                info=json.loads(c.execute('SELECT body FROM v7_files WHERE path=?',(rel,)).fetchone()[0])
            self.assertEqual(info['singles_identity']['version'],v78.INDEX_VERSION)
            page=self.request('/v78/page-ids',{'kind':'missed singles','groups':['A']})
            self.assertEqual(len(page['ids']),1)
            self.assertEqual(page['groups']['A'],page['ids'])
            self.assertEqual([x['path'] for x in self.issues('missed singles') if x['id'] in page['ids']],[rel])
