"""V0.9 library graph, listening correctness, isolation and plugin contract."""
import copy, json, unittest
from unittest.mock import patch
import app as m
import v9
import v8
import test_portal

class V090(unittest.TestCase):
    setUp=test_portal.PortalTest.setUp
    tearDown=test_portal.PortalTest.tearDown
    setup_portal=test_portal.PortalTest.setup_portal
    login=test_portal.PortalTest.login
    post=test_portal.PortalTest.post
    def setup_fake(self):
        self.setup_portal()
        self.a={'id':'b1','name':'Record','artist':'Example Artist','artistId':'a1','genre':'Rock','songCount':3,
                'song':[{'id':'s1','title':'One','playCount':8,'genre':'Rock','played':'2026-12-01T00:00:00Z'},{'id':'s2','title':'Two','playCount':0,'genre':'Rock'},{'id':'s3','title':'Three'}]}
        self.calls=[]
    def nav(self,req,path,params=None):
        self.calls.append((m.who(req)['name'],path,params))
        if path=='getAlbum':return {'album':copy.deepcopy(self.a)} if params['id']=='b1' else {}
        if path=='getArtist':return {'artist':{'id':'a1','name':'Example Artist','album':[self.a]}}
        if path=='getArtistInfo2':return {'artistInfo2':{'biography':'Example biography','similarArtist':[]}}
        if path=='getAlbumList2':return {'albumList2':{'album':[self.a]}} if params.get('offset',0)==0 else {'albumList2':{}}
        if path=='getOpenSubsonicExtensions':return {'openSubsonicExtensions':[{'name':'sonicSimilarity','versions':[1]}]}
        if path=='getSong':return {'song':dict(self.a['song'][0],albumId='b1',artist='Example Artist')}
        if path=='getSonicSimilarTracks':return {'sonicMatch':[{'entry':{'id':'s2','title':'Two','albumId':'b1','artist':'Example Artist'},'similarity':.92}]}
        if path=='createPlaylist':return {'playlist':{'id':'p1'}}
        if path=='search3':return {'searchResult3':{'song':[dict(self.a['song'][0],albumId='b1')]}}
        raise AssertionError(path)
    def get(self,path):
        r=self.client.get('/api/v9/'+path);self.assertEqual(r.status_code,200,r.text);return r.json()
    def send(self,path,data):
        r=self.post('/v9/'+path,data);self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_listening_baseline_deltas_unknown_and_reset(self):
        self.setup_fake()
        with patch.object(m,'nav_user_call',side_effect=self.nav):
            a=self.get('album?id=b1')['album'];self.assertEqual((a['listened'],a['known'],a['song_count'],a['complete']),(1,2,3,False))
            self.assertEqual(self.get('insights')['heatmap'],{})
            self.a['song'][0]['playCount']=10;self.a['song'][1]['playCount']=1;self.get('album?id=b1')
            x=self.get('insights');self.assertEqual(sum(x['heatmap'].values()),3);self.assertEqual(x['listened'],2);self.assertEqual(x['months'][0]['songs'],2)
            self.get('album?id=b1');self.assertEqual(sum(self.get('insights')['heatmap'].values()),3)
            self.a['song'][0].pop('playCount');self.get('album?id=b1')
            self.a['song'][0]['playCount']=11;self.get('album?id=b1');self.assertEqual(sum(self.get('insights')['heatmap'].values()),4)
            self.a['song'][0]['playCount']=1;self.get('album?id=b1');self.assertEqual(sum(self.get('insights')['heatmap'].values()),4)
            self.a['song'][2]['playCount']=1;self.get('album?id=b1')
            self.assertEqual(self.get('artist?id=a1')['coverage']['complete'],1)
            self.assertEqual(sum(self.get('insights')['heatmap'].values()),4)
    def test_private_reviews_and_recommendations(self):
        self.setup_fake()
        with patch.object(m,'nav_user_call',side_effect=self.nav):
            self.get('album?id=b1');self.send('review',{'album':'b1','rating':4,'review':'Private'})
            self.login('listener');self.assertEqual(self.get('insights')['tracked'],0);self.assertEqual(self.get('insights')['reviews'],[])
            self.assertEqual(self.post('/v9/config',{'sonic':False}).status_code,403)
            self.login('owner');self.assertEqual(self.get('insights')['reviews'][0]['rating'],4)
            self.send('recommend',{'recipient':'listener','kind':'album','id':'b1','note':'Try this record'})
            self.assertEqual(self.get('recommendations')['items'],[])
            self.login('listener');rec=self.get('recommendations')['items'][0];self.assertEqual(rec['sender'],'owner')
            self.send('recommend/dismiss',{'id':rec['id']});self.assertEqual(self.get('recommendations')['items'],[])
    def test_catalog_playlist_and_sonic(self):
        self.setup_fake()
        with patch.object(m,'nav_user_call',side_effect=self.nav):
            self.assertEqual(self.get('catalog')['albums'][0]['song_count'],3)
            self.assertEqual(self.get('search?q=one')['songs'][0]['album_id'],'b1')
            self.assertEqual(self.get('sonic?id=s1')['tracks'][0]['similarity'],.92)
            self.send('config',{'sonic':False});self.assertFalse(self.get('sonic?id=s1')['available'])
            self.get('album?id=b1')
            self.assertEqual(self.post('/v9/playlist',{'title':'Test','songs':['bad']}).status_code,400)
            self.assertTrue(self.send('playlist',{'title':'Test','songs':['s1','s2']})['created'])
            self.assertEqual(self.calls[-1][2]['songId'],['s1','s2'])
            self.assertEqual(self.get('mixes')['mixes'][-1]['songs'][0]['id'],'s2')
    def test_goals_no_credit_for_baseline_and_stable(self):
        self.setup_fake()
        with patch.object(m,'nav_user_call',side_effect=self.nav):
            d=self.get('challenges');self.assertTrue(all(g['progress']==0 for g in d['goals']))
            self.a['song'][0]['playCount']=9;self.get('album?id=b1')
            e=self.get('challenges');self.assertEqual([g['title'] for g in d['goals']],[g['title'] for g in e['goals']])
            self.assertEqual(next(g for g in e['goals'] if g['kind']=='album')['progress'],1)
            self.assertEqual(next(g for g in e['goals'] if g['kind']=='artists')['progress'],1)
    def test_unauthenticated_access(self):
        for path in ['catalog','album?id=b1','insights','challenges','friends','recommendations','sonic?id=s1','search?q=one']:
            self.assertIn(self.client.get('/api/v9/'+path).status_code,[401,403])
    def test_verified_wikipedia_lead_image_fallback(self):
        import v5
        self.setup_portal()
        mid=test_portal.MID
        def public(provider,path,params,body=None):
            if provider=='mb':return {'id':mid,'name':'Example Artist','relations':[{'url':{'resource':'https://en.wikipedia.org/wiki/Example_Artist'}}]}
            if provider=='wiki' and params['prop']=='extracts':return {'query':{'pages':{'1':{'title':'Example Artist','extract':'Artist biography'}}}}
            if provider=='wiki' and params['prop']=='pageimages':
                self.assertEqual(params['pilicense'],'free')
                return {'query':{'pages':{'1':{'pageimage':'Artist.jpg'}}}}
            if provider=='commons':return {'query':{'pages':{'1':{'imageinfo':[{'thumburl':'https://upload.wikimedia.org/example.jpg','extmetadata':{'LicenseShortName':{'value':'CC BY-SA 4.0'},'Artist':{'value':'Photographer'}}}]}}}}
            raise AssertionError((provider,params))
        with patch.object(m,'public_metadata',side_effect=public):
            v5.enrich(mid)
        d=v5.public_profile(mid);self.assertEqual(d['photo_license'],'CC BY-SA 4.0');self.assertEqual(d['bio'],'Artist biography')
    def test_taste_requires_mutual_opt_in(self):
        self.setup_fake()
        with patch.object(m,'nav_user_call',side_effect=self.nav):
            self.get('album?id=b1')
            self.login('listener');self.get('album?id=b1')
            self.assertEqual(self.get('compatibility')['matches'],[])
            self.post('/v5/preferences',{'showcase':True,'share_taste':True})
            self.login('owner')
            self.assertEqual(self.get('compatibility')['matches'],[])
            self.post('/v5/preferences',{'showcase':True,'share_taste':True})
            matches=self.get('compatibility')['matches']
            self.assertEqual(matches[0]['name'],'listener');self.assertEqual(matches[0]['overlap'],100)
            self.assertNotIn('tracks',matches[0])
