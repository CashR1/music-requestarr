import json, os, time, unittest, subprocess, shutil
from pathlib import Path
from unittest.mock import patch
import test_v072
import app as m
import v7 as v
import v72
import v73
import genre_rules as gr

class UpgradeTest(unittest.TestCase):
    setUp=test_v072.InlineFixTest.setUp
    tearDown=test_v072.InlineFixTest.tearDown
    post=test_v072.InlineFixTest.post
    setup_portal=test_v072.InlineFixTest.setup_portal
    login=test_v072.InlineFixTest.login
    file=test_v072.InlineFixTest.file
    info=test_v072.InlineFixTest.info
    env=test_v072.InlineFixTest.env
    make_plan=test_v072.InlineFixTest.make_plan
    queue=test_v072.InlineFixTest.queue

    def test_expanded_map_and_existing_customization(self):
        self.setup_portal();s=v.settings()
        self.assertGreater(len(s['mappings']),1000)
        for source,target in [('MIDWEST–EMO','Emo'),('shoegazing','Alternative Rock'),('Dream-Pop','Indie'),('Melodic Death Metal','Metal'),('Drum & Bass','Electronic'),('French Rap','Rap'),('Neo Soul','R&B'),('symphonic rock','Progressive Rock')]:
            self.assertEqual(v.canonical_genre([source],s),target)
        self.assertIsNone(v.canonical_genre(['Rock; Hip-Hop'],s));self.assertIsNone(v.canonical_genre(['not an actual genre'],s))
        v.put('v7_settings',1,{'mappings':dict(v.LEGACY_MAPPING)|{'my sound':'Rock'},'auto_apply':False,'enabled':True})
        s=v.settings();self.assertEqual(s['mappings']['my sound'],'Rock');self.assertEqual(s['mappings']['bedroom pop'],'Indie')
        self.assertEqual(self.post('/v7/settings',{'mappings':s['mappings']}).status_code,200)

    def test_group_tree_scope_boundaries_and_group_edit(self):
        self.setup_portal();root=Path(self.tmp.name)/'music'
        for path in ['A/Record/Mapped 1.mp3','A/Record/Mapped 2.mp3','A/Record/Normal.mp3','A/Record Two/Mapped 3.mp3','AB/Record/Mapped 4.mp3']:self.file(root,path)
        with patch.dict(os.environ,self.env(root)),patch.object(v,'current_info',side_effect=self.info):
            v.scan_library()
            d=self.client.get('/api/v73/groups',params={'kind':'incorrect genres'}).json()
            self.assertEqual({x['path']:x['songs'] for x in d['groups']},{'A':3,'AB':1})
            d=self.client.get('/api/v73/groups',params={'artist':'A','kind':'incorrect genres'}).json()
            self.assertEqual({x['path']:x['songs'] for x in d['groups']},{'A/Record':2,'A/Record Two':1})
            d=self.client.get('/api/v73/groups',params={'artist':'A','album':'A/Record','kind':'incorrect genres'}).json()
            self.assertEqual(len(d['rows']),2)
            p=self.make_plan({'artist':'A','album':'A/Record','kind':'incorrect genres','all':True})
            self.assertEqual(p['eligible'],2)
            p=self.make_plan({'artist':'A','album':'A/Record','scope_edit':True,'changes':{'genre':'Emo'}})
            self.assertEqual(p['selected'],3);self.assertEqual(p['eligible'],3);self.assertEqual(p['no_backups'],3);self.assertEqual(p['backup_bytes'],0)
            self.assertEqual(self.post('/v72/plan',{'artist':'A','scope_edit':True,'changes':{'album':'All'}}).status_code,400)
            self.assertEqual(self.post('/v72/plan',{'artist':'A','album':'AB/Record','all':True}).status_code,400)

    def test_missing_genre_local_inference_and_report(self):
        self.setup_portal();root=Path(self.tmp.name)/'music'
        for name in ['Mapped 1','Mapped 2','Blank','Unknown']:self.file(root,'A/Record/'+name+'.mp3')
        self.file(root,'B/Release/Unknown.mp3')
        def info(p):
            d=self.info(p)
            if p.stem=='Blank':
                d['tags']['genre']='';d['values']['genre']=[]
            return d
        with patch.dict(os.environ,self.env(root)),patch.object(v,'current_info',side_effect=info):
            v.scan_library()
            rows=self.client.get('/api/v7/issues?kind=missing%20genres').json()['rows']
            self.assertEqual(len(rows),1);self.assertEqual(rows[0]['suggested']['genre'],'Emo')
            rows=self.client.get('/api/v7/issues?kind=incorrect%20genres').json()['rows']
            self.assertEqual(next(r for r in rows if r['path']=='A/Record/Unknown.mp3')['suggested']['genre'],'Emo')
            d=self.client.get('/api/v73/genre-report').json();self.assertEqual(d['missing'],1);self.assertEqual(d['unknown'][0]['genre'],'Mystery')
            self.assertEqual(self.post('/v73/learn',{'source':'Mystery','genre':'Rock'}).status_code,200)
            self.assertEqual(v.canonical_genre(['Mystery'],v.settings()),'Rock')
            self.post('/v7/settings',{'missing_genre':False})
            self.assertEqual(self.client.get('/api/v7/issues?kind=missing%20genres').json()['total'],0)
            self.assertEqual(self.client.get('/api/v73/stats').json()['indexed'],5)

    def test_new_files_only_scan_defaults_and_schedule(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';self.file(root,'A/Record/Mapped old.mp3')
        with patch.dict(os.environ,self.env(root)),patch.object(v,'current_info',side_effect=self.info):
            s=v.settings();self.assertTrue(s['enabled']);self.assertTrue(s['watch_changes']);self.assertFalse(s['full_scan_schedule']);self.assertTrue(s['auto_apply'])
            v.scan_library()
            new=self.file(root,'B/Record/Mapped new.mp3')
            with patch.object(v,'repair',return_value={}) as repair:
                v.scan_library(apply=True,new_only=True)
                self.assertEqual([x.args[0]['path'] for x in repair.call_args_list],['B/Record/Mapped new.mp3'])
            self.assertTrue(v73.repair_allowed({'repair_window':True,'repair_start_hour':22,'repair_end_hour':6},2))
            self.assertFalse(v73.repair_allowed({'repair_window':True,'repair_start_hour':22,'repair_end_hour':6},12))
            self.post('/v7/settings',{'full_scan_schedule':True,'full_scan_hours':1})
            v.scan_library();v.put('v7_runtime','last-full',{'ts':m.now()-3601})
            with patch.object(v,'job_enqueue') as enqueue:
                v72.auto_scan_tick(-100);self.assertTrue(enqueue.call_args.args[2]['full']);self.assertTrue(enqueue.call_args.args[2]['new_only'])

    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg required')
    def test_no_backup_and_flac_metadata_restore(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';p=root/'A'/'Album'/'Track.flac';p.parent.mkdir(parents=True)
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t','1','-metadata','title=Track','-metadata','artist=A','-metadata','genre=Midwest Emo','-y',str(p)],check=True)
        os.utime(p,(time.time()-1800,)*2)
        env=self.env(root)
        with patch.dict(os.environ,env),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            rel=p.relative_to(root).as_posix()
            record=v.repair({'path':rel,'signature':v.signature(p),'changes':{'genre':'Emo'}},'owner')
            self.assertIsNone(record['backup']);self.assertEqual(v.safe_audio_info(p)['tags']['genre'],'Emo')
            self.assertEqual(self.post('/v7/undo',{'id':record['id'],'confirm':True}).status_code,409)
            self.post('/v7/settings',{'backup_mode':'metadata'})
            os.utime(p,(time.time()-1800,)*2)
            record=v.repair({'path':rel,'signature':v.signature(p),'changes':{'genre':'Rock'}},'owner')
            self.assertEqual(record['backup_mode'],'metadata');self.assertLess(record['backup_bytes'],p.stat().st_size)
            v.undo_repair(record['id'],'owner');self.assertEqual(v.safe_audio_info(p)['tags']['genre'],'Emo')

    def test_exact_artist_enrichment_and_admin_only(self):
        self.setup_portal();from test_portal import MID
        with patch.object(m,'catalog',return_value=[{'artistName':'A','foreignArtistId':MID,'genres':['Midwest Emo']}]),patch.object(m,'public_metadata',return_value={'genres':[{'name':'Midwest Emo','count':10}]}):
            cat=v73.refresh_catalog();v73.queue_enrichment({'A'});self.assertTrue(v73.enrich_once(cat));hints,sources=v73.library_hints({},v.settings());self.assertEqual(hints['a'],'Emo');self.assertEqual(sources['a'],'Lidarr exact artist')
        self.login('listener')
        for endpoint in ('groups','stats','genre-report'):self.assertEqual(self.client.get('/api/v73/'+endpoint).status_code,403)
        self.assertEqual(self.post('/v73/learn',{'source':'test','genre':'Emo'}).status_code,403)
