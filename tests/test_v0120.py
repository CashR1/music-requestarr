"""V0.12 regression coverage; no live services or personal audio used."""
import json,os,shutil,time,unittest,threading,uuid
from pathlib import Path
from unittest.mock import patch
from mutagen.flac import FLAC
import app as m,v7 as t,v12auto as a,v12listen as l,v10
import test_v077,test_v0100

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg needed for synthetic audio fixtures')
class V0120Automation(unittest.TestCase):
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

    def test_scoped_queue_and_fresh_guard(self):
        self.start()
        p=self.create('A','Record','One',album='Record',release='album')
        gid=str(uuid.uuid4());other=str(uuid.uuid4())
        f=FLAC(p);f['musicbrainz_releasegroupid']=[gid];f.save()
        info=t.current_info(p)
        def queue(folder,mid):
            return {'totalRecords':1,'records':[{'artist':{'path':'/different/root/'+folder},'album':{'foreignAlbumId':mid}}]}
        with patch.dict(os.environ,self.env(self.root)):
            for folder,mid in [('B',gid),('A',other)]:
                with patch.object(m,'lid',return_value=queue(folder,mid)):a.import_guard(p,info=info)
            with patch.object(m,'lid',return_value=queue('A',gid)):
                with self.assertRaises(m.HTTPException):a.import_guard(p,info=info)
            with patch.object(m,'lid',return_value=queue('A',other)):
                with self.assertRaises(m.HTTPException):a.import_guard(p.parent)
            with patch.object(m,'lid',return_value={'totalRecords':2,'records':[]}):
                with self.assertRaises(m.HTTPException):a.import_guard(p,info=info)

    def test_targeted_scan_keeps_other_artist_findings_and_counts(self):
        self.start()
        p=self.create('A','Record','One',album='Record',release='album',genres=('Unapproved Q',))
        q=self.create('B','Record','Two',album='Record',release='album',genres=('Unapproved Q',))
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'duplicates':True,'genre_from_artist':False,'genre_from_library':False})
            t.scan_library();before={r['path'] for r in self.issues('incorrect genres')};self.assertTrue(before)
            p.unlink()
            result=t.scan_library(artists=['A'])
            self.assertTrue(result['targeted'])
            self.assertEqual(result['files'],1)
            self.assertEqual({r['path'] for r in self.issues('incorrect genres')},{q.relative_to(self.root).as_posix()})
            data=self.client.get('/api/v12/library-milestones').json()['current']
            self.assertEqual((data['artists'],data['albumCount'],data['trackFileCount']),(1,1,1))

    def test_scope_exclusion_genre_and_permission(self):
        self.start()
        p=self.create('A','Record','One',album='Record',release='album',genres=('Trap',))
        q=self.create('A','Other','Two',album='Other',release='album',genres=('Trap',))
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'auto_apply':True})
            self.request('/v12/rules',{'scope':'A','rule':{'exclude':True}})
            self.request('/v12/rules',{'scope':'A/Other','rule':{'exclude':False,'genre':'Jazz'}})
            t.scan_library(apply=True,only='genre')
            self.assertEqual(FLAC(p)['genre'],['Trap'])
            self.assertEqual(FLAC(q)['genre'],['Jazz'])
            self.assertEqual(self.post('/v12/rules',{'scope':'../B','rule':{}}).status_code,400)
            self.login('listener')
            self.assertEqual(self.client.get('/api/v12/automation').status_code,403)
            self.assertEqual(self.client.get('/api/v12/rules').status_code,403)

    def test_genre_grace_survives_other_tag_repair(self):
        self.start()
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'auto_apply':True,'genre_wait_minutes':10,'genre_enrichment':True,'genre_from_artist':True,'genre_from_library':False,'genre_strip_unresolved':True})
            self.create('B','Record','Previous',album='Record',release='album');t.scan_library()
            p=self.create('A','Record','One',album='Record',release='album',genres=('Unapproved Style Q','Unapproved Style Z'),albumartist='Wrong')
            t.scan_library(apply=True,new_only=True)
            self.assertEqual(FLAC(p)['albumartist'],['A'])
            self.assertIn('genre',FLAC(p))
            rel=p.relative_to(self.root).as_posix()
            with m.db() as c:
                row=c.execute('SELECT since,signature FROM v12_wait_genre WHERE path=?',(rel,)).fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(json.loads(row['signature']),t.signature(p))
                c.execute('UPDATE v12_wait_genre SET since=? WHERE path=?',(m.now()-700,rel))
            t.scan_library(apply=True,new_only=True,only='genre',artists=['A'])
            self.assertNotIn('genre',FLAC(p))

    def test_reconciliation_is_read_only_and_recognizes_exact_path(self):
        self.start()
        rec={'path':'A/Old/One.flac','destination':'A/Singles/One.flac','status':'complete','move':True}
        t.put('v7_repairs','move-one',rec)
        def lid(cfg,path,method='GET',params=None,**kw):
            self.assertEqual(method,'GET')
            if path=='artist':return [{'id':4,'path':'/lidarr/music/A'}]
            if path=='trackfile':return [{'path':'/lidarr/music/A/Singles/One.flac'}]
            self.fail(path)
        with patch.object(m,'lid',side_effect=lid):
            a.reconcile_due()
        self.assertEqual(t.obj('v7_repairs','move-one')['lidarr_path_review'],'recognized')

    def test_retry_backoff_and_serial_per_artist(self):
        self.start()
        plans=[{'path':f'{artist}/Record/{i}.flac','signature':[1,2]} for artist in ('A','B','C') for i in range(3)]
        path=plans[0]['path'];a.record_failure(plans[0],PermissionError(1,'Operation not permitted'))
        with m.db() as c:retry=a.retry_rows(c)
        self.assertEqual(retry[path]['kind'],'permission')
        self.assertFalse(a.eligible(plans[0],retry))
        self.assertTrue(a.eligible(plans[0]|{'signature':[2,3]},retry))
        active=set();lock=threading.Lock();overlap=[]
        def repair(plan,*args,**kw):
            artist=plan['path'].split('/')[0]
            with lock:
                self.assertNotIn(artist,active);active.add(artist);overlap.append(len(active))
            time.sleep(.01)
            with lock:active.remove(artist)
        stats={'repaired':0};t.SCAN_CANCEL.clear()
        with patch.object(t,'repair',side_effect=repair):a.drain(plans,stats,lambda:None,retry,{'repair_workers':3})
        self.assertEqual(stats['repaired'],8);self.assertGreater(max(overlap),1)

