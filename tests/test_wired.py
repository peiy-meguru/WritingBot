"""Run production host and firmware over fragmented binary pipes, without hardware."""
from contextlib import contextmanager
from pathlib import Path
from subprocess import PIPE, Popen, run
from tempfile import TemporaryDirectory
from threading import Timer
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from ink import wired
from ink.machine import Machine, HELLO
from mechanics.pins import packet

USB = dict(op='connect',transport='usb',port='COM47')
SCALE = (4096,4096,0,0)
LINE = [(1,2,0),(5,3,4)]


@contextmanager
def bench():
    Path('out').mkdir(exist_ok=True)
    with TemporaryDirectory(dir='out') as temp:
        peer = str(Path(temp)/'peer.exe')
        run(['gcc','-std=c11','-Wall','-Wextra','-Werror','-O2','-Icontrol','-Iboard/main',
             'control/motion.c','board/main/session.c','tests/wired_peer.c','-o',peer],check=True)
        devices = [SimpleNamespace(device='COM47',vid=0x303a,pid=0x1001,serial_number='fixture'),
                   SimpleNamespace(device='COM48',vid=0x10c4,pid=0xea60,serial_number=None)]
        writes = []

        class Port:
            def __init__(self, **options):
                self.dtr = self.rts = True

            def open(self):
                assert not self.dtr and not self.rts and self.port=='COM47'
                self.process = Popen([peer],stdin=PIPE,stdout=PIPE)
                self.timer = Timer(15,self.process.kill)
                self.timer.start()

            def reset_input_buffer(self):
                pass

            def write(self, data):
                writes.append(data)
                n = self.process.stdin.write(data)
                self.process.stdin.flush()
                return n

            def read(self, size):
                return self.process.stdout.read(min(size,3))

            def close(self):
                self.process.stdin.close()
                self.process.wait(timeout=16)
                self.timer.cancel()
                self.process.stdout.close()
                assert not self.process.returncode, self.process.returncode

        with patch.object(wired.list_ports,'comports',return_value=devices), patch.object(wired,'Serial',Port):
            yield peer,devices,writes


class Wired(TestCase):
    @classmethod
    def setUpClass(cls):
        ctx = bench()
        cls.peer,cls.devices,cls.writes = ctx.__enter__()
        cls.addClassCleanup(ctx.__exit__,None,None,None)

    def setUp(self):
        self.writes.clear()
        self.devices[0].serial_number = 'fixture'

    def target(self):
        machine = Machine().configure(USB)
        self.assertEqual(machine.scale,SCALE)
        return machine.configure(dict(op='calibrate',scale=SCALE))

    def test_device_selection_and_replacement(self):
        self.assertEqual(list(wired.ports()),['COM47'])
        with self.assertRaises(ValueError):
            Machine().configure({**USB,'port':'COM48'})
        self.assertFalse(self.writes)
        machine = self.target()
        self.assertNotIn('fixture',str(machine.info()))
        self.devices[0].serial_number = 'other'
        with self.assertRaisesRegex(ValueError,'更换'):
            machine.write(LINE,lambda *_: b'?')
        self.assertEqual([b[:4] for b in self.writes],[b'IUP3',b'IUC3'])

    def test_maximum_job_hold_and_resume(self):
        events = []
        def control(index,state,held):
            if not state:
                return b'?'
            events.append((index,state,held))
            if len(events)==1:
                return b'p'
            return b'r' if held else b'?'
        self.assertTrue(self.target().write(LINE+[LINE[-1]]*15998,control))
        self.assertTrue(events[1][2])
        self.assertIn(b'r',self.writes)
        self.assertTrue(any(state==5 for _,state,_ in events))
        self.assertEqual(max(map(len,self.writes)),1024)
        self.assertEqual(sum(b.startswith(b'IUG3') for b in self.writes),1)

    def test_cancel_before_and_after_start(self):
        machine = self.target()
        for flag in (b'p',b'!'):
            commands = iter((b'?',flag))
            self.assertFalse(machine.write(LINE,lambda *_:next(commands)))
            self.assertEqual(self.writes[-1][:4],b'IUX3')
        self.assertFalse(machine.write(LINE,lambda i,s,h:b'!' if s else b'?'))
        self.assertEqual(self.writes[-1],b'!')

    def test_refuse_truncated_corrupt_or_unconfirmed_job(self):
        begin = HELLO.pack(b'IUW3',*SCALE,12)
        body = packet(LINE,12)
        ready = wired.FRAME.pack(b'IUR3',12,len(body),0x763ac821)
        def exchange(data):
            return run([self.peer],input=data,stdout=PIPE,timeout=3,check=True).stdout
        self.assertEqual(exchange(body),b'')
        for bad in (body[:-1],body[:-1]+b'\x05',packet(LINE,13)):
            self.assertEqual(exchange(begin+bad),b'IUA3'+begin[4:])
        for wrong in (b'',wired.FRAME.pack(b'IUG3',12,len(body),123)):
            self.assertEqual(exchange(b'noiseI'+begin+body+wrong),b'IUA3'+begin[4:]+ready)

    def test_tcp_handshake_and_job_still_accepted(self):
        hello = HELLO.pack(b'IRC3',*SCALE,13)
        response = run([self.peer,'tcp'],input=hello+packet(LINE,12)+b'!',
                       stdout=PIPE,timeout=3,check=True).stdout
        self.assertEqual(response,b'IRA3'+hello[4:]+wired.FRAME.pack(b'ACK1',12,0,9+7*256))


if __name__=='__main__':
    from ink.__main__ import main
    with bench() as (_,devices,_writes):
        devices.append(SimpleNamespace(device='COM51',vid=0x303a,pid=0x1001,serial_number='other'))
        main()
