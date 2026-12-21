from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from itertools import groupby
from pathlib import Path
from subprocess import CalledProcessError
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest

import numpy as np
from PIL import Image

from ink.raster import rasterize

from ink.layout import DEFAULT, compose
from ink.proof import Bench, compare
from ink.studio import Studio
from mechanics.simulation import drive_parameters


class Layout(unittest.TestCase):
    def test_invalid_layout(self):
        for options in ({'text':' '}, {'text':'山'*200}, {'text':'\U0010ffff'},
                        {'pressure':True}, {'font':'unknown'}, {'extra':'field'}, {'size':0}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                compose(DEFAULT | options)

    def test_wrap_and_freeze(self):
        data = dict(text='山'*11, size=26, spacing=4, seed=84)
        page = compose(data)
        self.assertEqual(page.info['lines'],2)
        self.assertEqual(page.payload,compose(data).payload)
        self.assertNotEqual(page.payload,compose(data | {'pressure':8}).payload)
        self.assertTrue(all((x*128).is_integer() and (y*128).is_integer() for x,y,p in page.points))
        self.assertEqual(page.info['digest'], sha256(page.payload).hexdigest())


class Raster(unittest.TestCase):
    def test_dirty_tiles_match_full_supersampling(self):
        seam = [(25.6+i/20,210-51.2+i/20,.3) for i in range(-14,15)]
        edges = [(.02,209.9,.6),(296.99,.08,.5),(51.21,205,.4)]
        # A short final packet on portrait paper can be very tall and narrow
        # in machine coordinates, unlike the square patches of the preview.
        tall = [(71.25,193.5,.45),(90.9,22.35,.38)]
        wide = [(3.15,150,.6),(290.35,151.1,.42)]
        prev = None
        for points in (seam,edges+seam,edges+seam[9:],edges,[],seam[::-1],tall,wide):
            trace = np.array(points,dtype=[(k,'f8') for k in ('tip_x','tip_y','force')]).view(np.recarray)
            prev = rasterize(trace,preview=True,previous=prev)
            self.assertEqual(prev[1].tobytes(),rasterize(trace)[1].tobytes())


class Physical(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Path('out').mkdir(exist_ok=True)
        root = TemporaryDirectory(dir='out')
        cls.addClassCleanup(root.cleanup)
        cls.bench = Bench(root.name)

    def test_contact_and_full_restart(self):
        for options in [DEFAULT, dict(text='永A\n42',direction='columns',size=14,pressure=1),
                        dict(text='山高水长',size=19,anchor='start',pressure=8)]:
            with self.subTest(options=options):
                page = compose(options)
                stream = []
                proof = self.bench.imprint(page, preview=True, observe=lambda a: stream.append(a.force.max()))
                full = self.bench.imprint(page)
                self.assertGreater(max(stream),.055)
                self.assertTrue(compare(proof,full)['verified'],full.report)
                self.assertEqual(full.report['strokes'],page.info['strokes'])
                self.assertEqual(full.report['waypoints'],len(page.points))
                self.assertEqual(full.report['dropout_samples']+full.report['smear_samples'],0)
                self.assertLessEqual(full.report['deviation'],.25)
                image = Image.open(BytesIO(full.png))
                self.assertEqual(image.size,(2970,2100))
                self.assertEqual(image.getextrema(),(0,255))
                image.putpixel((10,10),0)
                changed = BytesIO()
                image.save(changed,format='PNG')
                self.assertFalse(compare(proof,replace(full,png=changed.getvalue()))['verified'])

    def test_preview_checkpoint_is_an_exact_prefix(self):
        def sheet(text):
            return compose(dict(text=text,size=12,anchor='start',align='start',jitter=0))

        original = sheet('山高水长水')
        start = self.bench.imprint(original,preview=True)
        for text in ('山高水长永', '山高水', '永高水'):
            edited = sheet(text)
            common = next((i for i,(a,b) in enumerate(zip(original.points,edited.points)) if a!=b),
                          min(len(original.points),len(edited.points)))
            proof = self.bench.imprint(edited,preview=True)
            reused = proof.report['reused_points']
            self.assertLessEqual(reused,common)
            self.assertEqual(reused>0, text.startswith('山高水'))
            full = self.bench.imprint(edited)
            self.assertNotIn('reused_points',full.report)
            self.assertTrue(compare(proof,full)['verified'])
            self.assertEqual(proof.report['tiles'],full.report['tiles'])
            self.assertNotEqual(start.report['tiles'],proof.report['tiles'])
            original = edited
        changed_clock = self.bench.imprint(original,preview=True,ppm=55)
        self.assertNotIn('reused_points',changed_clock.report)

    def test_thickness_and_dash_gaps(self):
        styles = [dict(thickness=i) for i in range(1,5)] + [dict(hand=3,lineStyle='dashed',thickness=4)]
        lines = [dict(page=1,source=f'@线 10,{y} 74,{y}') for y in range(20,45,5)]
        page = compose(dict(text='',extras=lines,adjust={f'o{i}':s for i,s in enumerate(styles)}))
        ink = self.bench.imprint(page,preview=True)
        self.assertTrue(ink.report['passed'],ink.report)
        image = Image.open(BytesIO(ink.png))

        def column(x,centre):
            return [y for y in range(centre-20,centre+20) if image.getpixel((x,y))<128]

        width = 0
        for centre in (200,250,300,350):
            samples = [column(x,centre) for x in range(120,720)]
            self.assertTrue(all(c and c[-1]-c[0]+1==len(c) for c in samples))
            mean = sum(map(len,samples))/len(samples)
            self.assertGreater(mean,width+1.5)
            width = mean
        runs = groupby(bool(column(x,400)) for x in range(80,760))
        self.assertEqual(sum(wet for wet,_ in runs),len(page.info['items'][-1]['spans']))

    def test_controller_and_plant_faults(self):
        page = compose(DEFAULT)
        bad = page.payload[:-1]+bytes([page.payload[-1]^1])
        with self.assertRaises(CalledProcessError) as error:
            self.bench.imprint(replace(page,payload=bad),preview=True)
        self.assertEqual(error.exception.returncode,3)
        worn = self.bench.imprint(page,drive=drive_parameters(runout=.25))
        self.assertFalse(worn.report['passed'])
        self.assertFalse(compare(worn,worn)['verified'])

    def test_queue_immutability_and_cancellation(self):
        studio = Studio(self.bench)
        self.addCleanup(studio.close)
        data = dict(text='永')
        original = compose(data).payload
        first = studio.preview(data)
        key, digest = first['id'],first['digest']
        with self.assertRaises(KeyError):
            studio.read(key,'job.ink2')
        with self.assertRaises(ValueError):
            studio.action(key,'write','out-of-date')
        studio.action(key,'write',digest)
        with self.assertRaises(ValueError):
            studio.action(key,'write',digest)
        data['text']='山高水长'
        second = studio.preview(data)
        studio.action(second['id'],'write',second['digest'])
        studio.action(second['id'],'cancel',second['digest'])
        deadline = monotonic()+40
        while monotonic()<deadline and studio.read(key,'state')['status'] not in ('complete','rejected','failed'):
            sleep(.03)
        self.assertEqual(studio.read(key,'state')['status'],'complete')
        self.assertEqual(studio.read(key,'job.ink2'),original)
        self.assertEqual(studio.read(second['id'],'state')['status'],'cancelled')
        again = studio.preview(dict(text='永'))
        self.assertEqual(studio.read(again['id'],'preview.png'),studio.read(key,'writing.png'))
        studio.action(key,'forget',digest)
        with self.assertRaises(KeyError):
            studio.read(key,'state')