class V0120Listening(unittest.TestCase):
    setUp=test_v0100.V0100.setUp
    tearDown=test_v0100.V0100.tearDown
    setup_portal=test_v0100.V0100.setup_portal
    login=test_v0100.V0100.login
    post=test_v0100.V0100.post
    history=test_v0100.V0100.history
    def test_rich_recap_period_isolation_and_sharing(self):
        source=self.history()
        with patch.object(v10,'source_path',return_value=source):v10.history_sync()
        d=self.client.get('/api/v10/recap?kind=monthly&date=2026-12-10&tz=UTC').json()
        self.assertEqual((d['plays'],d['songs'],d['complete_albums'],d['longest_streak'],d['repeat_plays']),(3,2,1,2,1))
        self.assertEqual(d['hours'][12],3);self.assertEqual(d['new_artists'],1);self.assertEqual(sum(d['timeline'].values()),3)
        self.assertEqual(self.post('/v12/share-recap',{'kind':'monthly','date':'2026-12-10'}).status_code,200)
        self.login('listener');shared=self.client.get('/api/v12/shared-recaps').json()['recaps']
        self.assertEqual(shared[0]['plays'],3);self.assertNotIn('top_song',shared[0]);self.assertFalse(shared[0]['mine'])
        self.login('owner');self.assertEqual(self.post('/v10/profile',{'share_wrapped':False}).status_code,200)
        self.login('listener');self.assertEqual(self.client.get('/api/v12/shared-recaps').json()['recaps'],[])

    def test_achievement_highwater_and_legacy_badges(self):
        src=self.history()
        with patch.object(v10,'source_path',return_value=src):v10.history_sync()
        with m.db() as c:c.execute('INSERT INTO v11_badges VALUES(?,?,?)',('owner','Deep listener',m.now()))
        one=self.client.get('/api/v12/achievements').json()
        two=self.client.get('/api/v12/achievements').json()
        self.assertEqual(one['xp'],two['xp'])
        tracks=next(x for x in one['badges'] if x['key']=='tracks')
        self.assertGreaterEqual(tracks['tier'],7);self.assertEqual(tracks['target'],2500)
        self.assertEqual(len(one['badges']),15)
        self.login('listener');other=self.client.get('/api/v12/achievements').json()
        self.assertEqual(next(x for x in other['badges'] if x['key']=='tracks')['tier'],0)
