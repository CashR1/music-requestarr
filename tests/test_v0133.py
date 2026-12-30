"""New default two-stage relocation, ownership recovery and failure tests."""
import os, shutil, sqlite3, unittest, uuid
from pathlib import Path
from unittest.mock import patch
from mutagen.flac import FLAC
import app as m, v7 as t, v133, v131, v133lid
import test_v0132

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg required')
class NavSync(unittest.TestCase):
    setUp=test_v0132.SinglesRecovery.setUp
    tearDown=test_v0132.SinglesRecovery.tearDown
    setup_portal=test_v0132.SinglesRecovery.setup_portal
    login=test_v0132.SinglesRecovery.login
    post=test_v0132.SinglesRecovery.post
    start=test_v0132.SinglesRecovery.start
    create=test_v0132.SinglesRecovery.create
    env=test_v0132.SinglesRecovery.env
    request=test_v0132.SinglesRecovery.request
    issues=test_v0132.SinglesRecovery.issues
    apply=test_v0132.SinglesRecovery.apply

    def stage(self):
        self.request('/v7/settings',{'nav_move_sync':True,'nav_rescan':True,'backup_mode':'full','auto_apply':True,'auto_singles':True,'auto_single_move':True})
        t.scan_library(apply=True,only='singles')

    def test_two_confirmed_scans_batch_and_undo(self):
        self.start();p=self.create('A','One (2020)','One',album='One');q=self.create('A','Two (2020)','Two',album='Two')
        originals={x:x.read_bytes() for x in (p,q)}
        status={'scanning':False,'lastScan':'old'}
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}),patch.object(v133,'scan_status',side_effect=lambda:dict(status)),patch.object(v133,'request_scan') as scan,patch.object(v133,'view_db',return_value=None):
            self.stage()
            rows=v133.waiting();self.assertEqual(len(rows),2)
            for x in (p,q):self.assertTrue(x.exists());self.assertEqual(FLAC(x)['album'],['Singles']);self.assertNotIn('requestarr_albumid',FLAC(x))
            stage_bytes={x.name:x.read_bytes() for x in (p,q)}
            v133.tick(True);self.assertEqual(scan.call_count,1)
            status['scanning']=True;v133.tick(True);self.assertTrue(p.exists())
            status['scanning']=False;v133.tick(True);self.assertTrue(p.exists())
            status['lastScan']='first';v133.tick(True);self.assertTrue(p.exists())
            v133.tick(True);self.assertEqual(scan.call_count,2)
            for x in (p,q):
                self.assertFalse(x.exists());self.assertFalse(x.parent.exists());self.assertEqual((self.root/'A'/'Singles'/x.name).read_bytes(),stage_bytes[x.name])
            self.assertTrue(v133.busy());status['lastScan']='final';v133.tick(True)
            self.assertFalse(v133.busy());self.assertEqual(v133.row(rows[0]['path'])['state'],'complete')
            t.undo_repair(rows[0]['rid'],'cash')
            x=self.root/rows[0]['path'];self.assertEqual(x.read_bytes(),originals[x])

    def test_offline_no_move_and_restart_recovery(self):
        self.start();p=self.create('A','One','One',album='One')
        rel=str(p.relative_to(self.root))
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}),patch.object(v133,'scan_status',side_effect=m.ServiceError('offline')):
            self.stage();v133.tick(True);self.assertTrue(p.exists());self.assertEqual(v133.row(rel)['state'],'tagged')
        status={'scanning':False,'lastScan':'old'}
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}),patch.object(v133,'scan_status',side_effect=lambda:dict(status)),patch.object(v133,'request_scan'),patch.object(v133,'view_db',return_value=None):
            v133.tick(True);status['lastScan']='first';v133.tick(True)
            r=v133.row(rel);self.assertEqual(r['state'],'ready')
            r.update(state='moving',digest=t.digest_file(p));v133.save(r)
            dest=self.root/r['destination'];dest.parent.mkdir();os.link(p,dest)
            v133.tick(True);self.assertFalse(p.exists());self.assertTrue(dest.exists());self.assertEqual(v133.row(rel)['state'],'waiting_final_scan')
            status['lastScan']='final';v133.tick(True);self.assertFalse(v133.busy())

    def test_read_only_db_old_entry_requires_review(self):
        self.start();p=self.create('A','One','One',album='One');rel=str(p.relative_to(self.root))
        db=Path(self.tmp.name)/'nav.db'
        with sqlite3.connect(db) as c:
            c.executescript('CREATE TABLE library(id INTEGER,path TEXT); INSERT INTO library VALUES(1,"/music"); CREATE TABLE media_file(id TEXT,path TEXT,missing INTEGER,album TEXT,title TEXT,artist TEXT,library_id INTEGER);')
            c.execute('INSERT INTO media_file VALUES(?,?,?,?,?,?,1)',('old',rel,0,'Singles','One','A'))
        status={'scanning':False,'lastScan':'old'}
        with patch.dict(os.environ,self.env(self.root)|{'NAVIDROME_HISTORY_DB':str(db)}),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}),patch.object(v133,'scan_status',side_effect=lambda:dict(status)),patch.object(v133,'request_scan'):
            self.stage();v133.tick(True);status['lastScan']='first';v133.tick(True);v133.tick(True)
            r=v133.row(rel);self.assertEqual(r['state'],'waiting_final_scan')
            with sqlite3.connect(db) as c:
                c.execute('UPDATE media_file SET missing=1')
                c.execute('INSERT INTO media_file VALUES(?,?,?,?,?,?,1)',('new',r['destination'],0,'Singles','One','A'))
            status['lastScan']='final';v133.tick(True);self.assertEqual(v133.row(rel)['state'],'review')
            with sqlite3.connect(db) as c:self.assertEqual(c.execute('SELECT count(*) FROM media_file').fetchone()[0],2)

    def test_owned_singles_without_move_history(self):
        self.start()
        self.create('A','Singles','One');self.create('A','Singles','Duplicate');self.create('A','Singles','Also Album');self.create('A','Singles','Waiting')
        albums=[{'id':i,'artistId':1,'foreignAlbumId':str(uuid.uuid4()),'title':title,'albumType':kind,'monitored':True,'statistics':{'totalTrackCount':count,'trackFileCount':0}} for i,title,kind,count in [(1,'One','Single',1),(2,'Missing','Single',1),(3,'Also Album','Album',1),(4,'Duplicate','Single',1),(5,'Duplicate','Single',1),(6,'Waiting','Single',1),(7,'One EP','EP',1)]]
        calls=[]
        def lid(cfg,path,method='GET',params=None,data=None):
            if path=='artist':return [{'id':1,'path':'/music/A'}]
            if path=='album':return albums
            if path=='track':return [{'title':albums[params['albumId']-1]['title']}]
            if path=='queue':return {'totalRecords':1,'records':[{'id':99,'albumId':6,'artistId':1}]}
            if path=='album/monitor':
                calls.append(data)
                for i in data['albumIds']:albums[i-1]['monitored']=data['monitored']
                return {}
            if path.startswith('album/'):return albums[int(path.split('/')[-1])-1]
            raise AssertionError(path)
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',side_effect=lid):
            self.request('/v7/settings',{'auto_apply':True,'protect_single_downloads':True})
            v131.reconcile_monitoring()
            self.assertEqual(calls,[{'albumIds':[1],'monitored':False}])
            self.assertTrue(all(a['monitored'] for a in albums[1:]))
            self.assertIn(1,v131.reconciled_ids())

    def test_manual_bulk_reports_staging_and_waits(self):
        self.start();p=self.create('A','One','One',album='One')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'nav_move_sync':True,'nav_rescan':True})
            t.scan_library()
            plan=self.request('/v72/plan',{'kind':'missed singles','all':True,'operation':'singles_both'})
            job=self.apply(plan)
            self.assertEqual(job['status'],'complete')
            self.assertEqual(job['progress']['moved'],0);self.assertEqual(job['progress']['staged'],1)
            self.assertTrue(p.exists());self.assertEqual(FLAC(p)['album'],['Singles'])

    def test_api_key_uses_only_key_auth_and_rejected_key_is_not_retried(self):
        self.start()
        with patch.dict(os.environ,{'NAVIDROME_SCAN_API_KEY':'test-key'}),patch.object(v133,'_REJECTED_AUTH',None),patch.object(m,'call',return_value={'subsonic-response':{'status':'failed','error':{'code':44}}}) as call:
            with self.assertRaises(m.ServiceError):v133.scan_status()
            with self.assertRaises(m.ServiceError):v133.scan_status()
            self.assertEqual(call.call_count,1)
            fields=call.call_args.kwargs['form']
            self.assertEqual(fields['apiKey'],'test-key');self.assertFalse({'u','p','t','s'}&set(fields))
