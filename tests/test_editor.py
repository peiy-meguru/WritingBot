"""Check actual controller geometry, not just the selection rectangles."""
from unittest import TestCase

from ink.documents import compose_book, compose_document
from ink.layout import compose
from ink.studio import Studio


class EditorTests(TestCase):
    def test_reader_origin_and_four_edges_reach_the_packet(self):
        for w,h in [(297,210),(210,297),(148,210)]:
            with self.subTest(w=w,h=h):
                page = compose_document(dict(text=f'@框 0 0 {w} {h}',width=w,height=h))
                self.assertEqual(page.preview()['points'],[(0,0,0),(w,0,1),(w,h,1),(0,h,1),(0,0,1)])
                self.assertEqual(page.points[0],(h if h>w else 0,210,0))
                self.assertEqual(page.payload,compose_document(dict(text=f'@框 1 1 {w-1} {h-1}',width=w,
                    height=h,adjust={'1:1':dict(x=0,y=0,w=w,h=h)})).payload)
        for text in ('@线 -0.01,0 8,4','@框 0 0 210 297.01','@填空 0 -1 60 18 山'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                compose_document(dict(text=text))
        circle = compose_document(dict(text='@圆 4 4 4'))
        self.assertEqual(circle.info['items'][0]['box'],dict(x=0,y=0,w=8,h=8))
        with self.assertRaises(ValueError):
            compose_document(dict(text='@圆 4 4 4',offsetX=-.1))

    def test_rotation_reaches_upright_ink_guides_and_packet(self):
        for width,height in ((210,297),(297,210)):
            opts = dict(width=width,height=height,adjust={'1:1':dict(angle=90,x=0,y=0)})
            line = compose_document(dict(text='@线 40,20 75,20',**opts))
            self.assertEqual(line.preview()['points'],[(0,0,0),(0,35,1)])
            field = compose_document(dict(text='@居中 30 20 60 20 山',**opts))
            self.assertEqual(field.info['guides'][0][:3],[(20,0),(20,60),(0,60)])
            base = compose_document(dict(text='@居中 0 0 60 20 山',width=width,height=height))
            self.assertEqual(field.preview()['points'],[(20-y,x,p) for x,y,p in base.preview()['points']])
            self.assertNotEqual(base.payload,field.payload)
        for bad in (True,361,float('nan'),float('inf')):
            with self.assertRaises(ValueError):
                compose(dict(text='山',adjust={'1:1':dict(angle=bad)}))
        with self.assertRaises(ValueError):
            compose_document(dict(text='@框 0 0 180 240',adjust={'1:1':dict(angle=90)}))

    def test_centering_after_calibration_and_reflow(self):
        changes = dict(centerX=2,centerY=-1)
        for text in ('山','山高水长'):
            spec = dict(text=text,offsetX=2,offsetY=-1,adjust={'1:1':changes})
            page = compose(spec)
            l,t,r,b = page.info['bounds']
            self.assertAlmostEqual(l+r,297,delta=.01)
            self.assertAlmostEqual(t+b,210,delta=.01)
            self.assertEqual(compose(spec | dict(offsetX=3)).points,
                             tuple((x+1,y,p) for x,y,p in page.points))
        field = compose_document(dict(text='@居中 0 0 60 20 山'))
        self.assertEqual(field.info['guides'][0][0],(0,0))
        left = compose_document(dict(text='@填空 0 0 60 20 山'))
        self.assertEqual(field.points,tuple((x,y-24.5,p) for x,y,p in left.points))
        centered = compose_document(dict(text='@居中 0 0 60 20 山',
                                         adjust={'1:1':dict(centerX=0,centerY=0,w=80)}))
        self.assertEqual(centered.info['guides'][0][0],(65,138.5))
        self.assertEqual(centered.preview()['points'],[(x+75,y+138.5,p) for x,y,p in field.preview()['points']])

    def test_rotated_sheet_offset_transform_and_lift(self):
        page = compose_document(dict(text='@线 10,20 30,40', width=148, height=210,
                                     offsetX=2, offsetY=-1,
                                     adjust={'1:1':dict(x=20.25,y=55.5,w=40,h=10,pressure=5)}))
        self.assertEqual(page.points, ((155.5,187.75,0),(145.5,147.75,5)))
        self.assertEqual(page.preview()['points'], [(22.25,54.5,0),(62.25,64.5,5)])
        self.assertEqual(page.info['items'][0]['spans'], [[0,2]])

    def test_page_scoped_overlay_and_guides(self):
        spec = dict(text='山\n---\n水',ruling='grid')
        a,b = compose_book(spec)
        left,right = compose_book(spec | dict(extras=[dict(page=2,source='@框 10 20 50 25')],
                                              adjust={'o0':dict(x=12,y=18),'3:2':dict(y=91)}))
        self.assertEqual(left,a)
        self.assertEqual(right.info['guides'],b.info['guides'])
        self.assertEqual(right.preview()['points'][0],(12,18,0))
        self.assertNotEqual(right.payload,b.payload)
        spans = [i for item in right.info['items'] for u,v in item['spans'] for i in range(u,v)]
        self.assertEqual(sorted(spans),list(range(len(right.points))))

    def test_drawing_on_second_page_preserves_lifts_and_pressure(self):
        spec = dict(text='山\n---\n水')
        first,last = compose_book(spec)
        for kind in ('图片','SVG'):
            extra = dict(page=2,source=f'@{kind} 0,0 4,8;8,8 12,0')
            a,b = compose_book(spec | dict(extras=[extra],adjust={'o0':dict(x=0,y=0,pressure=5)}))
            self.assertEqual(a.payload,first.payload)
            self.assertEqual(b.preview()['points'][:4],[(0,0,0),(4,8,5),(8,8,0),(12,0,5)])
            self.assertEqual(b.points[4:],last.points)
        with self.assertRaisesRegex(ValueError,'复杂'):
            compose_book(spec | dict(extras=[dict(page=2,source='@SVG '+';'.join(['0,0 2,3']*513))]))

    def test_form_overlap_uses_final_positions(self):
        spec = dict(text='@填空 20 20 40 12 山',extras=[dict(page=1,source='@填空 20 20 40 12 水')])
        page = compose_document(spec | dict(adjust={'1:1':dict(y=45)}))
        self.assertEqual(page.info['guides'][0][0],(20,45))
        with self.assertRaisesRegex(ValueError,'重叠'):
            compose_document(spec | dict(adjust={'1:1':dict(y=29)}))

    def test_field_width_rewraps_instead_of_distorting_letters(self):
        data = dict(text='@填空 10 10 60 30 山高水长')
        page = compose_document(data | dict(adjust={'1:1':dict(w=21,size=7)}))
        reference = compose_document(dict(text='@填空 10 10 21 30 山高水长',size=7))
        self.assertEqual(page.points,reference.points)
        self.assertEqual(len(page.info['items'][0]['spans']),2)
        with self.assertRaisesRegex(ValueError,'字号'):
            compose_document(data | dict(adjust={'1:1':dict(size=10)}))

    def test_empty_sheet_and_separate_plant(self):
        spec = dict(text='',extras=[dict(page=1,source='@线 10,20 30,40')])
        a = compose(spec)
        b = compose(spec | dict(machine=dict(wave=1.2)))
        self.assertEqual(a.points,((10,190,0),(30,170,1)))
        self.assertEqual(a.payload,b.payload)
        self.assertNotEqual(Studio._proof_key(a),Studio._proof_key(b))
        self.assertEqual(Studio._proof_key(a),Studio._proof_key(compose(spec | dict(machine=dict(wave=1)))))

    def test_invalid_edits_are_rejected_before_packing(self):
        for options in [dict(offsetY=-21),dict(machine=dict(ppm=float('nan'))),dict(machine=dict(virtual=True)),
                        dict(adjust={'o0':dict(x=280)}),dict(adjust={'o0':dict(h=0)}),
                        dict(adjust={'o0':dict(pressure=9)}),dict(adjust={'o0':dict(w=20)})]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                compose(dict(text='',extras=[dict(page=1,source='@圆 50 50 15')]) | options)
