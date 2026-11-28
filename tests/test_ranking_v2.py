import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import clipper as c

class RankingTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.db=c.db_open(Path(self.temp.name)/'test.db')
        self.at=datetime(2030,1,1,12,tzinfo=timezone.utc)
    def tearDown(self):
        self.db.close(); self.temp.cleanup()
    def add(self,id,views=500,streamer='test',category='irl',title='Funny moment',age=2,stale=0,velocity=None):
        c.upsert(self.db,dict(id=id,streamer=streamer,category=category,title=title,source_url='https://example.com/'+id,created_at=c.stamp(self.at-timedelta(hours=age)),duration=35,views=views),self.at-timedelta(hours=stale))
        self.db.execute('UPDATE clips SET velocity=? WHERE id=?',(velocity,id))
        return c.get_clip(self.db,id)
    def test_score_bounds_and_popularity(self):
        low=self.add('low',views=10,velocity=1); high=self.add('high',views=2000000,velocity=10000)
        self.assertGreater(c.score(high,self.at),c.score(low,self.at))
        self.assertTrue(0<=c.score(high,self.at)<=100)
    def test_low_views_requires_measured_breakout(self):
        self.add('estimated',views=40,age=.1); self.add('slow',views=53,velocity=10); self.add('fast',views=53,velocity=75)
        self.add('oldfast',views=53,age=7,velocity=75)
        self.assertEqual([r['id'] for r in c.shortlist(self.db,at=self.at)],['fast'])
    def test_flag_titles(self):
        for id,title in [('objection','Sodapoppin ANNOUNCES his dislike of clippping culture'),('nudity','naked'),('sexual','boobies')]:
            self.assertTrue(c.review_flags(self.add(id,title=title)))
        self.assertEqual(c.shortlist(self.db,at=self.at),[])
    def test_stale_and_old(self):
        self.add('stale',stale=4); self.add('old',age=49); self.add('fresh')
        self.assertEqual([r['id'] for r in c.shortlist(self.db,at=self.at)],['fresh'])
    def test_diversity_and_balance(self):
        for i in range(6): self.add('dominant'+str(i),views=10000,streamer='dominant')
        for i in range(3): self.add('irl'+str(i),streamer='irl'+str(i))
        for i in range(4): self.add('game'+str(i),streamer='game'+str(i),category='gaming')
        rows=c.shortlist(self.db,5,self.at)
        self.assertEqual(len(rows),5)
        self.assertEqual(sum(r['category']=='irl' for r in rows),3)
        self.assertLessEqual(sum(r['streamer']=='dominant' for r in rows),2)
    def test_synthetic_never_ranked(self):
        self.add('synthetic'); self.db.execute("UPDATE clips SET synthetic=1 WHERE id='synthetic'")
        self.assertEqual(c.ranked(self.db,at=self.at),[])

if __name__=='__main__': unittest.main()
