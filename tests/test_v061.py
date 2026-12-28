"""Artwork and search regression tests for the 0.6.1 hotfix."""
import unittest
from unittest.mock import patch
import test_portal
import app as m
import v5 as v
MID=test_portal.MID
MID2=test_portal.MID2
PNG=b'\x89PNG\r\n\x1a\nfixture'

class V061(unittest.TestCase):
    setUp=test_portal.PortalTest.setUp
    tearDown=test_portal.PortalTest.tearDown
    post=test_portal.PortalTest.post
    setup_portal=test_portal.PortalTest.setup_portal
    login=test_portal.PortalTest.login

    def test_search_seeds_existing_photo_and_tries_remote_if_local_fails(self):
        self.setup_portal()
        a={'artistName':'Example','foreignArtistId':MID,'images':[{'coverType':'poster','url':'/MediaCover/Artists/10/poster.jpg','remoteUrl':'http://assets.fanart.tv/fanart/music/test.jpg'}]}
        orig=self.fake.lid
        def lid(cfg,path,method='GET',params=None,data=None):
            if path=='artist/lookup':return [a]
            return orig(cfg,path,method,params,data)
        with patch.object(m,'lid',side_effect=lid):
            row=self.client.get('/api/search?q=Example').json()[0]
            self.assertEqual(row['initial_artwork'],'/api/v5/photo/'+MID)
            profile=self.post('/v5/metadata',{'mbids':[MID]}).json()['artists'][0]
            self.assertTrue(profile['pending']);self.assertEqual(profile['image'],'/api/v5/photo/'+MID)
            self.assertNotIn('lidarr_photos',profile)
            with patch.object(v,'image_bytes',side_effect=[None,(PNG,'image/png')]) as image:
                r=self.client.get('/api/v5/photo/'+MID)
                self.assertEqual(r.status_code,200);self.assertEqual(r.content,PNG)
                self.assertIn('/MediaCover/Artists/10/poster.jpg',image.call_args_list[0].args[0])
                self.assertEqual(image.call_args_list[1].args[0],'https://assets.fanart.tv/fanart/music/test.jpg')
            self.post('/v5/preferences',{'images':'abstract'})
            self.assertIsNone(self.post('/v5/metadata',{'mbids':[MID]}).json()['artists'][0]['image'])

    def test_release_cover_exact_id_cached_and_explicit_override_respected(self):
        self.setup_portal()
        with patch.object(m,'public_metadata',return_value={'release-groups':[{'id':MID2,'primary-type':'Album'}]}) as meta,patch.object(v,'caa_bytes',return_value=(PNG,'image/png')) as cover:
            path='/api/v061/album-art/'+MID
            self.assertEqual(self.client.get(path).content,PNG)
            self.assertEqual(meta.call_args.args[2]['artist'],MID)
            self.assertEqual(cover.call_args.args[0],'https://coverartarchive.org/release-group/'+MID2+'/front-250')
            self.assertEqual(self.client.get(path).content,PNG)
            self.assertEqual(cover.call_count,1)
            self.post('/v5/override/'+MID,{'bio':'Custom text only'})
            self.assertEqual(self.client.get(path).status_code,200)
            self.post('/v5/override/'+MID,{'photo':''})
            self.assertEqual(self.client.get(path).status_code,404)

    def test_nav_candidate_never_matches_ambiguous_unidentified_artist(self):
        self.setup_portal()
        row={'mbid':MID,'name':'Scott','in_lidarr':True}
        noid=[{'name':'Scott','coverArt':'ar-1'}]
        with patch.object(m,'catalog',return_value=[{'artistName':'Scott','foreignArtistId':MID},{'artistName':'Scott','foreignArtistId':MID2}]):
            self.assertIsNone(v.nav_candidate(None,row,noid))
            self.assertEqual(v.nav_candidate(None,row,[{'name':'Scott','musicBrainzId':MID,'coverArt':'ar-1'}]),'/api/v5/nav-art?id=ar-1')
        with patch.object(m,'catalog',return_value=[{'artistName':'Scott','foreignArtistId':MID}]):
            self.assertEqual(v.nav_candidate(None,row,noid),'/api/v5/nav-art?id=ar-1')

    def test_exact_search_and_musicbrainz_url_keep_distinct_ids(self):
        self.setup_portal()
        a={'artistName':'Scott','foreignArtistId':MID};b={'artistName':'Mike Scott','foreignArtistId':MID2}
        orig=self.fake.lid
        def lid(cfg,path,method='GET',params=None,data=None):
            if path=='artist/lookup':return [b,a,a]
            return orig(cfg,path,method,params,data)
        with patch.object(m,'lid',side_effect=lid):
            self.assertEqual([r['mbid'] for r in self.client.get('/api/search?q=Scott').json()],[MID,MID2])
            result=self.client.get('/api/search',params={'q':'https://musicbrainz.org/artist/'+MID2}).json()
            self.assertEqual([r['mbid'] for r in result],[MID2])

    def test_artist_public_url_rejects_arbitrary_hosts(self):
        self.assertEqual(v.photo_url('http://assets.fanart.tv/music/a.jpg'),'https://assets.fanart.tv/music/a.jpg')
        self.assertEqual(v.photo_url('https://127.0.0.1/image.png'),'')
        self.assertEqual(v.photo_url('https://assets.fanart.tv@evil.example/image.png'),'')
        with patch.object(v.requests,'Session') as session:
            self.assertIsNone(v.caa_bytes('https://evil.example/image.png'))
            session.return_value.__enter__.return_value.get.assert_not_called()
