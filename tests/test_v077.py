"""Regression tests for actual single identities, genre clearing and metadata switches."""
import json, os, shutil, subprocess, time, unittest
from pathlib import Path
from unittest.mock import patch
from mutagen.flac import FLAC
from mutagen.id3 import ID3,TXXX
from mutagen.mp4 import MP4
import app as m
import v7 as t
import v77
import test_v074

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg required')
class SinglesAndGenres(unittest.TestCase):
    setUp=test_v074.GenreWorkspaceTest.setUp
    tearDown=test_v074.GenreWorkspaceTest.tearDown
    post=test_v074.GenreWorkspaceTest.post
    setup_portal=test_v074.GenreWorkspaceTest.setup_portal
    login=test_v074.GenreWorkspaceTest.login
    env=test_v074.GenreWorkspaceTest.env
    apply=test_v074.GenreWorkspaceTest.apply

    def start(self):
        self.setup_portal()
        self.root=Path(self.tmp.name)/'music'

    def create(self,artist,folder,name,genres=('Rock',),album='Singles',release='single',track='1',date='2020',suffix='flac',albumartist=None):
        path=self.root/artist/folder/(name+'.'+suffix);path.parent.mkdir(parents=True,exist_ok=True)
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t','0.12','-metadata','artist='+artist,'-metadata','album_artist='+(albumartist or artist),'-metadata','title='+name,'-metadata','album='+album,'-metadata','track='+track,'-metadata','date='+date,'-y',str(path)],check=True)
        if suffix=='flac':
            f=FLAC(path)
            if genres:f['genre']=list(genres)
            f['musicbrainz_albumid']=['release-'+name];f['musicbrainz_releasegroupid']=['group-'+name];f['musicbrainz_trackid']=['recording-'+name];f['musicbrainz_albumtype']=[release];f.save()
        elif suffix=='mp3':
            f=ID3(path);f.add(TXXX(encoding=3,desc='MusicBrainz Album Id',text=['release-'+name]));f.add(TXXX(encoding=3,desc='MusicBrainz Album Type',text=[release]));f.save(path)
        os.utime(path,(time.time()-1800,)*2)
        return path

    def request(self,endpoint,body):
        r=self.post(endpoint,body);self.assertEqual(r.status_code,200,r.text);return r.json()
    def issues(self,kind):
        return self.client.get('/api/v7/issues',params={'kind':kind}).json()['rows']

    def test_split_singles_no_move_keeps_original_release_and_track_metadata(self):
        self.start()
        a=self.create('A','Release A','One',date='2017',track='1/1')
        b=self.create('A','Release B','Two',date='2025',track='2',albumartist='Wrong')
        c=self.create('A','Singles','Three')
        d=self.create('B','Release A','Four')
        e=self.create('A','Real album','Five',album='Real album',release='album',track='1/12')
        f=self.create('A','Real EP','Six',album='Real EP',release='ep')
        originals={p:{k:list(FLAC(p).get(k,[])) for k in ['musicbrainz_albumid','musicbrainz_releasegroupid','musicbrainz_trackid','tracknumber','date']} for p in (a,b,c,d,e,f)}
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'singles_folder':False})
            t.scan_library();rows=self.issues('missed singles')
            self.assertEqual(len(rows),4);self.assertTrue(all(x['single_group'] for x in rows));self.assertTrue(all('split Singles album identity' in x['single_reason'] for x in rows))
            p=self.request('/v72/plan',{'all':True,'kind':'missed singles','operation':'singles_tags','move_singles':False,'fast':True})
            self.assertEqual(p['eligible'],4);self.assertEqual(p['moves'],0)
            job=self.apply(p);self.assertEqual(job['status'],'complete',job)
            for path in (a,b,c,d):
                self.assertTrue(path.exists())
                self.assertEqual(FLAC(path)['requestarr_albumid'],[v77.group_id(path.relative_to(self.root).parts[0])])
                self.assertEqual(FLAC(path)['albumartist'],[path.relative_to(self.root).parts[0]])
            for path,old in originals.items():
                self.assertEqual({k:list(FLAC(path).get(k,[])) for k in old},old)
            for path in (e,f):self.assertNotIn('requestarr_albumid',FLAC(path))
            t.scan_library();self.assertEqual(self.issues('missed singles'),[])
            # Idempotent, old cached index upgrades on preview and normal albums stay untouched.
            t.scan_library();self.assertEqual(t.state()['changed'],0)
            # Explicitly undo album membership in editor also removes the private grouping tag.
            plan=self.request('/v76/editor-plan',{'files':[{'path':a.relative_to(self.root).as_posix(),'signature':t.signature(a)}],'changes':{'album':'Original release'}})
            self.assertEqual(self.apply(plan)['status'],'complete');self.assertNotIn('requestarr_albumid',FLAC(a))

    def test_mp3_and_m4a_custom_identity_and_new_file_automation(self):
        self.start()
        a=self.create('A','MP3','One',suffix='mp3')
        b=self.create('A','M4A','Two',suffix='m4a')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'auto_apply':True,'singles_folder':True,'auto_single_move':False})
            t.scan_library(apply=True,only='singles')
            self.assertTrue(a.exists() and b.exists())
            self.assertEqual(ID3(a)['TXXX:REQUESTARR_ALBUMID'].text,[v77.group_id('A')])
            self.assertEqual(ID3(a)['TXXX:MusicBrainz Album Id'].text,['release-One'])
            self.assertEqual(MP4(b)['----:com.apple.iTunes:REQUESTARR_ALBUMID'][0].decode(),v77.group_id('A'))
            c=self.create('A','Later','Three',album='Original single')
            t.scan_library(apply=True,new_only=True,only='singles')
            self.assertEqual(FLAC(c)['album'],['Singles'])
            self.assertEqual(FLAC(c)['requestarr_albumid'],[v77.group_id('A')])
            self.assertTrue(c.exists())

    def test_genre_resolution_clear_and_manual_reassign(self):
        self.start()
        for i in range(4):self.create('A','Album 1' if i<2 else 'Album 2',str(i),('Emo',),album='Existing album',release='album')
        a=self.create('A','Other','Mixed',('Emo','Hip-Hop'))
        b=self.create('A','Other','Unknown',('Unheard style','Unknown style'))
        c=self.create('B','Release','Unknown',('Emo','Hip-Hop'))
        d=self.create('C','Release','No guess',('Unheard style',))
        lock=self.create('D','Release','Locked',('Emo','Hip-Hop'))
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            t.put('v7_manual',lock.relative_to(self.root).as_posix(),{'genre':'Emo'})
            self.request('/v7/settings',{'auto_apply':True,'singles':False})
            t.scan_library()
            report=self.client.get('/api/v76/genre-report?kind=all').json()
            self.assertEqual(report['resolve_tracks'],2);self.assertEqual(report['strip_tracks'],2)
            job=self.request('/v76/genre-batch',{'mode':'resolve'})
            self.assertEqual(job['summary']['cleared_genres'],2)
            t.process_job();self.assertEqual(t.obj('v7_jobs',job['job']['id'])['status'],'complete')
            self.assertEqual(FLAC(a)['genre'],['Emo']);self.assertEqual(FLAC(b)['genre'],['Emo'])
            self.assertNotIn('genre',FLAC(c));self.assertNotIn('genre',FLAC(d))
            self.assertEqual(FLAC(lock)['genre'],['Emo','Hip-Hop'])
            t.scan_library();rows=self.issues('missing genres');self.assertEqual(len(rows),2)
            p=self.request('/v72/plan',{'all':True,'kind':'missing genres','genre':'Rock','operation':'genre'})
            self.assertEqual(self.apply(p)['status'],'complete');self.assertEqual(FLAC(c)['genre'],['Rock'])
            self.assertEqual(FLAC(d)['genre'],['Rock'])

    def test_automatic_clear_updates_missing_issue_and_respects_switches(self):
        self.start();a=self.create('A','Release','One',('Emo','Hip-Hop'))
        b=self.create('B','Release','Two',('Unheard',))
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'auto_apply':True,'singles':False,'genre_strip_unresolved':False})
            t.scan_library(apply=True,only='genre');self.assertIn('genre',FLAC(a))
            self.request('/v7/settings',{'genre_strip_unresolved':True})
            t.scan_library(apply=True,only='genre');self.assertNotIn('genre',FLAC(a));self.assertNotIn('genre',FLAC(b))
            self.assertEqual(len(self.issues('missing genres')),2)
            a_log=[x for x in self.client.get('/api/v74/events').json()['rows'] if x['kind']=='repair' and x['path'].endswith('/One.flac')][-1]
            self.assertEqual(a_log['body']['changes']['genre']['after'],[])
            self.request('/v7/settings',{'missing_genre':False})
            self.assertEqual(self.issues('missing genres'),[])

    def test_metadata_switches_and_aliases(self):
        self.start();a=self.create('A','One','One');b=self.create('B','Two','Two')
        f=FLAC(a);del f['title'];f.save();os.utime(a,(time.time()-1800,)*2)
        f=FLAC(b);f['album artist']=['Wrong'];f['album_artist']=['Wrong'];f['musicbrainz_artistid']=['art'];f['musicbrainz_albumartistid']=['alb'];f.save();os.utime(b,(time.time()-1800,)*2)
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'singles':False})
            t.scan_library();rows=self.issues('metadata');self.assertEqual(len(rows),1)
            self.assertEqual(set(rows[0]['remove']),{'album artist','album_artist','musicbrainz_artistid','musicbrainz_albumartistid'})
            self.request('/v7/settings',{'missing_title':True});t.scan_library()
            self.assertEqual(len(self.issues('metadata')),2)
            self.request('/v7/settings',{'missing_title':False})
            self.assertEqual(len(self.issues('metadata')),1)
            self.request('/v7/settings',{'extra_fields':False,'remove_mbid':False})
            self.assertEqual(len(self.issues('metadata')),0)
            self.request('/v7/settings',{'extra_fields':True,'remove_mbid':True})
            t.scan_library()
            p=self.request('/v72/plan',{'all':True,'kind':'metadata','operation':'metadata_normalize'})
            self.assertEqual(self.apply(p)['status'],'complete')
            for key in ('album artist','album_artist','musicbrainz_artistid','musicbrainz_albumartistid'):self.assertNotIn(key,FLAC(b))
            self.assertEqual(FLAC(b)['musicbrainz_albumid'],['release-Two'])
            self.assertNotIn('title',FLAC(a))
            self.login('listener')
            self.assertEqual(self.post('/v76/genre-batch',{'mode':'resolve'}).status_code,403)
