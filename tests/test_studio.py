import tempfile, unittest, json
from pathlib import Path
from datetime import timedelta
from unittest.mock import patch
import clipper as c
import studio as s

class StudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name); self.db=c.db_open(self.root/'db.sqlite'); self.cfg=c.config()
        self.cid='twitch:example'; c.upsert(self.db,dict(id=self.cid,streamer='example',category='irl',title='<script>bad</script>',source_url='https://www.twitch.tv/example/clip/example',created_at=c.stamp(c.now()),duration=30,views=1000)); self.db.commit()
    def tearDown(self): self.db.close(); self.tmp.cleanup()
    def test_page_escapes_title(self):
        page=s.page(self.db,self.cfg,self.cid); self.assertIn('&lt;script&gt;bad&lt;/script&gt;',page); self.assertNotIn('<script>bad</script>',page)
    def test_requires_review(self):
        with self.assertRaises(ValueError): s.dispatch(self.db,self.cfg,{'action':'approve','id':self.cid})
    def test_acquisition_requires_credentials(self):
        with patch.dict('os.environ',{},clear=True),patch.object(c,'env_load'):
            with self.assertRaisesRegex(ValueError,'editor token'): s.acquire(self.db,self.cid,'written permission','commentary',self.root)
    def test_three_platform_export(self):
        media=self.root/'source.mp4'; media.write_bytes(b'fixture'); c.import_media(self.db,self.cid,media,'permission','analysis',self.root)
        self.db.execute('UPDATE clips SET output_file=?, output_sha=? WHERE id=?',(str(media),c.digest(media),self.cid)); c.approve(self.db,self.cid)
        day=c.now().astimezone(c.ZoneInfo(self.cfg['timezone'])).date()+timedelta(days=1)
        self.assertEqual(c.plan(self.db,self.cfg,day),1); self.assertEqual(c.export(self.db,self.cfg,self.root/'out',day),1)
        entry=json.loads((self.root/'out'/'manifest.json').read_text())['entries'][0]; self.assertIn('instagram',entry); self.assertIsNone(entry['tiktok']['music_usage_confirmed'])
        c.record(self.db,self.cid,'post','scheduled','scheduled',instagram='completed',ilink='https://example.com/reel')
        c.record(self.db,self.cid,'post','completed','completed'); row=self.db.execute('SELECT * FROM queue').fetchone(); self.assertEqual(row['instagram_status'],'completed')
        with self.assertRaises(ValueError): c.record(self.db,self.cid,'post','completed','completed',instagram='failed')
    def test_manual_register(self):
        f={'action':'add','title':'Test','streamer':'Creator','url':'https://example.com/video','duration':'65','category':'gaming'}; s.dispatch(self.db,self.cfg,f); self.assertTrue(f['id'].startswith('manual:')); self.assertEqual(c.get_clip(self.db,f['id'])['title'],'Test')
