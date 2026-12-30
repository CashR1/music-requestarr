import json, os, time, unittest, shutil, subprocess
from pathlib import Path
from unittest.mock import patch
import test_portal
import app as m
import v7 as v
import v72

class InlineFixTest(unittest.TestCase):
    setUp=test_portal.PortalTest.setUp
    tearDown=test_portal.PortalTest.tearDown
    post=test_portal.PortalTest.post
    setup_portal=test_portal.PortalTest.setup_portal
    login=test_portal.PortalTest.login
    def file(self,root,rel):
        p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'synthetic audio fixture');os.utime(p,(time.time()-1800,)*2);return p
    def info(self,p):
        tags={k:'' for k in v.TAG_KEYS}
        tags.update(artist=p.parent.parent.name,albumartist=p.parent.parent.name,album='Singles' if p.stem.startswith('Tagged') else 'Release',title=p.stem,genre='Midwest Emo' if p.stem.startswith('Mapped') else 'Mystery' if p.stem.startswith('Unknown') else 'Rock')
        return {'tags':tags,'values':{k:[val] if val else [] for k,val in tags.items()},'extra':[],'length':5,'bitrate':96,'sample_rate':44100,'format':'MP3','lossless':False,'signature':v.signature(p),'size':p.stat().st_size,'embedded_art':False,'singles_identity':{'version':4,'release_types':['single'] if p.parent.name=='Release' else []}}
    def env(self,root):return {'MUSIC_LIBRARY_ROOT':str(root),'MUSIC_LIBRARY_WRITE_ENABLED':'true'}
    def make_plan(self,body):
        r=self.post('/v72/plan',body);self.assertEqual(r.status_code,200,r.text);return r.json()
    def queue(self,p):
        r=self.post('/v72/apply',{'id':p['id'],'confirm':True});self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_distinct_single_reasons_and_no_unsafe_move(self):
        self.setup_portal();root=Path(self.tmp.name)/'music'
        for path in ['A/Release/Track.mp3','B/Release/Tagged.mp3','C/Singles/Track.mp3','C/Singles/Tagged.mp3','D/Album/Tagged.mp3','D/Album/Track.mp3']:self.file(root,path)
        with patch.dict(os.environ,self.env(root)),patch.object(v,'current_info',side_effect=self.info):
            self.post('/v7/settings',{'singles_identity':False})
            v.scan_library();rows=self.client.get('/api/v7/issues?kind=missed%20singles').json()['rows'];d={r['path']:r for r in rows}
            self.assertEqual(d['A/Release/Track.mp3']['single_reason'],'wrong folder and album tag')
            self.assertEqual(d['B/Release/Tagged.mp3']['single_reason'],'wrong folder')
            self.assertEqual(d['C/Singles/Track.mp3']['single_reason'],'wrong album tag')
            self.assertNotIn('C/Singles/Tagged.mp3',d)
            self.assertEqual(d['D/Album/Tagged.mp3']['single_reason'],'tagged outside multi-file folder')
            p=self.make_plan({'all':True,'kind':'missed singles'})
            self.assertEqual(p['eligible'],3);self.assertEqual(p['moves'],2);self.assertEqual(p['skipped'],1)
            p=self.make_plan({'ids':[d['B/Release/Tagged.mp3']['id']],'move_singles':False})
            self.assertIsNone(p['id'])
    def test_categorywide_selection_snapshot_exclusions(self):
        self.setup_portal();root=Path(self.tmp.name)/'music'
        for i in range(61):self.file(root,f'A/Release {i}/Mapped {i}.mp3')
        self.file(root,'B/Unknown/Unknown.mp3')
        with patch.dict(os.environ,self.env(root)),patch.object(v,'current_info',side_effect=self.info):
            self.post('/v7/settings',{'genre_strip_unresolved':False})
            v.scan_library();d=self.client.get('/api/v7/issues?kind=incorrect%20genres').json();self.assertEqual(d['total'],62);self.assertEqual(len(d['rows']),30)
            exclude=d['rows'][0]['id']
            p=self.make_plan({'all':True,'kind':'incorrect genres','exclude':[exclude]})
            self.assertEqual(p['selected'],61);self.assertEqual(p['eligible'],60);self.assertEqual(p['skipped'],1)
            j=self.queue(p);self.assertEqual(self.post('/v72/apply',{'id':p['id'],'confirm':True}).status_code,409)
            # A new file added after approval must not join the immutable snapshot.
            self.file(root,'C/New/Mapped new.mp3');v.scan_library()
            with patch.object(v,'repair',return_value={'status':'complete'}) as repair:
                v.process_job();self.assertEqual(repair.call_count,60)
                job=v.obj('v7_jobs',j['id']);self.assertEqual(job['status'],'complete');self.assertEqual(job['progress']['succeeded'],60)
                self.assertNotIn('C/New/Mapped new.mp3',[x.args[0]['path'] for x in repair.call_args_list])
            p=self.make_plan({'all':True,'kind':'incorrect genres','q':'B/','genre':'Emo'});self.assertEqual(p['sample'][0]['changes']['genre'],'Emo')
            self.assertEqual(self.post('/v72/plan',{'all':True,'kind':'incorrect genres','genre':'Not approved'}).status_code,400)
    def test_bulk_dismiss_and_restore_and_permissions(self):
        self.setup_portal();root=Path(self.tmp.name)/'music'
        for i in range(36):self.file(root,f'A/Album {i}/Track {i}.mp3')
        with patch.dict(os.environ,self.env(root)),patch.object(v,'current_info',side_effect=self.info):
            self.post('/v7/settings',{'quality':True})
            v.scan_library()
            p=self.make_plan({'all':True,'kind':'low quality','action':'dismiss'});self.assertEqual(p['eligible'],36)
            j=self.queue(p);v.process_job();self.assertEqual(v.obj('v7_jobs',j['id'])['progress']['succeeded'],36)
            self.assertEqual(self.client.get('/api/v7/issues?kind=low%20quality').json()['total'],0)
            self.assertEqual(self.post('/v72/restore-dismissed',{'confirm':True}).json()['restored'],36)
            self.assertEqual(self.client.get('/api/v7/issues?kind=low%20quality').json()['total'],36)
            self.login('listener')
            for path,body in [('plan',{'all':True}),('apply',{'id':p['id'],'confirm':True}),('restore-dismissed',{'confirm':True})]:self.assertEqual(self.post('/v72/'+path,body).status_code,403)
            self.assertEqual(self.client.get('/api/v72/watch').status_code,403)
    def test_optional_scans_and_stat_only_watcher(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';a=self.file(root,'A/Album/Track.mp3')
        self.file(root,'A/Other/Track.mp3')
        with patch.dict(os.environ,self.env(root)),patch.object(v,'current_info',side_effect=self.info) as read:
            self.post('/v7/settings',{'duplicates':True,'quality':True,'missing_art':True})
            v.scan_library()
            counts=self.client.get('/api/v7/issues').json()['counts'];self.assertGreater(counts['duplicates'],0);self.assertGreater(counts['missing artwork'],0)
            self.post('/v7/settings',{'enabled':True,'watch_changes':True,'scheduled_scan':False,'duplicates':False,'quality':False,'missing_art':False})
            d=self.client.get('/api/v7/issues').json();self.assertNotIn('duplicates',d['counts']);self.assertNotIn('low quality',d['counts']);self.assertNotIn('missing artwork',d['counts'])
            v.scan_library();read.reset_mock()
            probe=v72.change_probe(root);self.assertEqual(probe['changed'],0);self.assertEqual(probe['missing'],0);read.assert_not_called()
            with patch.object(v,'job_enqueue') as enqueue:
                v72.auto_scan_tick(-100);enqueue.assert_not_called()
                self.file(root,'B/New/Track.mp3');v72.auto_scan_tick(-100);enqueue.assert_called_once()
                self.assertFalse(enqueue.call_args.args[2]['full'])
            read.assert_not_called()
    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg needed')
    def test_real_inline_genre_and_single_repair(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';p=root/'A'/'Single'/'Track.flac';p.parent.mkdir(parents=True)
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t','1','-metadata','title=Track','-metadata','artist=A','-metadata','album_artist=A','-metadata','album=Release','-metadata','genre=Midwest Emo','-metadata','releasetype=single','-y',str(p)],check=True)
        os.utime(p,(time.time()-1800,)*2)
        with patch.dict(os.environ,self.env(root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}),patch.object(v,'rescan',return_value=True):
            self.post('/v7/settings',{'backup_mode':'full'})
            v.scan_library();preview=self.make_plan({'all':True,'action':'fix'});self.assertEqual(preview['eligible'],1);self.assertEqual(preview['moves'],1)
            j=self.queue(preview);v.process_job();job=v.obj('v7_jobs',j['id']);self.assertEqual(job['status'],'complete',job)
            dest=root/'A'/'Singles'/'Track.flac';self.assertTrue(dest.exists());self.assertFalse(p.exists())
            tags=v.safe_audio_info(dest)['tags'];self.assertEqual(tags['genre'],'Emo');self.assertEqual(tags['album'],'Singles')
            self.assertTrue(v.obj('v7_runtime','quick-refresh')['pending'])
            record=self.client.get('/api/v7/repairs').json()[0];v.undo_repair(record['id'],'owner');self.assertTrue(p.exists());self.assertFalse(dest.exists())
    def test_changed_file_rejected_and_cancellation(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';p=self.file(root,'A/Release/Mapped 1.mp3')
        with patch.dict(os.environ,self.env(root)),patch.object(v,'current_info',side_effect=self.info):
            v.scan_library();plan=self.make_plan({'all':True,'kind':'incorrect genres'});job=self.queue(plan)
            # changed after selection but before execution: actual repair rejects stale signature
            p.write_bytes(b'changed after approval');v.process_job()
            self.assertEqual(v.obj('v7_jobs',job['id'])['status'],'failed')
            v.scan_library();plan=self.make_plan({'all':True,'kind':'incorrect genres'});job=self.queue(plan)
            r=self.post('/v7/jobs/cancel',{'id':job['id']});self.assertEqual(r.status_code,200);self.assertEqual(v.obj('v7_jobs',job['id'])['status'],'cancelled')
