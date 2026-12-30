import errno, os, shutil, time, unittest
from pathlib import Path
from unittest.mock import patch
from mutagen.flac import FLAC
import test_v074
import app as m
import v7 as v
import fileops

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg required')
class ACLAndGroupTest(unittest.TestCase):
    setUp=test_v074.GenreWorkspaceTest.setUp
    tearDown=test_v074.GenreWorkspaceTest.tearDown
    post=test_v074.GenreWorkspaceTest.post
    setup_portal=test_v074.GenreWorkspaceTest.setup_portal
    login=test_v074.GenreWorkspaceTest.login
    env=test_v074.GenreWorkspaceTest.env
    create=test_v074.GenreWorkspaceTest.create
    report=test_v074.GenreWorkspaceTest.report
    plan=test_v074.GenreWorkspaceTest.plan
    apply=test_v074.GenreWorkspaceTest.apply

    def start(self):
        self.setup_portal();self.root=Path(self.tmp.name)/'music'
    def chmod_restricted(self,fn):
        def wrapped(path,*args,**kwargs):
            if Path(path).name.startswith('.mr7-'):raise PermissionError(errno.EPERM,'Operation not permitted',str(path))
            return fn(path,*args,**kwargs)
        return wrapped
    def make(self,body):
        r=self.post('/v72/plan',body);self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_acl_restricted_actual_genre_repair(self):
        self.start();p=self.create('Song',['Rap Rock']);os.chmod(p,0o664)
        rel=p.relative_to(self.root).as_posix();orig=FLAC(p).info.length;oldchmod=os.chmod
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library()
            rows=self.report('consolidation')['rows']+self.report('unmapped')['rows']
            plan=self.plan(next(x for x in rows if x['genre']=='Rap Rock'),'Rap')
            with patch.object(os,'chmod',side_effect=self.chmod_restricted(oldchmod)):
                self.assertEqual(self.apply(plan)['status'],'complete')
            self.assertEqual(FLAC(p)['genre'],['Rap']);self.assertEqual(FLAC(p).info.length,orig)
            with m.db() as c:record=__import__('json').loads(c.execute("SELECT body FROM v7_repairs ORDER BY rowid DESC LIMIT 1").fetchone()[0])
            self.assertTrue(record['permissions']['acl_compatible']);self.assertEqual(record['backup_mode'],'none')
            self.assertFalse(list(p.parent.glob('.mr7-*')))
            live=self.client.get('/api/v75/live').json();self.assertEqual(live['repair']['status'],'complete');self.assertEqual(live['repair']['changes'],{'genre':'Rap'})

    def test_group_summary_and_exclusive_genre_override(self):
        self.start();p=self.create('Mapped',['Midwest Emo']);q=self.create('Mapped 2',['Midwest Emo']);r=self.create('Mixed',['Rock','Emo']);good=self.create('Good',['Rock'])
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library()
            d=self.client.get('/api/v73/groups',params={'kind':'incorrect genres'}).json()['groups'][0]
            self.assertEqual(d['kinds']['incorrect genres'],3);self.assertEqual(d['songs'],3)
            d=self.client.get('/api/v75/group-detail',params={'artist':'A','kind':'incorrect genres'}).json()
            self.assertEqual({x['label']:x['tracks'] for x in d['genres']},{'Midwest Emo':2,'Emo + Rock':1})
            plan=self.make({'all':True,'artist':'A','kind':'incorrect genres','operation':'genre','genre':'Pop','genre_values':['Midwest Emo']})
            self.assertEqual(plan['eligible'],2);self.assertEqual(self.apply(plan)['status'],'complete')
            self.assertEqual(FLAC(p)['genre'],['Pop']);self.assertEqual(FLAC(q)['genre'],['Pop']);self.assertEqual(FLAC(r)['genre'],['Rock','Emo']);self.assertEqual(FLAC(good)['genre'],['Rock'])
            self.assertNotEqual(v.settings()['mappings']['midwest emo'],'Pop')
    def test_singles_move_only_with_acl_and_restore(self):
        self.start();p=self.create('Single',['Rap'])
        target=self.root/'Dax'/'Single Release'/'Single.flac';target.parent.mkdir(parents=True)
        p.rename(target);f=FLAC(target);f['album']=['Singles'];f['releasetype']=['single'];f['artist']=['Different credited artist'];f.save();os.chmod(target,0o664);os.utime(target,(time.time()-1800,)*2)
        other=target.parent.parent/'Other Release'/'Other.flac';other.parent.mkdir();shutil.copyfile(target,other);f=FLAC(other);f['album']=['Album'];f.save();os.utime(other,(time.time()-1800,)*2)
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.post('/v7/settings',{'backup_mode':'full'})
            v.scan_library();plan=self.make({'artist':'Dax','all':True,'kind':'missed singles','operation':'singles_folder','move_singles':True,'q':'Single Release'})
            self.assertEqual(plan['eligible'],1);self.assertEqual(plan['moves'],1)
            oldchmod=os.chmod
            with patch.object(os,'chmod',side_effect=self.chmod_restricted(oldchmod)):
                self.assertEqual(self.apply(plan)['status'],'complete')
                moved=self.root/'Dax'/'Singles'/'Single.flac';self.assertTrue(moved.exists());self.assertFalse(target.exists());self.assertTrue(other.exists())
                self.assertEqual(FLAC(moved)['artist'],['Dax']);self.assertEqual(FLAC(moved)['album'],['Singles'])
                with m.db() as c:rid=c.execute('SELECT id FROM v7_repairs ORDER BY rowid DESC LIMIT 1').fetchone()[0]
                record=v.obj('v7_repairs',rid);self.assertEqual(record['backup_mode'],'full');self.assertTrue(record['backup'])
                v.undo_repair(rid,'owner');self.assertTrue(target.exists());self.assertFalse(moved.exists());self.assertEqual(FLAC(target)['artist'],['Different credited artist'])
    def test_permission_streak_and_retry_only_unresolved(self):
        self.start();paths=[self.create('Track '+str(i),['Rap Rock']) for i in range(5)]
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library()
            plan=self.make({'all':True,'artist':'A','kind':'incorrect genres','genre':'Rap','operation':'genre'})
            self.assertEqual(plan['eligible'],5)
            original=fileops.copy_file
            def denied(src,dst,**kw):
                if Path(dst).name.startswith('.mr7-'):raise fileops.OperationError('creating temporary file',PermissionError(errno.EACCES,'Denied'))
                return original(src,dst,**kw)
            with patch.object(fileops,'copy_file',side_effect=denied):
                job=self.apply(plan)
            self.assertEqual(job['status'],'failed');self.assertEqual(job['progress']['done'],3);self.assertEqual(job['progress']['failed'],3);self.assertTrue(job['retry_available'])
            self.assertTrue(all(FLAC(x)['genre']==['Rap Rock'] for x in paths))
            # A track changed after failure must never be silently overwritten on retry.
            f=FLAC(paths[0]);f['genre']=['Rock'];f.save();os.utime(paths[0],(time.time()-1700,)*2)
            draft=self.post('/v75/retry-preview',{'id':job['id']});self.assertEqual(draft.status_code,200,draft.text);draft=draft.json();self.assertEqual(draft['eligible'],4);self.assertEqual(draft['skipped'],1)
            self.assertEqual(self.apply(draft)['status'],'complete');self.assertEqual(FLAC(paths[0])['genre'],['Rock']);self.assertTrue(all(FLAC(p)['genre']==['Rap'] for p in paths[1:]))
    def test_acl_diagnostic_no_original_change_and_admin(self):
        self.start();p=self.create('Song',['Rock']);rel=p.relative_to(self.root).as_posix();before=p.read_bytes()
        with patch.dict(os.environ,self.env(self.root)):
            with patch.object(os,'chmod',side_effect=self.chmod_restricted(os.chmod)):
                resp=self.post('/v75/write-test',{'path':rel});self.assertEqual(resp.status_code,200,resp.text);d=resp.json();self.assertEqual(d['status'],'passed')
                self.assertTrue(any(x['status']=='ACL restricted' for x in d['steps']))
            self.assertEqual(p.read_bytes(),before);self.assertFalse(list(p.parent.glob('.mr7-test-*')))
            self.login('listener')
            self.assertEqual(self.post('/v75/write-test',{'path':rel}).status_code,403)
            for endpoint in ('/api/v75/live','/api/v75/group-detail?artist=A','/api/v75/group-art?path=A'):
                self.assertEqual(self.client.get(endpoint).status_code,403)
            self.assertEqual(self.post('/v75/retry-preview',{'id':'fake'}).status_code,403)


    def test_real_publish_denial_preserves_original_and_cleans_temp(self):
        self.start();p=self.create('Song',['Rap Rock']);before=p.read_bytes()
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library()
            plan=self.make({'all':True,'artist':'A','kind':'incorrect genres','operation':'genre','genre':'Rap'})
            replace=os.replace
            def denied(src,dest,*args,**kwargs):
                if Path(src).name.startswith('.mr7-') and Path(dest)==p:
                    raise PermissionError(errno.EPERM,'Operation not permitted',str(dest))
                return replace(src,dest,*args,**kwargs)
            with patch.object(os,'replace',side_effect=denied):
                job=self.apply(plan)
            self.assertEqual(job['status'],'failed')
            self.assertEqual(p.read_bytes(),before)
            self.assertFalse(list(p.parent.glob('.mr7-*')))
            self.assertEqual(self.client.get('/api/v75/live').json()['repair']['status'],'failed')
            self.assertTrue(job['retry_available'])
