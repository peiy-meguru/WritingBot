"""A single frozen sheet, with independently editable scheduling and ink history."""
from bisect import bisect_right
from collections import deque
from io import BytesIO
from time import monotonic

from PIL import Image, ImageChops

from .layout import freeze
from .proof import Impression, combine, compare, strokes
from .raster import encode, rasterize, tile_keys


class Replan(Exception):
    pass


def split(points):
    starts = [i for i,(_,_,pressure) in enumerate(points) if not pressure]
    return [points[a:b] for a,b in zip(starts,starts[1:]+[len(points)])]


class Player:
    def __init__(self, studio, job):
        self.studio, self.job, self.machine = studio,job,studio.machine
        self.cv = studio.changes
        self.phase, self.note = 'paused',''
        self.flags = ['pending']*job.page.info['strokes']
        self.history = deque(maxlen=128)
        self.version = self.plan = 0
        self.started = False
        self.active = None
        self.ink = None
        self.last_seen = monotonic()

    @property
    def live(self):
        return self.phase in ('paused','running','pausing','stopping')

    def snapshot(self):
        return dict(phase=self.phase,flags=self.flags.copy(),active=self.active,note=self.note,
                    version=self.version,undo=bool(self.history),started=self.started,
                    device=self.machine.host,partial=self.job.status=='played')

    def command(self, data):
        # All transitions, including worker acknowledgements, share the Studio lock.
        self.last_seen = monotonic()
        op = data.get('op')
        if op=='open':
            return
        if not self.live:
            raise ValueError('作业已结束。')
        if op=='stop':
            self.phase = 'stopping'
            self.job.stop.set()
            if not self.started:
                self.finish('stopped','cancelled')
        elif op=='pause' and self.phase=='running':
            self.phase = 'pausing'
        elif self.phase!='paused' or data.get('version')!=self.version:
            raise ValueError('书写状态已更新，请稍后再试。')
        elif op=='start':
            if 'pending' not in self.flags:
                raise ValueError('没有待写笔迹，请先选择笔迹并设为未写。')
            if self.machine.host and not self.machine.calibrated:
                raise ValueError('请先确认机器校准值。')
            self.phase,self.note = 'running',''
            if not self.started:
                self.started = self.job.submitted = True
                self.job.status = 'writing'
                self.studio.worker.submit(self.run)
        elif op=='undo' and self.history:
            for i,old in self.history.pop():
                self.flags[i] = old
            self.plan += 1
        elif op in ('skip','reset'):
            ids = data.get('ids')
            if (type(ids) is not list or not ids or
                any(type(i) is not int or not 0<=i<len(self.flags) for i in ids)):
                raise ValueError('请选择本页笔迹。')
            flag = 'skip' if op=='skip' else 'pending'
            if flag=='skip' and any(self.flags[i]=='done' for i in ids):
                raise ValueError('已写笔迹只能设为未写。')
            changes = [(i,self.flags[i]) for i in set(ids) if self.flags[i]!=flag]
            if changes:
                self.history.append(changes)
                for i,_ in changes:
                    self.flags[i] = flag
                self.plan += 1
        else:
            raise ValueError('当前无法执行此操作。')
        self.version += 1
        self.cv.notify_all()

    def finish(self,phase,status,note=''):
        self.phase,self.job.status,self.note,self.active = phase,status,note,None
        self.version += 1
        self.cv.notify_all()

    def mark(self,index):
        self.history.append([(index,self.flags[index])])
        self.flags[index] = 'done'
        self.version += 1

    def check(self):
        if self.job.stop.is_set() or self.phase=='stopping':
            raise InterruptedError
        if self.phase=='running' and monotonic()-self.last_seen>5:
            self.phase,self.note = 'pausing','浏览器失去联系，自动暂停。'

    def checkpoint(self,plan):
        self.check()
        if self.phase=='pausing':
            self.phase = 'paused'
            self.active = None
        while self.phase=='paused':
            self.cv.wait(.5)
            self.check()
        if plan!=self.plan:
            raise Replan

    def device(self,part,ids,plan):
        ends = [i for i,p in enumerate(part.points) if i and not p[2]]+[len(part.points)]
        completed = 0

        def control(index,state,held):
            nonlocal completed
            with self.cv:
                if state:
                    while completed<bisect_right(ends,index):
                        self.mark(ids[completed])
                        completed += 1
                    self.active = ids[completed] if state in (5,6) and completed<len(ids) else None
                    self.cv.wait(.06)
                try:
                    self.check()
                except InterruptedError:
                    return b'!'
                if plan!=self.plan:
                    return b'!'
                if self.phase=='pausing' and held:
                    self.phase = 'paused'
                if self.phase in ('pausing','paused'):
                    return b'p'
                return b'r' if held else b'?'

        ok = self.machine.write(part.points,control)
        with self.cv:
            if not ok:
                self.check()
                raise Replan
            for i in ids[completed:]:
                self.mark(i)

    def deposit(self,png):
        layer = Image.open(BytesIO(png))
        sheet = self.job.page.info.get('sheet')
        if sheet:
            w,h = (round(sheet[k]*10) for k in ('width','height'))
            if sheet['rotate']:
                layer = layer.crop((0,0,h,w)).transpose(Image.Transpose.ROTATE_90)
            else:
                layer = layer.crop((0,0,w,h))
        self.ink = layer if self.ink is None else ImageChops.darker(self.ink,layer)

    def simulate(self,part,ids,plan,whole,packet_index):
        bench,job = self.studio.bench,self.job
        # Full-page previews already contain the verified trace of every packet.
        # Filtered paths require a fresh reference for the changed movements.
        if whole:
            expected = job.proof.report
            if job.page.parts:
                expected = expected['packets'][packet_index]
        else:
            expected = bench.imprint(part,job.stop,preview=True).report
        if not expected['passed']:
            raise ValueError('所选笔迹未通过物理预览。')
        cursor = 0
        delay = min(.21,3/len(self.flags))

        def gate(read_trace):
            nonlocal cursor
            try:
                with self.cv:
                    if cursor:
                        self.mark(ids[cursor-1])
                    self.active = ids[cursor]
                    self.cv.wait_for(lambda:self.phase!='running' or job.stop.is_set(),timeout=delay)
                    self.checkpoint(plan)
                    cursor += 1
            except Replan:
                if cursor:
                    trace = read_trace()
                    spans = strokes(trace)
                    if len(spans)!=cursor:
                        raise ValueError('暂停前的接触笔数不匹配。')
                    self.deposit(encode(rasterize(trace)[1]))
                raise

        result = bench.imprint(part,job.stop,gate=gate)
        if (not result.report['passed'] or cursor!=len(ids) or
                any(result.report[k]!=expected[k] for k in ('digest','edges','trace','png'))):
            raise ValueError('模拟书写与预览不一致。')
        self.deposit(result.png)
        with self.cv:
            self.mark(ids[-1])
        return result

    def execute(self):
        job,page = self.job,self.job.page
        with self.cv:
            self.checkpoint(self.plan)
            plan = self.plan
            pending = {i for i,f in enumerate(self.flags) if f=='pending'}
            whole = self.ink is None and len(pending)==len(self.flags)
        impressions = []
        offset = 0
        for packet_index,original in enumerate(page.parts or [page]):
            paths = split(original.points)
            ids = [i for i in range(offset,offset+len(paths)) if i in pending]
            begin,offset = offset,offset+len(paths)
            if not ids:
                continue
            points = [p for i in ids for p in paths[i-begin]]
            part = freeze(points,{'conditions':page.info.get('conditions',{})})
            with self.cv:
                self.checkpoint(plan)
            if self.machine.host:
                self.device(part,ids,plan)
            else:
                impressions.append(self.simulate(part,ids,plan,whole,packet_index))
        if self.machine.host:
            status = 'sent'
        elif whole:
            result = combine(page,impressions) if page.parts else impressions[0]
            comparison = compare(job.proof,result)
            if not comparison['verified']:
                raise ValueError('整页核验失败。')
            status = 'complete'
        else:
            buf = BytesIO()
            self.ink.save(buf,format='PNG',dpi=(254,254))
            result = Impression(buf.getvalue(),dict(selected=True,tiles=tile_keys(self.ink),strokes=self.flags.count('done')))
            status = 'played'
        with self.cv:
            self.check()
            if not self.machine.host:
                job.result = result
                if whole:
                    job.comparison = comparison
            self.finish('finished',status)

    def run(self):
        try:
            while True:
                try:
                    self.execute()
                    break
                except Replan:
                    continue
        except InterruptedError:
            with self.cv:
                self.finish('stopped','cancelled')
        except Exception as error:
            with self.cv:
                if not self.machine.host and self.job.stop.is_set():
                    self.finish('stopped','cancelled')
                    return
                reason = ('控制器连接中断，请核对纸面。' if self.machine.host else '模拟书写中断。')
                self.finish('fault','failed',str(error) if isinstance(error,ValueError) else reason)
        finally:
            self.ink = None
