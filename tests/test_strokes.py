"""Paper-space stroke fitting, pen lifts and selection boundaries."""
from itertools import pairwise
from statistics import correlation, pstdev
from unittest import TestCase

from ink.documents import compose_document
from ink.layout import compose


def line(text='@线 10,20 130,20', **style):
    return compose_document(dict(text=text,adjust={'1:1':style})).preview()


def paths(page, index=0):
    return [page['points'][a:b] for a,b in page['items'][index]['spans']]


class StrokeTests(TestCase):
    def test_smooth_stable_slope_and_scaling(self):
        plain = line()['points']
        self.assertEqual(plain,[(10,20,0),(130,20,1)])
        self.assertEqual(line(hand=0,thickness=1,lineStyle='solid')['points'],plain)
        spread = []
        for hand in (1,2,3):
            pts = line(hand=hand)['points']
            self.assertEqual([pts[0],pts[-1]],plain)
            self.assertEqual(pts,line('@线 10,20 11,20 72,20 130,20',hand=hand)['points'])
            self.assertEqual([(x+5,y+9,p) for x,y,p in pts],line(hand=hand,x=15,y=29)['points'])
            slopes = [(v-y)/(u-x) for (x,y,_),(u,v,_) in pairwise(pts)]
            self.assertGreater(correlation(slopes[:-1],slopes[1:]),.45)
            self.assertLess(max(abs(y-20) for _,y,_ in pts),.61)
            spread.append(pstdev(slopes))
        self.assertTrue(0<spread[0]<spread[1]<spread[2])

    def test_corners_seams_and_paper_bounds(self):
        for shape in ('@框 10 10 80 60','@圆 60 60 35'):
            pts = line(shape,hand=3)['points']
            self.assertEqual(pts[0][:2],pts[-1][:2])
            self.assertNotEqual(pts,line(shape)['points'])
            if shape.startswith('@框'):
                self.assertTrue(set(line(shape)['points']).issubset(pts))
        pts = line('@框 0 0 210 297',hand=3,thickness=4,lineStyle='dashed')['points']
        self.assertTrue(all(0<=x<=210 and 0<=y<=297 for x,y,p in pts))

    def test_real_dashes_keep_phase_around_turns_and_after_resize(self):
        dashed = dict(lineStyle='dashed',pressure=6)
        page = line('@线 10,10 13,10 13,23',**dashed)
        self.assertEqual(paths(page),[[(10,10,0),(13,10,6),(13,11,6)],
                                      [(13,13,0),(13,17,6)],[(13,19,0),(13,23,6)]])
        thick = line(w=16,thickness=4,**dashed)
        self.assertEqual(thick['strokes'],3)
        for i,path in enumerate(paths(thick)):
            x,y,p = zip(*path)
            self.assertEqual((min(x),max(x)),(10+i*6,14+i*6))
            self.assertAlmostEqual(max(y)-min(y),.9,delta=.01)
            self.assertEqual(p,(0,)+(6,)*(len(path)-1))
        self.assertEqual(line('@线 1,1 2,1',**dashed)['strokes'],1)

    def test_images_keep_lifts_and_do_not_change_other_objects(self):
        spec = dict(text='山',extras=[dict(page=1,source='@'+kind+' 5,5 65,5;12,12 12,38')
                                     for kind in ('图片','SVG')])
        regular = compose(spec).preview()
        edited = compose(spec | dict(adjust={'o0':dict(hand=1),'o1':dict(hand=3)})).preview()
        self.assertEqual(paths(regular),paths(edited))
        for i in [1,2]:
            self.assertEqual(len(paths(edited,i)),2)
            for a,b in zip(paths(regular,i),paths(edited,i)):
                self.assertEqual((b[0],b[-1]),a)
                self.assertGreater(len(b),2)
        self.assertNotEqual(paths(edited,1),paths(edited,2))
        alone = compose(spec | dict(extras=spec['extras'][1:],adjust={'o0':dict(hand=3)})).preview()
        self.assertEqual(paths(alone,1),paths(edited,2))

    def test_data_anchors_and_labels(self):
        for chart in ('@折线 甲:1 乙:2 丙:3','@曲线 0,0 2,2 4,4'):
            old,new = line(chart),line(chart,hand=3)
            self.assertNotEqual(new['points'],old['points'])
            self.assertEqual(old['guides'],new['guides'])
            for a,b in zip(paths(old),paths(new),strict=True):
                if len(a)>5:
                    self.assertEqual(a,b)
                self.assertTrue(set(a).issubset(b))

    def test_bad_style_rejected(self):
        for key,values in dict(hand=[-1,4,True],thickness=[0,5,1.5],lineStyle=['',3,'dot']).items():
            for value in values:
                with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                    line(**{key:value})
