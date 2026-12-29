"""Real silent file repairs; no external music or live services."""
import json, os, shutil, subprocess, threading, time, unittest
from pathlib import Path
from unittest.mock import patch
from mutagen.flac import FLAC
from mutagen.id3 import ID3,TXXX,TPE1,TPE2,UFID
import app as m
import v7 as v
import v76
import test_v074

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg required')
class FastMaintenanceTest(unittest.TestCase):
    setUp=test_v074.GenreWorkspaceTest.setUp
    tearDown=test_v074.GenreWorkspaceTest.tearDown
    post=test_v074.GenreWorkspaceTest.post
    setup_portal=test_v074.GenreWorkspaceTest.setup_portal
    login=test_v074.GenreWorkspaceTest.login
    env=test_v074.GenreWorkspaceTest.env
    create=test_v074.GenreWorkspaceTest.create
    apply=test_v074.GenreWorkspaceTest.apply

    def start(self):
        self.setup_portal();self.root=Path(self.tmp.name)/'music'
    def old(self,p):os.utime(p,(time.time()-1800,)*2)
    def request(self,url,body):
        r=self.post(url,body);self.assertEqual(r.status_code,200,r.text);return r.json()
    def report(self,kind='all'):
        r=self.client.get('/api/v76/genre-report',params={'kind':kind});self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_fast_batch_confidence_and_learning(self):
        self.start();p=self.create('One',['Emo','Unknown scene']);q=self.create('Two',['Rock','Rock']);r=self.create('Ambiguous',['Emo','Hip-Hop'])
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library()
            d=self.report();self.assertEqual(d['high_tracks'],2);self.assertEqual(d['suggested_tracks'],2)
            res=self.request('/v76/genre-batch',{'mode':'high','learn':True})
            self.assertEqual(res['summary']['eligible'],2);self.assertEqual(len(res['summary']['genre_groups']),2)
            self.assertEqual(self.report()['queued_groups'],2)
            self.assertEqual(self.post('/v76/genre-batch',{'mode':'high'}).status_code,409)
            self.assertTrue(v.process_job())
            self.assertEqual(FLAC(p)['genre'],['Emo']);self.assertEqual(FLAC(q)['genre'],['Rock']);self.assertEqual(FLAC(r)['genre'],['Emo','Hip-Hop'])
            self.assertEqual(v.settings()['genre_combinations'][v76.combo_key(['Unknown scene','Emo'])],'Emo')
            self.assertEqual(v.obj('v7_jobs',res['job']['id'])['progress']['workers'],2)
            manual=next(x for x in self.report()['rows'] if x['genre']=='Emo + Hip-Hop')
            res=self.request('/v76/genre-batch',{'mode':'manual','groups':[{'id':manual['id'],'target':'Hip-Hop'}],'learn':True})
            v.process_job();self.assertEqual(FLAC(r)['genre'],['Hip-Hop'])
            self.assertEqual(v.canonical_genre(['Hip-Hop','Emo'],v.settings()),'Hip-Hop')
            self.assertEqual(self.report()['counts'].get('all'),0)
    def test_global_artist_only_normalization_flac_and_mp3(self):
        self.start();p=self.create('FLAC',['Rock']);f=FLAC(p)
        f['artist']=['Wrong','Another'];f['albumartist']=['Wrong'];f['artists']=['Wrong','Another'];f['musicbrainz_artistid']=['artist-id'];f['musicbrainz_albumartistid']=['album-artist-id'];f['musicbrainz_albumid']=['release-id'];f['musicbrainz_trackid']=['recording-id'];f['musicbrainz_releasegroupid']=['group-id'];f['musicbrainz_workid']=['work-id'];f.save();self.old(p)
        q=self.root/'B'/'Release'/'MP3.mp3';q.parent.mkdir(parents=True)
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t','0.2','-metadata','title=Test','-y',str(q)],check=True)
        tags=ID3(q);tags.add(TPE1(encoding=3,text=['Wrong','Extra']));tags.add(TPE2(encoding=3,text=['Wrong']));tags.add(TXXX(encoding=3,desc='MusicBrainz Artist Id',text=['artist']));tags.add(TXXX(encoding=3,desc='MusicBrainz Album Artist Id',text=['album-artist']));tags.add(TXXX(encoding=3,desc='MusicBrainz Album Id',text=['release']));tags.add(UFID(owner='http://musicbrainz.org',data=b'recording'));tags.save(q);self.old(q)
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library()
            plan=self.request('/v72/plan',{'all':True,'kind':'metadata','operation':'metadata_normalize','fast':True})
            self.assertEqual(plan['eligible'],2)
            job=self.apply(plan);self.assertEqual(job['status'],'complete',job)
            f=FLAC(p);self.assertEqual(f['artist'],['A']);self.assertEqual(f['albumartist'],['A']);self.assertNotIn('artists',f);self.assertNotIn('musicbrainz_artistid',f);self.assertNotIn('musicbrainz_albumartistid',f)
            for key,val in [('musicbrainz_albumid','release-id'),('musicbrainz_trackid','recording-id'),('musicbrainz_releasegroupid','group-id'),('musicbrainz_workid','work-id')]:self.assertEqual(f[key],[val])
            tags=ID3(q);self.assertEqual(tags['TPE1'].text,['B']);self.assertEqual(tags['TPE2'].text,['B']);self.assertNotIn('TXXX:MusicBrainz Artist Id',tags);self.assertNotIn('TXXX:MusicBrainz Album Artist Id',tags);self.assertEqual(tags['TXXX:MusicBrainz Album Id'].text,['release']);self.assertIn('UFID:http://musicbrainz.org',tags)
    def test_editor_multi_common_single_raw_and_stale_signatures(self):
        self.start();p=self.create('One',['Rock']);q=self.create('Two',['Emo'])
        f=FLAC(p);f['custom_label']=['Before'];f['musicbrainz_albumid']=['release'];f.save();self.old(p)
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library()
            d=self.client.get('/api/v76/editor-files').json();self.assertEqual(d['total'],2)
            files=[{'path':x['path'],'signature':x['signature']} for x in d['rows']]
            raw=self.client.get('/api/v76/editor-file',params={'path':files[0]['path']}).json()
            self.assertTrue(any(x['key']=='custom_label' and x['editable'] for x in raw['raw']))
            self.assertTrue(any(x['key']=='musicbrainz_albumid' and not x['editable'] for x in raw['raw']))
            plan=self.request('/v76/editor-plan',{'files':files,'changes':{'composer':'Composer','comment':'Note','genre':'Pop'},'clear':['date']})
            self.assertEqual(self.apply(plan)['status'],'complete')
            for path in (p,q):self.assertEqual(FLAC(path)['composer'],['Composer']);self.assertEqual(FLAC(path)['comment'],['Note']);self.assertEqual(FLAC(path)['genre'],['Pop']);self.old(path)
            stale=self.request('/v76/editor-plan',{'files':files,'changes':{'artist':'Stale'}});self.assertIsNone(stale['id'])
            v.scan_library()
            path=p.relative_to(self.root).as_posix();sig=v.signature(p)
            plan=self.request('/v76/editor-plan',{'files':[{'path':path,'signature':sig}], 'raw_edits':{'custom_label':'After'},'clear':['comment']})
            self.assertEqual(self.apply(plan)['status'],'complete')
            self.assertEqual(FLAC(p)['custom_label'],['After']);self.assertNotIn('comment',FLAC(p));self.assertEqual(FLAC(p)['musicbrainz_albumid'],['release'])
            self.assertEqual(self.post('/v76/editor-plan',{'all':True,'changes':{'genre':'Unknown not approved'}}).status_code,400)
            self.login('listener')
            for endpoint in ('/api/v76/editor-files','/api/v76/editor-file?path='+path,'/api/v76/genre-report'):self.assertEqual(self.client.get(endpoint).status_code,403)
            self.assertEqual(self.post('/v76/editor-plan',{'all':True,'changes':{'artist':'No'}}).status_code,403)
    def test_conservative_context_and_preview(self):
        self.start();p=self.create('Candidate',['Indie Rock','Rock']);q=self.create('Ambiguous',['Emo','Hip-Hop'])
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library();d=self.report();self.assertEqual(d['high_tracks'],0);self.assertEqual(d['suggested_tracks'],1)
            self.assertEqual(next(x for x in d['rows'] if x['genre']=='Indie Rock + Rock')['suggested'],'Indie Rock')
            self.assertIsNone(v.canonical_genre(['Emo','Hip-Hop'],v.settings()))
            self.assertEqual(FLAC(p)['genre'],['Indie Rock','Rock'])
    def test_pause_resume_flag_is_admin_only(self):
        self.start()
        with patch.dict(os.environ,self.env(self.root)):
            ident='test-job';v.put('v7_jobs',ident,{'id':ident,'kind':'bulk fix','status':'running','body':{}})
            self.assertTrue(self.request('/v76/job-pause',{'id':ident,'pause':True})['paused'])
            self.assertTrue(v76.paused(ident));self.login('listener');self.assertEqual(self.post('/v76/job-pause',{'id':ident,'pause':False}).status_code,403)
            self.login('owner');self.assertFalse(self.request('/v76/job-pause',{'id':ident,'pause':False})['paused'])
            self.assertFalse(v76.paused(ident))
    def test_pause_waits_for_active_file_and_resumes(self):
        self.start();paths=[self.create('Pause '+str(i),['Rap Rock']) for i in range(3)]
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library()
            self.request('/v7/settings',{'repair_workers':1})
            d=self.request('/v76/genre-batch',{'mode':'high'})
            first=threading.Event();release=threading.Event();calls=[];repair=v.repair
            def slow(plan,actor):
                calls.append(plan['path'])
                if len(calls)==1:first.set();release.wait(3)
                return repair(plan,actor)
            with patch.object(v,'repair',side_effect=slow):
                th=threading.Thread(target=v.process_job,daemon=True);th.start()
                try:
                    self.assertTrue(first.wait(2));self.request('/v76/job-pause',{'id':d['job']['id'],'pause':True});release.set()
                    time.sleep(.35);self.assertEqual(len(calls),1)
                    self.request('/v76/job-pause',{'id':d['job']['id'],'pause':False});th.join(5);self.assertFalse(th.is_alive())
                finally:
                    release.set()
                    with v76.PAUSE_CONDITION:
                        v76.PAUSED.discard(d['job']['id']);v76.PAUSE_CONDITION.notify_all()
                    th.join(5)
            self.assertEqual(v.obj('v7_jobs',d['job']['id'])['status'],'complete')
            self.assertTrue(all(FLAC(p)['genre']==['Rap'] for p in paths))
    def test_verified_own_repair_can_be_reedited_but_external_change_settles(self):
        self.start();p=self.create('Song',['Rap Rock'])
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library();j=self.request('/v76/genre-batch',{'mode':'high'});v.process_job()
            self.assertEqual(v.obj('v7_jobs',j['job']['id'])['status'],'complete')
            self.assertLess(time.time()-p.stat().st_mtime,60)
            path=p.relative_to(self.root).as_posix()
            plan=self.request('/v76/editor-plan',{'files':[{'path':path,'signature':v.signature(p)}],'changes':{'title':'Changed'}})
            self.assertEqual(self.apply(plan)['status'],'complete')
            f=FLAC(p);f['title']=['External'];f.save()
            v.scan_library()
            plan=self.request('/v76/editor-plan',{'files':[{'path':path,'signature':v.signature(p)}],'changes':{'title':'Rejected'}})
            self.assertEqual(self.apply(plan)['status'],'failed');self.assertEqual(FLAC(p)['title'],['External'])
