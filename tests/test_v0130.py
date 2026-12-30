"""V0.13 regression tests. All audio fixtures are generated silence."""
import datetime as dt,json,os,shutil,time,unittest
from pathlib import Path
from collections import Counter
from unittest.mock import patch
from mutagen.flac import FLAC
import app as m,v7 as t,v13,v13listen,v10,v12auto,release11
import test_v077,test_v0100

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg needed for synthetic fixtures')
class V0130Maintenance(unittest.TestCase):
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
    apply=test_v077.SinglesAndGenres.apply

    def test_alias_move_multiple_tracks_with_no_release_evidence(self):
        self.start()
        a=self.create('AJR','AJR - singles','One',release='')
        b=self.create('AJR','AJR - singles','Two',release='')
        album=self.create('AJR','Actual Album','Album Track',release='album',album='Actual Album')
        self.create('AJR','Singles and More','Not alias',release='',album='Singles and More')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            t.scan_library();findings=self.issues('missed singles')
            matches=[r for r in findings if r.get('single_move')]
            self.assertEqual({r['path'] for r in matches},{str(a.relative_to(self.root)),str(b.relative_to(self.root))})
            d=self.client.get('/api/v13/causes?kind=missed+singles').json()
            alias=next(g for g in d['rows'] if 'Singles alias' in g['label'])
            self.assertEqual(alias['count'],2)
            p=self.request('/v72/plan',{'all':True,'kind':'missed singles','cause':alias['id'],'operation':'singles_both','fast':True})
            self.assertEqual((p['eligible'],p['moves']),(2,2))
            self.assertEqual(self.apply(p)['status'],'complete')
            self.assertFalse(a.parent.exists())
            for src in (a,b):
                dst=self.root/'AJR'/'Singles'/src.name
                self.assertEqual(FLAC(dst)['album'],['Singles']);self.assertNotIn('requestarr_albumid',FLAC(dst));self.assertIn('musicbrainz_trackid',FLAC(dst))
            self.assertEqual(FLAC(album)['album'],['Actual Album'])
            self.assertEqual(len(self.client.get('/api/v13/history').json()['rows']),2)

    def test_alias_protect_album_conflict_and_disable(self):
        self.start();a=self.create('AJR','AJR - singles','Single',release='');b=self.create('AJR','AJR - singles','Album',release='album')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            t.scan_library();self.assertFalse(any(r.get('single_move') for r in self.issues('missed singles')))
            self.request('/v7/settings',{'singles_aliases':False});b.unlink();t.scan_library()
            self.assertFalse(any(r.get('single_move') for r in self.issues('missed singles')))
            self.assertTrue(a.exists())
            self.assertTrue(release11.singles_alias('AJR/AJR - Singles/One.flac'))
            self.assertFalse(release11.singles_alias('AJR/Singles Album/One.flac'))

    def test_category_off_filters_existing_rows_and_auto_metadata(self):
        self.start()
        p=self.create('A','Album','Track',album='Album',release='album',albumartist='Wrong')
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'auto_apply':True});t.scan_library()
            self.assertTrue(self.issues('metadata'));self.request('/v7/settings',{'metadata_checks':False})
            self.assertFalse(self.issues('metadata'))
            self.assertNotIn('metadata',self.client.get('/api/v7/status').json()['counts'])
            t.scan_library(apply=True);self.assertEqual(FLAC(p)['albumartist'],['Wrong'])
            self.request('/v7/settings',{'metadata_checks':True});t.scan_library();self.assertTrue(self.issues('metadata'))

    def test_recent_imports_and_repair_diff(self):
        self.start()
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'auto_apply':True})
            self.create('A','Record','Baseline',album='Record',release='album')
            t.scan_library()
            p=self.create('B','Record','New',genres=('Trap',),album='Record',release='album')
            t.scan_library(apply=True,new_only=True)
            self.assertEqual(FLAC(p)['genre'],['Hip-Hop'])
            r=self.client.get('/api/v13/imports').json()['rows'][0]
            self.assertEqual(r['path'],'B/Record');self.assertEqual(r['counts']['repaired'],1)
            h=self.client.get('/api/v13/history?q=B/Record').json()['rows'][0]
            self.assertEqual(h['changes']['genre'],{'before':['Trap'],'after':['Hip-Hop']})
            self.login('listener')
            for route in ('causes','imports','history','activity'):self.assertEqual(self.client.get('/api/v13/'+route).status_code,403)

    def test_learn_cleared_multiple_values_after_success(self):
        self.start();p=self.create('A','Album','Track',album='Album',release='album',genres=('Unmapped X','Unmapped Y'))
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            self.request('/v7/settings',{'auto_apply':True,'genre_from_artist':False,'genre_from_library':False})
            t.scan_library(apply=True,only='genre');self.assertNotIn('genre',FLAC(p))
            plan=self.request('/v72/plan',{'kind':'missing genres','all':True,'operation':'genre','genre':'Rock','learn_genre':True,'fast':True})
            self.assertEqual(plan['eligible'],1)
            self.assertEqual(self.apply(plan)['status'],'complete')
            self.assertEqual(FLAC(p)['genre'],['Rock'])
            self.assertEqual(t.settings()['genre_combinations'][m.v76.combo_key(['Unmapped X','Unmapped Y'])],'Rock')

    def test_fresh_import_priority(self):
        self.start()
        plans=[{'path':p,'signature':[1,2]} for p in ['A/Album/Old.flac','B/Album/Old.flac','A/Album/New.flac','A/Album/New2.flac']]
        seen=[]
        with patch.object(t,'repair',side_effect=lambda p,*a,**k:seen.append(p['path'])):
            v12auto.drain(plans,{'repaired':0},lambda:None,{}, {'repair_workers':3},priority={p['path'] for p in plans[2:]})
        self.assertEqual(seen[:2],[p['path'] for p in plans[2:]])

