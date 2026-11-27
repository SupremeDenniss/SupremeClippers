import unittest
from datetime import datetime, timedelta, timezone, date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import clipper as c

class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory(); self.root=Path(self.temp.name); self.db=c.db_open(self.root/'db.sqlite'); self.at=datetime(2030,1,1,12,tzinfo=timezone.utc)
    def tearDown(self): self.db.close(); self.temp.cleanup()
    def add(self,id='one',streamer='test',category='irl',views=100,synthetic=False):
        c.upsert(self.db,dict(id=id,streamer=streamer,category=category,title='Test',source_url='https://example.com/clip',created_at=c.stamp(self.at-timedelta(hours=2)),duration=35,views=views),self.at)
        if synthetic: self.db.execute('UPDATE clips SET synthetic=1 WHERE id=?',(id,))
    def eligible(self,id):
        p=self.root/(id+'.mp4'); p.write_bytes(id.encode()); sha=c.digest(p)
        self.db.execute('UPDATE clips SET permission=?,editorial=?,output_file=?,output_sha=?,reviewed_sha=? WHERE id=?',('Test permission','Test analysis',str(p),sha,sha,id))
    def test_upsert_velocity(self):
        self.add(); row=dict(id='one',streamer='test',category='irl',title='Test',source_url='https://example.com',created_at=c.stamp(self.at),duration=35,views=160)
        c.upsert(self.db,row,self.at+timedelta(hours=2)); self.assertEqual(c.get_clip(self.db,'one')['velocity'],30)
        self.assertEqual(self.db.execute('SELECT count(*) FROM clips').fetchone()[0],1)
    def test_rank(self):
        self.add('one',views=100); self.add('two',views=500); self.assertEqual(c.ranked(self.db)[0]['id'],'two')
    def test_rights_required(self):
        self.add(); p=self.root/'source.mp4'; p.write_bytes(b'fake')
        with self.assertRaises(ValueError): c.import_media(self.db,'one',p,'','context',self.root)
        with self.assertRaises(ValueError): c.approve(self.db,'one')
    def test_hash_duplicate(self):
        self.add(); self.add('two'); p=self.root/'source.mp4'; p.write_bytes(b'fake')
        c.import_media(self.db,'one',p,'permission','context',self.root)
        with self.assertRaises(ValueError): c.import_media(self.db,'two',p,'permission','context',self.root)
    def test_queue_gate(self):
        self.add(); self.add('demo',synthetic=True); self.eligible('demo'); self.add('changed'); self.eligible('changed'); (self.root/'changed.mp4').write_bytes(b'modified')
        self.assertEqual(c.plan(self.db,c.config(),date(2030,1,1),self.at),0)
    def test_plan_idempotence_and_export(self):
        for i in range(5): self.add(str(i),streamer=str(i),category='irl' if i<3 else 'gaming'); self.eligible(str(i))
        self.assertEqual(c.plan(self.db,c.config(),date(2030,1,1),self.at),5)
        self.assertEqual(c.plan(self.db,c.config(),date(2030,1,1),self.at),0)
        with patch.object(c,'now',return_value=self.at): self.assertEqual(c.export(self.db,c.config(),self.root/'export',date(2030,1,1)),5)
        with self.assertRaises(ValueError): c.approve(self.db,'0')
    def test_record_no_duplicate(self):
        self.add(); self.eligible('one'); c.plan(self.db,c.config(),date(2030,1,1),self.at)
        c.record(self.db,'one','post1','completed','scheduled')
        with self.assertRaises(ValueError): c.record(self.db,'one','post2','completed','scheduled')
        with self.assertRaises(ValueError): c.record(self.db,'one','post1','failed','scheduled')
    def test_choose_balance(self):
        for i in range(9): self.add(str(i),streamer=str(i),category='irl' if i<6 else 'gaming')
        choices=c.choose(c.ranked(self.db),5); self.assertEqual(sum(x['category']=='irl' for x in choices),3)
    def test_srt(self): self.assertEqual(c.srt_time(61.125),'00:01:01,125')

if __name__=='__main__': unittest.main()
