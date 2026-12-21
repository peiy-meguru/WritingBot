"""Bounded, in-memory FIFO. Each job freezes one layout and its ordered INK2 packets."""
from collections import OrderedDict
from io import BytesIO
from zipfile import ZipFile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from secrets import token_hex
from threading import Condition, Event, RLock

import numpy as np

from mechanics.contact import width
from .documents import compose_book, compose_document
from .layout import Page, compose, on_paper
from .proof import Impression, compare
from .machine import Machine
from .player import Player


@dataclass
class Job:
    page: Page
    status: str = 'waiting'
    submitted: bool = False
    player: Player | None = None
    stop: Event = field(default_factory=Event)
    proof: Impression | None = None
    result: Impression | None = None
    comparison: dict | None = None
    book_keys: tuple = ()
    document: dict | None = None

    prepared: Event = field(default_factory=Event)
    dots: list = field(default_factory=list)
    wet_samples: int = 0

    def snapshot(self):
        return dict(status=self.status, submitted=self.submitted, digest=self.page.info['digest'],
                    proof=self.proof.report if self.proof else None,
                    result=self.result.report if self.result else None, comparison=self.comparison)


class Studio:
    def __init__(self, bench):
        self.bench = bench
        self.jobs = {}
        self.machine = Machine()
        self.lock = RLock()
        self.changes = Condition(self.lock)
        self.worker = ThreadPoolExecutor(max_workers=1)
        # A submitted page may still be building its proof while the user edits the next.
        self.live = ThreadPoolExecutor(max_workers=2)
        self.recent = OrderedDict()

    def _make_room(self, count, keep=None):
        needed = len(self.jobs)+count-16
        reserved = {key for job in self.jobs.values() if job.player and job.player.live
                    for key in job.book_keys}
        expired = [k for k,v in self.jobs.items() if k!=keep and k not in reserved
                   and not (v.player and v.player.live) and v.status in
                   ('ready','complete','failed','rejected','cancelled','sent','played')]
        if needed>len(expired):
            raise ValueError('队列容量为 16 页，请等待或分批提交。')
        for key in expired[:max(0,needed)]:
            del self.jobs[key]

    @staticmethod
    def _proof_key(page):
        return page.info['digest'], tuple(sorted(page.info.get('conditions',{}).items()))

    def _register(self,page,document=None):
        job = Job(page,document=document)
        key = token_hex(16)
        self.jobs[key] = job
        digest = self._proof_key(page)
        if digest in self.recent:
            job.proof = self.recent[digest]
            self.recent.move_to_end(digest)
            job.status = 'ready'
            job.prepared.set()
        else:
            self.live.submit(self._process, job, False)
        return key

    def preview(self, data):
        page = compose_document(data) if data.get('mode')=='document' else compose(data)
        with self.lock:
            self._make_room(1)
            key = self._register(page,data.copy() if 'sheet' in page.info else None)
        return dict(id=key, **page.preview())

    def book(self, key, data):
        # Compile every selected page before queuing any of them. No book-level
        # lock is held during glyph generation or serialising the previews.
        if not isinstance(key,str) or type(data) is not dict:
            raise ValueError('请选择文稿。')
        with self.lock:
            job = self.jobs[key]
        meta = job.page.info
        if 'pages' not in meta or meta['pages']>16:
            raise ValueError('整份模拟限 16 页，较长文稿请逐页提交。')
        if job.document!=data:
            raise ValueError('排版已变动，请重新预览。')
        pages = compose_book(data)
        if len(pages)!=meta['pages'] or pages[meta['page']-1]!=job.page:
            raise ValueError('排版已变动，请重新预览。')
        keys = []
        with self.lock:
            if self.machine.host or self._active():
                raise ValueError('请结束当前作业，整份模拟仅适用于模拟机。')
            if self.jobs.get(key)!=job or job.submitted or job.status not in ('waiting','previewing','ready'):
                raise ValueError('当前页不可提交，请重新预览。')
            self._make_room(len(pages)-1,key)
            for page in pages:
                k = key if page.info['page']==meta['page'] else self._register(page)
                keys.append(k)
            for k in keys:
                self.jobs[k].book_keys = tuple(keys)
        return [dict(id=k,**page.preview()) for k,page in zip(keys,pages)]

    def _observe(self, job, rows):
        # A light incremental overlay, in tenths of a millimetre, never used for verification.
        # Keep the sampling phase independent of subprocess flushes and checkpoint size.
        contact = rows[rows.force > .055]
        wet = contact[(-job.wet_samples)%4::4]
        job.wet_samples += len(contact)
        if len(wet):
            x,y = wet.tip_x,210-wet.tip_y
            if 'sheet' in job.page.info:
                x,y = on_paper(x,y,job.page.info['sheet'])
            dots = np.rint(np.column_stack((x,y,width(wet.force)))*10)
            with self.lock:
                if not job.stop.is_set():
                    job.dots.extend(dots.astype(int).ravel().tolist())
                    self.changes.notify_all()

    def _process(self, job, writing):
        if writing:
            job.prepared.wait()
        with self.lock:
            if job.stop.is_set() or (writing and job.status!='queued'):
                return
            job.status = 'writing' if writing else 'previewing'
        try:
            observe = None if writing else lambda rows: self._observe(job,rows)
            impression = self.bench.imprint(job.page,job.stop,preview=not writing,observe=observe)
            comparison = compare(job.proof, impression) if writing else None
            with self.lock:
                if job.stop.is_set():
                    return
                if writing:
                    job.result = impression
                    job.comparison = comparison
                    job.status = 'complete' if job.comparison['verified'] else 'rejected'
                else:
                    job.dots.clear()
                    job.proof = impression
                    if impression.report['passed']:
                        self.recent[self._proof_key(job.page)] = impression
                        if len(self.recent)>4:
                            self.recent.popitem(last=False)
                    job.status = ('rejected' if not impression.report['passed'] else
                                  'queued' if job.submitted else 'ready')
        except Exception:
            # No exception details, job contents or local paths leave the worker.
            with self.lock:
                if not job.stop.is_set():
                    job.status = 'failed'
        finally:
            with self.changes:
                job.prepared.set()
                self.changes.notify_all()

    def _active(self):
        return next((k for k,j in self.jobs.items() if j.player and j.player.live),None)

    def target(self, data=None):
        with self.lock:
            old = self.machine
            if data is None:
                return dict(**old.info(),active=self._active())
            if (self._active() or any(j.status in ('writing','queued') for j in self.jobs.values())
                    or data.get('epoch')!=old.epoch):
                raise ValueError('请结束作业或刷新设备状态后重试。')
        try:
            new = old.configure(data)
        except OSError:
            if old.transport=='usb' or data.get('transport')=='usb':
                raise ValueError('USB 未响应。请确认接入原生 USB 口、关闭串口监视器并检查固件。') from None
            raise ValueError('设备未响应。请检查热点、地址和固件版本。') from None
        with self.lock:
            if self._active() or old!=self.machine or any(j.submitted and not j.player and
                j.status in ('queued','writing','waiting','previewing') for j in self.jobs.values()):
                raise ValueError('设备或作业已变更，请刷新。')
            self.machine = new
            return self.target()

    def play(self,key,data):
        with self.lock:
            job = self.jobs[key]
            if data.get('digest')!=job.page.info['digest'] or data.get('epoch')!=self.machine.epoch:
                raise ValueError('设备或排版已变化，请重新打开。')
            if data.get('op')=='open' and not job.player:
                if (self._active() or job.submitted or job.status!='ready' or
                    any(j.submitted and j.status in ('queued','writing','waiting','previewing')
                        for j in self.jobs.values())):
                    raise ValueError('请等待预览通过并结束其他作业。')
                if self.machine.host and not self.machine.calibrated:
                    raise ValueError('请在「连接与校准」中确认实机参数。')
                job.player = Player(self,job)
            if not job.player:
                raise ValueError('请先打开书写界面。')
            job.player.command(data)
            return job.player.snapshot()

    def action(self, key, op, digest):
        with self.lock:
            job = self.jobs[key]
            if digest != job.page.info['digest']:
                raise ValueError('排版已变动，请重新预览。')
            if job.player and job.player.live:
                raise ValueError('请在播放器中停止作业。')
            if op=='write':
                if self.machine.host or self._active():
                    raise ValueError('当前设备不接受后台模拟任务。')
                if job.submitted or job.status not in ('waiting','previewing','ready'):
                    raise ValueError('任务不可重复提交，请重新预览。')
                job.submitted = True
                if job.status=='ready':
                    job.status = 'queued'
                self.worker.submit(self._process, job, True)
            elif op in ('cancel','forget'):
                job.stop.set()
                job.prepared.set()
                job.dots.clear()
                self.changes.notify_all()
                if op=='forget':
                    del self.jobs[key]
                elif job.status not in ('complete','failed','rejected'):
                    job.status = 'cancelled'
            else:
                raise KeyError(op)
            return job.snapshot()

    def read(self, key, name, cursor=None):
        with self.lock:
            job = self.jobs[key]
            if name=='layout' and job.player:
                return dict(id=key,**job.page.preview())
            if name=='player' and job.player:
                from time import monotonic
                job.player.last_seen = monotonic()
                return job.player.snapshot()
            if name=='state':
                if cursor is not None:
                    # Release the lock while waiting. The very first wet batch wakes the UI.
                    self.changes.wait_for(lambda: len(job.dots)>cursor or job.prepared.is_set(),
                                          timeout=.2)
                state = job.snapshot()
                if cursor is not None:
                    state['dots'] = job.dots[cursor:]
                return state
            if name=='preview.png' and job.proof:
                return job.proof.png
            if name=='writing.png' and job.result:
                return job.result.png
            if name=='book.zip' and job.book_keys:
                members = [self.jobs[k] for k in job.book_keys]
                if any(member.status not in ('complete','played') for member in members):
                    raise ValueError('整份文稿尚未完成。')
                verified = all(member.status=='complete' for member in members)
                output = BytesIO()
                with ZipFile(output,'w') as bundle:
                    for n,member in enumerate(members,1):
                        bundle.writestr(f'{n:02d}/writing.png',member.result.png)
                        if not verified:
                            continue
                        for i,part in enumerate(member.page.parts,1):
                            bundle.writestr(f'{n:02d}/{i:02d}.ink2',part.payload)
                return output.getvalue()
            if name=='packets.zip' and job.status=='complete' and len(job.page.parts)>1:
                output = BytesIO()
                with ZipFile(output,'w') as bundle:
                    for i,part in enumerate(job.page.parts,1):
                        bundle.writestr(f'{i:02d}.ink2',part.payload)
                return output.getvalue()
            if name=='job.ink2' and job.status=='complete' and job.page.payload:
                return job.page.payload
            raise KeyError(name)

    def close(self):
        with self.lock:
            for job in self.jobs.values():
                job.stop.set()
                job.prepared.set()
            self.changes.notify_all()
        self.live.shutdown(cancel_futures=True)
        self.worker.shutdown(cancel_futures=True)