class V0130Listening(unittest.TestCase):
    setUp=test_v0100.V0100.setUp
    tearDown=test_v0100.V0100.tearDown
    setup_portal=test_v0100.V0100.setup_portal
    login=test_v0100.V0100.login
    post=test_v0100.V0100.post
    history=test_v0100.V0100.history
    def test_records_showcase_and_privacy(self):
        source=self.history()
        with patch.object(v10,'source_path',return_value=source):v10.history_sync()
        d=self.client.get('/api/v13/insights').json()
        self.assertEqual(d['records']['day']['value'],2);self.assertEqual(d['records']['streak'],2)
        self.assertEqual(d['evolution'][0]['genres'],{'Rock':2,'Emo':1})
        with m.db() as c:c.execute('INSERT INTO v12_awards VALUES(?,?,?,?)',('owner','tracks',2,m.now()))
        self.assertEqual(self.post('/v13/showcase',{'keys':['tracks']}).status_code,200)
        self.assertEqual(self.post('/v13/showcase',{'keys':['discographies']}).status_code,400)
        self.assertEqual(self.client.get('/api/v10/profile').json()['achievement_showcase'][0]['key'],'tracks')
        self.login('listener');self.assertEqual(self.client.get('/api/v10/profile').json()['achievement_showcase'],[])
        self.assertEqual(self.client.get('/api/v13/insights').json()['records']['day']['value'],1)
        self.assertEqual(v13listen.shared_taste((Counter(Rock=5),Counter(A=10)),(Counter(Rock=1,Pop=5),Counter(A=5,B=2))),{'genres':['Rock'],'artists':['A']})

    def test_unplayed_mixes_exclude_reported_play_counts(self):
        self.setup_portal()
        def nav(req,path,params):
            if path=='getRandomSongs':return {'randomSongs':{'song':[{'id':'heard','title':'Heard','playCount':1},{'id':'unheard','title':'Unheard','playCount':0}]}}
            raise AssertionError(path)
        with patch.object(m,'nav_user_call',side_effect=nav):
            d=self.client.get('/api/v13/mixes').json()
        self.assertEqual([s['id'] for s in d['mixes'][0]['songs']],['unheard'])
