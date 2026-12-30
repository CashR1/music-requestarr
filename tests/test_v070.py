import base64, io, json, os, shutil, subprocess, time, unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageDraw
import app as m
import v7 as v
import art7 as art
from test_portal import PortalTest,MID,MID2

class V070(unittest.TestCase):
    setUp=PortalTest.setUp
    tearDown=PortalTest.tearDown
    post=PortalTest.post
    setup_portal=PortalTest.setup_portal
    login=PortalTest.login
    def test_admin_and_community_defaults(self):
        self.setup_portal();self.login('listener')
        self.assertTrue(self.client.get('/api/community/leaderboard').json()['opted_in'])
        self.assertTrue(self.client.get('/api/v4/stats').json()['opted_in'])
        self.assertTrue(self.client.get('/api/v5/preferences').json()['showcase'])
        self.assertFalse(self.client.get('/api/v5/preferences').json()['share_taste'])
        for path in ('settings','status','issues','files','jobs','repairs','artwork','config-export'):
            self.assertEqual(self.client.get('/api/v7/'+path).status_code,403,path)
        for path in ('settings','scan','preview','repair','undo','quarantine','artwork/retry','artwork/upload','jobs/cancel','config-import','rescan'):
            self.assertEqual(self.post('/v7/'+path,{}).status_code,403,path)
        self.post('/profile/community',{'leaderboard':False});self.post('/v4/competition',{'enabled':False});self.post('/v5/preferences',{'showcase':False})
        m.init();self.login('listener')
        self.assertFalse(self.client.get('/api/community/leaderboard').json()['opted_in'])
        self.assertFalse(self.client.get('/api/v4/stats').json()['opted_in'])
        self.assertFalse(self.client.get('/api/v5/preferences').json()['showcase'])
    def test_settings_validation_and_genre_rules(self):
        self.setup_portal()
        s=self.client.get('/api/v7/settings').json()
        self.assertFalse(s['auto_apply']);self.assertIn('Emo',s['genres'])
        self.assertEqual(v.canonical_genre(['Midwest Emo'],s),'Emo')
        self.assertIsNone(v.canonical_genre(['Emo','Hip-Hop'],s))
        self.assertEqual(self.post('/v7/settings',{'genres':['Rock'],'mappings':{'noise':'Other'}}).status_code,400)
        self.assertEqual(self.post('/v7/settings',{'enabled':True,'auto_apply':True,'auto_single_move':False,'protect_imports':True}).status_code,409)
        self.assertEqual(self.post('/v7/settings',{'genres':['Rock','Emo'],'mappings':{'midwest emo':'Emo'}}).status_code,200)
        d=self.client.get('/api/v7/config-export').json()
        self.assertNotIn('test-secret',str(d));self.assertEqual(d['metadata_engine']['genres'],['Rock','Emo'])
        self.assertEqual(self.post('/v7/config-import',d|{'confirm':True}).status_code,200)
        self.assertFalse(v.settings()['enabled'])
    def fixture(self,root,folder='One Track',name='Track.flac',genre='Midwest Emo',artist='Wrong'):
        p=root/'Test Artist'/folder/name;p.parent.mkdir(parents=True,exist_ok=True)
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t','1','-metadata','title=Track','-metadata','artist='+artist,'-metadata','album='+folder,'-metadata','genre='+genre,'-metadata','releasetype=single','-y',str(p)],check=True)
        os.utime(p,(time.time()-1800,)*2);return p
    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg needed for silent synthetic test files')
    def test_scan_incremental_single_repair_undo(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';p=self.fixture(root);before=p.read_bytes()
        env={'MUSIC_LIBRARY_ROOT':str(root),'MUSIC_LIBRARY_WRITE_ENABLED':'true'}
        with patch.dict(os.environ,env),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}),patch.object(v,'rescan',return_value=True):
            self.post('/v7/settings',{'backup_mode':'full'})
            r=self.post('/v7/scan',{});self.assertEqual(r.status_code,200);v.process_job()
            self.assertEqual(v.state()['files'],1);self.assertEqual(v.state()['changed'],1)
            self.assertEqual(self.client.get('/api/v7/issues?kind=missed%20singles').json()['total'],1)
            self.assertEqual(self.client.get('/api/v7/issues?kind=incorrect%20genres').json()['total'],1)
            v.scan_library();self.assertEqual(v.state()['changed'],0)
            rel=p.relative_to(root).as_posix();f=self.client.get('/api/v7/file',params={'path':rel}).json()
            preview=self.post('/v7/preview',{'path':rel,'signature':f['signature'],'changes':{'genre':'Emo'},'move':True}).json()
            self.assertEqual(preview['destination'],'Test Artist/Singles/Track.flac')
            r=self.post('/v7/repair',{'items':[preview],'confirm':True});self.assertEqual(r.status_code,200,r.text);v.process_job()
            job=v.obj('v7_jobs',r.json()['id']);self.assertEqual(job['status'],'complete',job)
            dest=root/'Test Artist'/'Singles'/'Track.flac';self.assertTrue(dest.exists());self.assertFalse(p.exists())
            self.assertEqual(v.safe_audio_info(dest)['tags']['genre'],'Emo');self.assertEqual(v.safe_audio_info(dest)['tags']['album'],'Singles');self.assertEqual(v.obj('v7_manual',preview['destination'])['genre'],'Emo')
            rid=job['results'][0]['id'];self.assertEqual(self.post('/v7/undo',{'id':rid,'confirm':True}).status_code,200);v.process_job();self.assertEqual(p.read_bytes(),before);self.assertFalse(dest.exists())
    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg needed')
    def test_auto_apply_and_import_protection(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';p=self.fixture(root)
        with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root),'MUSIC_LIBRARY_WRITE_ENABLED':'true'}),patch.object(m,'lid',return_value={'totalRecords':1,'records':[]}):
            self.assertEqual(self.post('/v7/settings',{'enabled':True,'auto_apply':True,'auto_single_move':False,'protect_imports':True}).status_code,200)
            v.scan_library(apply=True);self.assertEqual(v.safe_audio_info(p)['tags']['genre'],'Midwest Emo');self.assertGreater(v.state()['deferred'],0)
        with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root),'MUSIC_LIBRARY_WRITE_ENABLED':'true'}),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library(apply=True);info=v.safe_audio_info(p);self.assertEqual(info['tags']['genre'],'Emo');self.assertEqual(info['tags']['artist'],'Test Artist');self.assertTrue(p.exists());self.assertFalse((root/'Test Artist'/'Singles').exists())
    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg needed')
    def test_quality_duplicate_quarantine_and_undo(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';a=self.fixture(root,'Album A','Track.mp3','Rock');b=self.fixture(root,'Album B','Other.mp3','Rock');original=b.read_bytes()
        with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root),'MUSIC_LIBRARY_WRITE_ENABLED':'true'}),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}),patch.object(v,'rescan',return_value=True):
            self.post('/v7/settings',{'quality':True,'duplicates':True})
            v.scan_library();self.assertGreaterEqual(self.client.get('/api/v7/issues?kind=low%20quality').json()['total'],1);self.assertEqual(self.client.get('/api/v7/issues?kind=duplicates').json()['total'],1)
            r=self.post('/v7/quarantine',{'path':b.relative_to(root).as_posix(),'keep':a.relative_to(root).as_posix(),'signature':v.signature(b),'keep_signature':v.signature(a),'confirm':True});self.assertEqual(r.status_code,200);v.process_job();job=v.obj('v7_jobs',r.json()['id']);self.assertEqual(job['status'],'complete',job);self.assertFalse(b.exists());self.assertTrue(a.exists())
            self.post('/v7/undo',{'id':job['results'][0]['id'],'confirm':True});v.process_job();self.assertEqual(b.read_bytes(),original)
    def test_artwork_upload_cache_and_lock(self):
        self.setup_portal();im=Image.new('RGB',(120,120),'#AABBCC');ImageDraw.Draw(im).rectangle((0,0,60,120),fill='#553311');buf=io.BytesIO();im.save(buf,format='PNG')
        r=self.post('/v7/artwork/upload',{'mid':MID,'name':'Example','image':base64.b64encode(buf.getvalue()).decode()});self.assertEqual(r.status_code,200,r.text);self.assertTrue(art.entry(MID)['locked'])
        self.assertEqual(self.client.get('/api/v7/artwork/image/'+MID).headers['content-type'],'image/jpeg')
        with patch.object(art,'http',side_effect=AssertionError('locked artwork should not resolve')):art.resolve(MID,'Example')
        self.login('listener');self.assertEqual(self.client.get('/api/v7/artwork/image/'+MID).status_code,200);self.post('/v5/preferences',{'images':'abstract'});self.assertEqual(self.client.get('/api/v7/artwork/image/'+MID).status_code,404)
    def test_local_artwork_fallback(self):
        self.setup_portal();root=Path(self.tmp.name)/'library';folder=root/'Test Artist'/'Album';folder.mkdir(parents=True)
        im=Image.new('RGB',(120,120),'white');ImageDraw.Draw(im).ellipse((0,0,100,100),fill='#234567');im.save(folder/'cover.jpg')
        a={'foreignArtistId':MID,'artistName':'Test Artist','path':'/lidarr/music/Test Artist'}
        with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root)}),patch.object(m,'catalog',return_value=[a]),patch.object(art,'http',return_value=None),patch.object(m,'public_metadata',return_value={}),patch.object(art,'nav_portrait',return_value=None):
            art.resolve(MID,'Test Artist');self.assertEqual(art.entry(MID)['source'],'Local album cover');self.assertTrue(art.image_path(MID).is_file())
    def test_advanced_song_search_and_notification_optout(self):
        self.setup_portal();self.login('listener')
        with patch.object(m,'public_metadata',return_value={'recordings':[{'id':MID2,'title':'Track','artist-credit':[{'artist':{'id':MID,'name':'Artist'}}]}]}):
            d=self.client.get('/api/v7/search',params={'q':'Track','mode':'track'}).json();self.assertEqual(d['matches'][0]['mbid'],MID)
        self.post('/v7/notification-preferences',{'releases':False})
        with m.db() as c:
            m.v5.notify(c,'listener','new:one',MID,'New release');m.v5.notify(c,'listener','available:one',MID,'Imported')
        self.assertEqual(len(self.client.get('/api/v5/notifications').json()['notifications']),1)
    def test_release_cover_beyond_first_three(self):
        self.setup_portal()
        im=Image.new('RGB',(140,140),'#244577');ImageDraw.Draw(im).rectangle((30,30,90,90),fill='#eab478');buf=io.BytesIO();im.save(buf,format='PNG');raw=buf.getvalue()
        import uuid
        ids=[str(uuid.uuid4()) for _ in range(5)]
        def mb(provider,path,params,body=None):
            if path.endswith('/release-group'):return {'release-groups':[{'id':x,'title':'Album '+str(i),'primary-type':'Album'} for i,x in enumerate(ids)]}
            return {}
        with patch.object(m,'public_metadata',side_effect=mb),patch.object(m,'catalog',return_value=[]),patch.object(art,'http',return_value=None),patch.object(m.v5,'caa_bytes',side_effect=lambda url:(raw,'image/png') if ids[4] in url else None) as caa:
            art.resolve(MID,'Example');self.assertEqual(art.entry(MID)['source'],'Cover Art Archive');self.assertEqual(caa.call_count,5)
    def test_artwork_publish_does_not_overwrite(self):
        self.setup_portal();root=Path(self.tmp.name)/'library';artist=root/'Test Artist';artist.mkdir(parents=True)
        im=Image.new('RGB',(120,120),'white');ImageDraw.Draw(im).ellipse((0,0,100,100),fill='#234567');buf=io.BytesIO();im.save(buf,format='PNG');art.save(MID,'Test Artist',buf.getvalue(),'Manual upload',[],True)
        with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root),'MUSIC_LIBRARY_WRITE_ENABLED':'true'}),patch.object(m,'catalog',return_value=[{'foreignArtistId':MID,'artistName':'Test Artist','path':'/music/Test Artist'}]),patch.object(m,'lid',return_value={'totalRecords':0}):
            r=self.post('/v7/artwork/publish',{'mid':MID,'confirm':True});self.assertEqual(r.status_code,200,r.text);self.assertTrue((artist/'artist.jpg').exists());before=(artist/'artist.jpg').read_bytes()
            self.assertEqual(self.post('/v7/artwork/publish',{'mid':MID,'confirm':True}).status_code,409);self.assertEqual((artist/'artist.jpg').read_bytes(),before)
    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg needed')
    def test_exact_duplicate_compare_and_string_signature(self):
        self.setup_portal();root=Path(self.tmp.name)/'music';p=self.fixture(root);q=p.with_name('Copy.flac');shutil.copy2(p,q)
        with patch.dict(os.environ,{'MUSIC_LIBRARY_ROOT':str(root)}):
            a=p.relative_to(root).as_posix();b=q.relative_to(root).as_posix()
            f=self.client.get('/api/v7/file',params={'path':a}).json()
            self.assertTrue(all(isinstance(x,str) for x in f['signature']))
            d=self.post('/v7/duplicates/compare',{'path':a,'keep':b}).json();self.assertTrue(d['identical_file'])
