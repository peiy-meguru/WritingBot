"""Exercise the real controller, player ownership and physical ink after replanning."""
from io import BytesIO
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase

from PIL import Image

from ink.machine import Machine
from ink.proof import Bench
from ink.studio import Studio


class ControllerPause(TestCase):
    def test_lift_before_resume_and_interlocks(self):
        source = r'''
#include "motion.h"
#include <assert.h>
int main(void) {
    Controller moving={.state=MOVE, .x=1800, .y=1000, .dx=500, .dy=171,
        .speed=280, .length=500, .remaining=500, .down=4, .out=XD|YD};
    for (int i=0;i<2000;i++) tick(&moving,Z_OPEN,0);
    Controller c=moving;
    c.hold=true;
    for (int i=0;i<HZ;i++) {
        uint16_t pins=tick(&c,i<1100 ? Z_OPEN : 0,0);
        assert(c.state==MOVE && c.x==moving.x && c.y==moving.y && c.phase==moving.phase);
        assert(c.coil[0]==moving.coil[0] && c.coil[1]==moving.coil[1]);
        if (i>HZ/4) assert(!!(pins&256)==(i%400<21));
    }
    assert(c.held && !c.lift_ticks);
    Controller paused=c;
    for (int i=0;i<79;i++) tick(&c,Z_OPEN,0);
    tick(&c,0,0);
    assert(c.state==MOVE);
    c.hold=false;
    for(int i=0;i<2400;i++) {
        tick(&c,0,0);
        assert(c.x==moving.x && c.y==moving.y && c.state==MOVE && c.lift_ticks);
    }
    do {
        tick(&c,Z_OPEN,0);
        assert(c.x==moving.x && c.y==moving.y && c.state==MOVE);
    } while(c.lift_ticks);
    for (int i=0;i<4000;i++) {
        tick(&moving,Z_OPEN,0); tick(&c,Z_OPEN,0);
        assert(c.x==moving.x && c.y==moving.y && c.remaining==moving.remaining);
    }
    c=paused; tick(&c,ESTOP,0); assert(c.state==FAULT && c.error==STOPPED);
    c=paused; tick(&c,0,CANCELLED); assert(c.state==FAULT && c.error==CANCELLED);
    c=paused; for(int i=0;i<80;i++) tick(&c,Z_OPEN,0);
    assert(c.state==FAULT && c.error==LIFT_MISS);
    return 0;
}
'''
        Path('out').mkdir(exist_ok=True)
        with TemporaryDirectory(dir='out') as folder:
            exe = Path(folder)/'pause.exe'
            run(['gcc','-std=c11','-Wall','-Wextra','-Werror','-Icontrol','control/motion.c',
                 '-x','c','-','-o',str(exe)],input=source,text=True,check=True)
            run([str(exe)],check=True,timeout=5)


class Playback(TestCase):
    @classmethod
    def setUpClass(cls):
        Path('out').mkdir(exist_ok=True)
        temp = TemporaryDirectory(dir='out')
        cls.addClassCleanup(temp.cleanup)
        cls.bench = Bench(temp.name)

    def setUp(self):
        self.s = Studio(self.bench)
        self.addCleanup(self.s.close)
        page = self.s.preview(dict(text='',extras=[dict(page=1,source=f'@线 60,{y} 120,{y}')
                                                     for y in (40,80,120,160)]))
        self.key=page['id']
        self.payload=dict(epoch=0,digest=page['digest'])
        self.job=self.s.jobs[self.key]
        self.assertTrue(self.job.prepared.wait(15))

    def command(self,op,**data):
        version=self.job.player.version if self.job.player else 0
        return self.s.play(self.key,self.payload | dict(op=op,version=version) | data)

    def wait(self,test):
        deadline=monotonic()+15
        while monotonic()<deadline:
            state=self.s.read(self.key,'player')
            if test(state):
                return state
            sleep(.01)
        self.fail(state)

    def test_exclusive_and_stale_commands(self):
        self.assertEqual(self.command('open')['phase'],'paused')
        for op,kw in [('start',{'epoch':1}),('pause',{}),('skip',{'ids':[-1]}),('undo',{})]:
            with self.assertRaises(ValueError):
                self.command(op,**kw)
        with self.assertRaises(ValueError):
            self.s.target(dict(op='disconnect',epoch=0))
        with self.assertRaises(ValueError):
            self.s.action(self.key,'forget',self.payload['digest'])
        self.command('skip',ids=[0,1])
        with self.assertRaises(ValueError):
            self.command('start',version=0)
        self.assertEqual(self.command('undo')['flags'],['pending']*4)
        self.assertEqual(self.command('stop')['phase'],'stopped')
        with self.assertRaises(ValueError):
            self.command('start')
        self.assertIsNone(self.s.target()['active'])

    def test_physical_partial_ink_is_not_erased_by_flags(self):
        self.command('open');self.command('start')
        self.wait(lambda s:s['flags'][0]=='done')
        self.command('pause')
        self.wait(lambda s:s['phase']=='paused')
        self.command('reset',ids=[0]);self.command('skip',ids=[0,3]);self.command('start')
        self.wait(lambda s:s['phase']=='finished')
        self.assertEqual(self.job.status,'played')
        self.assertIsNone(self.job.comparison)
        with Image.open(BytesIO(self.s.read(self.key,'writing.png'))) as image:
            ink=[image.crop((620,y-20,1180,y+20)).getextrema()[0]<200 for y in (400,800,1200,1600)]
            self.assertEqual(ink,[True,True,True,False])

    def test_unconfirmed_controller_and_device_lease(self):
        self.s.machine=Machine(host='127.0.0.1')
        with self.assertRaises(ValueError):
            self.command('open')
        self.s.machine=Machine(host='127.0.0.1',calibrated=True)
        self.command('open')
        with self.s.lock:
            self.job.player.phase='running'
            self.job.player.last_seen=monotonic()-6
            self.job.player.check()
            self.assertEqual(self.job.player.phase,'pausing')
