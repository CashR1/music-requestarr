import os, time, shutil, subprocess, unittest
from pathlib import Path
from unittest.mock import patch
from mutagen.flac import FLAC
import test_v072
import app as m
import v7 as v
import v74

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg required')
class GenreWorkspaceTest(unittest.TestCase):
    setUp=test_v072.InlineFixTest.setUp
    tearDown=test_v072.InlineFixTest.tearDown
    post=test_v072.InlineFixTest.post
    setup_portal=test_v072.InlineFixTest.setup_portal
    login=test_v072.InlineFixTest.login
    env=test_v072.InlineFixTest.env

    def create(self,name,values):
        p=self.root/'A'/'Album'/(name+'.flac')
        p.parent.mkdir(parents=True,exist_ok=True)
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t','0.1','-metadata','artist=A','-metadata','title='+name,'-y',str(p)],check=True)
        f=FLAC(p)
        if values:f['genre']=values
        f.save();os.utime(p,(time.time()-1800,)*2)
        return p

    def report(self,kind):
        d=self.client.get('/api/v74/genre-report',params={'kind':kind})
        self.assertEqual(d.status_code,200,d.text);return d.json()

    def plan(self,row,target='',approve=False):
        res=self.post('/v74/genre-plan',{'group':row['id'],'genre':target,'approve':approve})
        self.assertEqual(res.status_code,200,res.text);return res.json()

    def apply(self,plan):
        r=self.post('/v72/apply',{'id':plan['id'],'confirm':True})
        self.assertEqual(r.status_code,200,r.text);self.assertTrue(v.process_job())
        return v.obj('v7_jobs',r.json()['id'])

    def test_groups_exact_counts_and_actual_multi_tag_repair(self):
        self.setup_portal();self.root=Path(self.tmp.name)/'music'
        a=self.create('Approved',['Rock']);b=self.create('Repeated',['Rock','Rock']);c=self.create('Mixed',['Alternative Rock','Rock']);d=self.create('Mapped',['Midwest Emo']);e=self.create('Unknown',['Unheard Genre']);self.create('Blank',[])
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library()
            report=self.report('multiple')
            self.assertEqual(report['counts'],{'approved':1,'multiple':2,'consolidation':1,'unmapped':1,'missing':1})
            self.assertEqual(report['distribution'],{'Rock':1})
            self.assertEqual([x['genre'] for x in self.report('unmapped')['rows']],['Unheard Genre'])
            row=next(x for x in report['rows'] if x['values']==['Rock','Rock'])
            p=self.plan(row,'Rock');self.assertEqual(p['eligible'],1);self.assertIsNone(p['genre_rule']);self.assertEqual(self.apply(p)['status'],'complete')
            self.assertEqual(FLAC(b)['genre'],['Rock']);self.assertEqual(FLAC(a)['genre'],['Rock']);self.assertEqual(FLAC(c)['genre'],['Alternative Rock','Rock'])
            self.assertEqual(self.report('approved')['distribution']['Rock'],2)
            self.assertEqual(len(self.report('multiple')['rows']),1)
            self.assertEqual(self.post('/v7/settings',{'missing_genre':False}).status_code,200)
            self.assertEqual(self.report('missing')['rows'],[])
            self.assertTrue(any(x['kind']=='repair' for x in self.client.get('/api/v74/events').json()['rows']))

    def test_map_confirm_and_approve_no_file_edits(self):
        self.setup_portal();self.root=Path(self.tmp.name)/'music';a=self.create('Unknown',['Unheard Genre']);b=self.create('Other',['New Style'])
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library();rows={x['genre']:x for x in self.report('unmapped')['rows']}
            p=self.plan(rows['Unheard Genre'],'Emo')
            self.assertNotIn('unheard genre',v.settings()['mappings']);self.assertEqual(self.apply(p)['status'],'complete')
            self.assertEqual(FLAC(a)['genre'],['Emo']);self.assertEqual(v.settings()['mappings']['unheard genre'],'Emo')
            before=v.signature(b)
            p=self.plan(rows['New Style'],approve=True);self.assertEqual(p['eligible'],0);self.assertEqual(p['already_correct'],1);self.assertNotIn('New Style',v.settings()['genres'])
            self.assertEqual(self.apply(p)['status'],'complete');self.assertIn('New Style',v.settings()['genres']);self.assertEqual(v.signature(b),before)
            self.assertEqual(self.report('approved')['distribution'],{'Emo':1,'New Style':1})

    def test_stale_file_and_live_events_admin_only(self):
        self.setup_portal();self.root=Path(self.tmp.name)/'music';a=self.create('Unknown',['Midwest Emo'])
        with patch.dict(os.environ,self.env(self.root)),patch.object(m,'lid',return_value={'totalRecords':0,'records':[]}):
            v.scan_library();p=self.plan(self.report('consolidation')['rows'][0],'Emo')
            f=FLAC(a);f['genre']=['Rock'];f.save();os.utime(a,(time.time()-1700,)*2)
            self.assertEqual(self.apply(p)['status'],'failed');self.assertEqual(FLAC(a)['genre'],['Rock'])
            self.create('New',['Rock']);v.scan_library()
            rows=self.client.get('/api/v74/events').json()['rows']
            self.assertTrue(any(x['kind']=='new' and x['path'].endswith('New.flac') for x in rows))
            self.assertTrue(any(x['kind']=='changed' and x['body']['changes']['genre']['after']==['Rock'] for x in rows))
            self.login('listener')
            self.assertEqual(self.client.get('/api/v74/events').status_code,403);self.assertEqual(self.client.get('/api/v74/genre-report').status_code,403);self.assertEqual(self.post('/v74/genre-plan',{}).status_code,403)
