"""One local controller. No motion on discovery, calibration or reconnection."""
from dataclasses import dataclass, field, replace
from ipaddress import IPv4Address, IPv4Network
from secrets import randbits
from socket import create_connection
from struct import Struct

from mechanics.pins import packet
from . import wired

HELLO = Struct('<4s4HI')
ACK = Struct('<4sIII')
NETWORKS = tuple(map(IPv4Network, ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','127.0.0.1/32')))
ERRORS = ('正常','任务包错误','急停','触发限位','回零超时','定时异常','通信中断','已取消',
          '作业超时','回程偏差','抬笔反馈异常','行程偏差')


def calibration(values):
    if (not isinstance(values,(tuple,list)) or len(values)!=4 or
        any(type(x) is not int or not lo<=x<=hi for x,(lo,hi) in zip(values,
            [(3900,4250)]*2+[(0,64)]*2))):
        raise ValueError('每 32 mm 的半步须为 3900–4250，反向补偿须为 0–64 整数半步。')
    return tuple(values)


def receive(sock):
    buf = bytearray()
    while len(buf)<16:
        chunk = sock.recv(16-len(buf))
        if not chunk:
            raise ConnectionError
        buf.extend(chunk)
    return buf


@dataclass(frozen=True)
class Machine:
    host: str = ''
    scale: tuple = ()
    calibrated: bool = False
    epoch: int = 0
    transport: str = 'tcp'
    usb_id: str | None = field(default=None,repr=False)

    def info(self):
        return dict(mode='device' if self.host else 'simulation',host=self.host,
                    transport=self.transport if self.host else None,scale=self.scale,calibrated=self.calibrated,epoch=self.epoch)

    def configure(self, data):
        op = data.get('op')
        if op=='disconnect':
            return Machine(epoch=self.epoch+1)
        if op=='calibrate' and self.host:
            scale = calibration(data.get('scale'))
            with self.connect() as sock:
                self.hello(sock,scale)
            return replace(self,scale=scale,calibrated=True,epoch=self.epoch+1)
        if op=='connect':
            transport = data.get('transport','tcp')
            if transport=='usb':
                name = data.get('port')
                target = Machine(host=name,epoch=self.epoch+1,transport='usb',usb_id=wired.identity(name))
            elif transport=='tcp':
                try:
                    ip = IPv4Address(str(data.get('host')))
                    if not any(ip in net for net in NETWORKS):
                        raise ValueError
                except ValueError:
                    raise ValueError('请填写局域网 IPv4 地址，例如 192.168.4.1。') from None
                target = Machine(host=str(ip),epoch=self.epoch+1)
            else:
                raise ValueError('请选择 USB 或 Wi-Fi。')
            with target.connect() as sock:
                return replace(target,scale=target.hello(sock))
        raise ValueError('请先连接控制器。')

    def connect(self):
        if self.transport=='usb':
            return wired.connect(self.host,self.usb_id)
        return create_connection((self.host,9231),timeout=1.25)

    def hello(self,sock,scale=(),job=None):
        if self.transport=='usb':
            request = b'IUW3' if job else b'IUC3' if scale else b'IUP3'
            response = b'IUA3'
        else:
            request = b'IRC3' if scale else b'IRP3'
            response = b'IRA3'
        nonce = job or randbits(32)
        sock.sendall(HELLO.pack(request,*(scale or (0,)*4),nonce))
        magic,*values,echo = HELLO.unpack(receive(sock))
        if magic!=response or echo!=nonce or (scale and tuple(values)!=scale):
            raise ConnectionError
        return calibration(values)

    def write(self, points, control):
        """Poll through terminal acknowledgement. Never retry an ambiguous write."""
        number = randbits(32) or 1
        payload = packet(points,number)
        with self.connect() as sock:
            if control(0,0,False)!=b'?':
                return False
            self.hello(sock,self.scale,number)
            if self.transport=='usb':
                if not sock.upload(payload,number,receive,control):
                    return False
            else:
                if control(0,0,False)!=b'?':
                    return False
                sock.sendall(payload)
            cmd,previous = b'?',0
            while True:
                sock.sendall(cmd)
                magic,echo,index,bits = ACK.unpack(receive(sock))
                state,error = bits&255,(bits>>8)&255
                if (magic!=b'ACK1' or echo!=number or not previous<=index<=len(points)
                        or not 1<=state<=9 or bits>>17):
                    raise ConnectionError
                previous = index
                if state==9 and error==7 and cmd==b'!':
                    return False
                if error or state==9:
                    reason = ERRORS[error] if 0<error<len(ERRORS) else '未知故障'
                    raise ValueError('控制器停止：'+reason+'。请检查纸面与机器。')
                if state==8:
                    if index!=len(points):
                        raise ConnectionError
                    return True
                cmd = control(index,state,bool(bits&65536))
