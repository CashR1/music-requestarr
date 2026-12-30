import os,time,unittest,shutil,subprocess
from pathlib import Path
from unittest.mock import patch
from test_portal import PortalTest
import app as m
import v7 as v
import v71

class ReliabilityTest(unittest.TestCase):
    setUp=PortalTest.setUp
    tearDown=PortalTest.tearDown
    post=PortalTest.post
    setup_portal=PortalTest.setup_portal
    login=PortalTest.login

    def fake_file(self,root,artist,album,name):
        p=root/artist/album/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'synthetic test data')
        return p

    def info(self,p):
        tags={key:'' for key in v.TAG_KEYS}
        tags.update(artist=p.parent.parent.name,albumartist=p.parent.parent.name,album=p.parent.name,title=p.stem,genre='Rock')
        return {'tags':tags,'values':{key:[value] if value else [] for key,value in tags.items()},'extra':[],'length':5,'bitrate':320,'sample_rate':44100,'format':'MP3','lossless':False,'signature':v.signature(p),'size':p.stat().st_size,'embedded_art':True}

    def test_partial_retains_old_branch_and_skips_automatic_writes(self):
        self.setup_portal();root=Path(self.tmp.name)/'music'
        a=self.fake_file(root,'A','Album','Track.mp3');b=self.fake_file(root,'B','Album','Track.mp3')
        walk=os.walk
        with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root),'MUSIC_LIBRARY_WRITE_ENABLED':'true'}),patch.object(v,'current_info',side_effect=self.info):
            v.scan_library();self.assertEqual(v.state()['files'],2)
            before=self.client.get('/api/v7/issues').json()['total']
            def partial(path,**kwargs):
                yield str(root),['A','B'],[]
                yield str(root/'A'),['Album'],[]
                yield str(a.parent),[],[a.name]
                kwargs['onerror'](PermissionError(13,'Permission denied',str(root/'B')))
            with patch.object(v.os,'walk',side_effect=partial):
                d=v.scan_library(apply=True)
                self.assertEqual(d['status'],'partial',d)
                self.assertEqual(d['files'],1)
                self.assertEqual(d['retained'],1)
                self.assertEqual(d['errors'][0]['path'],'B')
                self.assertEqual(d['repaired'],0)
                self.assertEqual(self.client.get('/api/v7/issues').json()['total'],before)
                self.assertEqual(self.client.get('/api/v7/status').json()['indexed'],2)
            v.scan_library();self.assertEqual(v.state()['status'],'complete')

    def test_root_denial_retains_index_and_diagnostics(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';self.fake_file(root,'A','Album','Track.mp3')
        with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root)}),patch.object(v,'current_info',side_effect=self.info):
            v.scan_library()
            with patch.object(v.os,'scandir',side_effect=PermissionError(13,'Permission denied',str(root))):
                with self.assertRaises(OSError):v.scan_library()
                self.assertEqual(v.state()['status'],'failed')
                self.assertEqual(v.state()['errors'][0]['path'],'.')
                self.assertFalse(v71.root_diagnostic()['can_scan'])
            self.assertEqual(self.client.get('/api/v7/status').json()['indexed'],1)

    def test_cancel_retains_previous_index(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';self.fake_file(root,'A','Album','Track.mp3')
        with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root)}),patch.object(v,'current_info',side_effect=self.info):
            v.scan_library();self.fake_file(root,'B','Album','Other.mp3')
            v.SCAN_CANCEL.set()
            try:self.assertEqual(v.scan_library()['status'],'cancelled')
            finally:v.SCAN_CANCEL.clear()
            self.assertEqual(self.client.get('/api/v7/status').json()['indexed'],1)

    def test_connections_secret_editor_and_admin(self):
        self.setup_portal()
        with patch.dict(os.environ,{'FANART_API_KEY':'ENVKEY'}):
            r=self.post('/v71/connections',{'slskd_url':'http://slskd:5030','slskd_key':'sl-secret','fanart_key':'fan-secret'})
            self.assertEqual(r.status_code,200,r.text)
            self.assertNotIn('fan-secret',r.text);self.assertNotIn('sl-secret',r.text)
            self.assertEqual(v71.fanart_key(),'fan-secret')
            self.assertEqual(m.v4_settings()['slskd_key'],'sl-secret')
            self.assertTrue(self.client.get('/api/v71/connections').json()['fanart_key_set'])
            self.post('/v71/connections',{'fanart_key':''});self.assertEqual(v71.fanart_key(),'fan-secret')
            self.post('/v71/connections',{'remove_fanart_key':True});self.assertEqual(v71.fanart_key(),'')
            self.assertEqual(self.post('/v71/connections',{'invented_key':'bad'}).status_code,400)
            self.assertNotIn('sl-secret',self.client.get('/api/v7/config-export').text)
            self.login('listener')
            for path in ('connections','diagnostics','tag-activity','health','backups','dismissed'):
                self.assertEqual(self.client.get('/api/v71/'+path).status_code,403,path)
            for path in ('connections','dismiss','wanted/bulk','health/test'):
                self.assertEqual(self.post('/v71/'+path,{}).status_code,403,path)

    def test_dismissal_and_manual_artist_lock(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';p=self.fake_file(root,'A','Album','Track.mp3');rel=p.relative_to(root).as_posix()
        with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root)}),patch.object(v,'current_info',side_effect=self.info):
            v.scan_library();r=self.client.get('/api/v7/issues?kind=missed%20singles').json()['rows'][0]
            self.assertEqual(self.post('/v71/dismiss',{'id':r['id']}).status_code,200)
            v.scan_library()
            self.assertEqual(self.client.get('/api/v7/issues?kind=missed%20singles').json()['total'],0)
            self.assertEqual(self.post('/v71/dismiss',{'id':r['id'],'restore':True}).status_code,200)
            self.assertEqual(self.client.get('/api/v7/issues?kind=missed%20singles').json()['total'],1)
            info=self.info(p);info['values']['artist']=['Custom'];info['tags']['artist']='Custom'
            changes,_=v.plan_for(rel,info,v.settings(),manual_locks={rel:{'artist':'Custom'}})
            self.assertEqual(changes['artist'],'A')
            self.assertEqual(self.post('/v7/preview',{'path':rel,'signature':v.signature(p),'changes':{'genre':'Not approved'}}).status_code,400)

    def test_wanted_skips_stale_evidence_and_advances(self):
        self.setup_portal()
        from datetime import datetime
        import v6
        s=v6.settings();s['auto_pause_albums']=True;s['protect_imports']=False
        v6.put('v6_settings',1,s)
        stamp=datetime.fromtimestamp(time.time()-200).isoformat()
        rows=[{'id':i,'artist_id':i,'artist':'Artist '+str(i),'title':'Release '+str(i),'state':'repeated failures','attempts':5,'last_failed':stamp,'release_date':None} for i in range(1,10)]
        data={'rows':rows,'paused':[],'complete':True,'attempts_available':True}
        for i in range(1,6):v.put('v7_runtime','cooldown:'+str(i),{'evidence':[5,stamp]})
        with patch.object(v6,'pause_album') as pause:
            d=v71.auto_pause_cycle(m.config(),data)
            self.assertEqual(d['eligible'],4)
            self.assertEqual([x.args[1] for x in pause.call_args_list],[6,7,8,9])
            self.assertEqual(v71.auto_pause_cycle(m.config(),data)['eligible'],0)
        data['rows'][0]['last_failed']='not a timestamp';self.assertFalse(v71.wanted_candidates(data)[0]['eligible'])

    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg needed')
    def test_manual_artist_and_learn_genre(self):
        self.setup_portal();root=Path(self.tmp.name)/'music'
        p=root/'Folder Artist'/'Album'/'Track.flac';p.parent.mkdir(parents=True)
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t','1','-metadata','title=Track','-metadata','artist=Wrong','-metadata','album=Album','-metadata','genre=Unusual style','-y',str(p)],check=True)
        os.utime(p,(time.time()-1800,)*2);rel=p.relative_to(root).as_posix()
        with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root),'MUSIC_LIBRARY_WRITE_ENABLED':'true'}),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}),patch.object(v,'rescan',return_value=True):
            f=self.client.get('/api/v7/file',params={'path':rel}).json()
            plan=self.post('/v7/preview',{'path':rel,'signature':f['signature'],'changes':{'genre':'Emo','artist':'Correct Artist'},'learn_genre':True})
            self.assertEqual(plan.status_code,200,plan.text)
            r=self.post('/v7/repair',{'items':[plan.json()],'confirm':True});self.assertEqual(r.status_code,200,r.text)
            v.process_job();job=v.obj('v7_jobs',r.json()['id']);self.assertEqual(job['status'],'complete',job)
            self.assertEqual(v.safe_audio_info(p)['tags']['artist'],'Correct Artist')
            self.assertEqual(v.settings()['mappings']['unusual style'],'Emo')
            self.assertEqual(v.obj('v7_manual',rel)['artist'],'Correct Artist')
            self.assertEqual(v.plan_for(rel,v.safe_audio_info(p),v.settings())[0]['artist'],'Folder Artist')
