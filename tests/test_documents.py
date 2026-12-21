"""Layout, data binding and the controller boundary, independent of UI screenshots."""
from hashlib import sha256
from itertools import chain
from unittest import TestCase
from unittest.mock import patch

from ink.documents import Layout, compose_book, compose_document, measure, settings
from ink.glyphs import glyph
from ink.recipes import LIBRARY, expand, fill_forms
from ink.studio import Studio


class Documents(TestCase):
    def test_catalog(self):
        try:
            glyph('课','brush')
        except ValueError:
            self.skipTest('Install a Chinese font for the full recipe catalog.')
        for name in LIBRARY:
            with self.subTest(name=name):
                data = expand(dict(name=name))
                for i,page in enumerate(compose_book(data),1):
                    self.assertEqual(page,compose_document(data | dict(page=i)))
                    self.assertTrue(page.points)
                    self.assertTrue(all(1<=x<=data['width']-1 and 1<=y<=data['height']-1
                                        for x,y,p in page.preview()['points']))
                    self.assertEqual(page.points,tuple(chain.from_iterable(p.points for p in page.parts)))
                    for part in page.parts:
                        self.assertEqual(part.info['digest'],sha256(part.payload).hexdigest())
                        self.assertEqual(part.points[0][2],0)
                        self.assertLessEqual(len(part.points),16000)

    def test_paper_registration(self):
        for w,h,first in [(148,210,(190,200,0)), (297,210,(10,190,0))]:
            page = compose_document(dict(width=w,height=h,text='@线 10,20 110,120'))
            self.assertEqual(page.points[0],first)
            self.assertEqual(page.preview()['points'],[(10,20,0),(110,120,1)])
        grid = dict(text='山高水长',ruling='grid',pitch=10.5,cell=9.5)
        page = compose_document(grid)
        self.assertTrue(page.info['guides'])
        self.assertEqual(page.payload,compose_document(grid | dict(ruling='blank')).payload)

    def test_table_breaks_keep_header_and_rows(self):
        text = '|山|高|\n'+'|水|长|\n'*7
        options = dict(height=70,top=10,bottom=10,pitch=12,ruling='blank',text=text)
        pages = Layout(settings(options)).paginate()
        self.assertEqual([p.rows for p in pages],[4,4,2])
        for page in pages:
            self.assertEqual([r[0] for r in page.runs[:2]],['山','高'])
        printed = Layout(settings(options | dict(borders='printed'))).paginate()
        for a,b in zip(pages,printed):
            self.assertEqual(a.routes,b.guides)
            self.assertFalse(b.routes)
            self.assertEqual(a.runs,b.runs)
        for p in Layout(settings(options | dict(borders='three'))).paginate():
            self.assertEqual(len(p.routes),3)
            self.assertTrue(all(y==v for (_,y),(_,v) in p.routes))

    def test_merged_cells_cut_only_internal_edges(self):
        text = '@列宽 30 40 50\n|A|B|C|\n|@并2x2:1|2|3|\n|4|5|6|'
        sheet, = Layout(settings(dict(text=text))).paginate()
        self.assertEqual([v[0] for v in sheet.runs],['A','B','C','1 2 4 5','3','6'])
        label,x,y,unit,*_ = sheet.runs[3]
        self.assertAlmostEqual(x+measure(label,unit)/2,50)
        self.assertEqual(y,45)
        self.assertEqual([p for p in sheet.routes if p[0][1]==p[1][1]==45],[((85,45),(135,45))])
        self.assertEqual([p for p in sheet.routes if p[0][0]==p[1][0]==45],[((45,21),(45,33))])
        printed, = Layout(settings(dict(text=text,borders='printed'))).paginate()
        self.assertEqual(printed.guides,sheet.routes)
        self.assertFalse(printed.routes)
        for bad in ('|A|@并1x2:B|','|@并2x1:A|B|','|@并1x2:A|@并1x1:B|'):
            with self.assertRaisesRegex(ValueError,'合并'):
                compose_document(dict(text=bad))

    def test_merged_groups_repeat_header_and_move_together(self):
        data = dict(height=70,top=10,bottom=10,pitch=12,
                    text='|@并2x1:H|A|\n||B|\n|1|2|\n|@并2x1:3|4|\n|5|6|')
        pages = Layout(settings(data)).paginate()
        self.assertEqual([p.rows for p in pages],[3,4])
        self.assertEqual([[r[0] for r in p.runs] for p in pages],
                         [['H','A','B','1','2'],['H','A','B','3 5','4','6']])
        with self.assertRaisesRegex(ValueError,'放不下'):
            compose_document(data | dict(pitch=14))

    def test_recipe_table_keeps_source_values_for_chart(self):
        table = '@列宽 70 80\n|@并1x2:时间|温度|\n|0|2|\n|1|3|'
        spec = expand(dict(name='实验报告',values=['测量','读数',table,'结论']))
        self.assertIn(table,spec['text'])
        self.assertIn('@曲线 0,2 1,3',spec['text'])
        self.assertIn(table,expand(dict(name='课程表',values=['标题',table]))['text'])
        with self.assertRaisesRegex(ValueError,'两列'):
            expand(dict(name='实验报告',values=['测量','读数','|1|2|3|','结论']))

    def test_lab_values_and_spacing(self):
        spec = expand(dict(name='实验报告',values=['测量','读数','0\t-2\n1\t0\n4\t6','匀速']))
        self.assertIn('|0|-2|\n|1|0|\n|4|6|',spec['text'])
        page, = Layout(settings(spec)).paginate()
        (x,y),(a,b),(u,v) = next(path for path in page.routes if len(path)==3 and path[0][0]<path[1][0])
        self.assertAlmostEqual((a-x)/(u-x),.25)
        self.assertAlmostEqual((y-b)/(y-v),.25)
        with self.assertRaisesRegex(ValueError,'严格递增'):
            compose_document(dict(text='@曲线 0,0 0,2'))

    def test_forms_keep_artwork_and_skip_empty_slots(self):
        art = '@框 8 8 120 70'
        source = '@填空 10 10 30 12 山\n@居中 10 40 60 12 高\n'+art
        data = fill_forms(dict(text=source,records='山\t\n水\t长'))
        with self.assertRaisesRegex(ValueError,'名单第 2 条'):
            fill_forms(dict(text=source,records='山,高\n山高水长,高',paper={}))
        first,second = compose_book(data)
        self.assertEqual((first.info['chars'],second.info['chars']),(1,2))
        self.assertEqual(first.points[:5],second.points[:5])
        with self.assertRaisesRegex(ValueError,'第 2 行'):
            fill_forms(dict(text=source,records='山,高\n水'))
        with self.assertRaisesRegex(ValueError,'重叠'):
            compose_document(dict(text=source+'\n@填空 25 10 30 12 山'))
        with self.assertRaisesRegex(ValueError,'高度'):
            compose_document(dict(text='@填空 10 10 16 12 山高'))

    def test_mail_merge_does_not_interpret_names_as_instructions(self):
        data = expand(dict(name='批量信件',values=['{{姓名}}','姓名\n# 山\n---\n@线 5 8 10 10']))
        pages = Layout(settings(data)).paginate()
        self.assertEqual([p.runs[0][0] for p in pages],['# 山','---','@线 5 8 10 10'])
        self.assertFalse(any(p.routes for p in pages))

    def test_partition_has_no_lost_stroke(self):
        page = compose_document(dict(text='@线 5,10 200,10\n'*60))
        self.assertGreater(len(page.parts),1)
        self.assertFalse(page.payload)
        self.assertEqual(page.info['strokes'],60)
        self.assertEqual([(5,10,0),(200,10,1)]*60,page.preview()['points'])
        self.assertTrue(all(len(part.points)%2==0 and part.points[-1][2] for part in page.parts))

    def test_reject_invalid_sheet_or_data(self):
        for fields in (dict(width=220),dict(cell=7),dict(page=2),dict(text='山'*6001),
                       dict(text='@圆 3.99 5 4'),dict(text='山\n@线 5,10 10,10'),
                       dict(text='|山|山|\n|水|'),dict(text='山\n---\n'*64+'山')):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                compose_document(dict(text='山') | fields)

    def test_bad_last_page_submits_nothing(self):
        studio = Studio(None)
        self.addCleanup(studio.close)
        data = dict(mode='document',text='山\n---\n\U0010ffff')
        with patch.object(studio.live,'submit'), patch.object(studio.worker,'submit') as write:
            job = studio.preview(data)
            with self.assertRaisesRegex(ValueError,'排版已变动'):
                studio.book(job['id'],data | dict(text='山\n---\n水'))
            with self.assertRaisesRegex(ValueError,'第 2 页'):
                studio.book(job['id'],data)
            write.assert_not_called()
            self.assertFalse(studio.read(job['id'],'state')['submitted'])
