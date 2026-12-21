"""Native ESP USB Serial/JTAG only. Enumeration never opens a port."""
from contextlib import contextmanager
from struct import Struct

from serial import Serial
from serial.tools import list_ports

USB_ID = (0x303A, 0x1001)
BLOCK = 1024
FRAME = Struct('<4sIII')


def ports():
    try:
        return {p.device:p.serial_number for p in list_ports.comports()
                if (p.vid,p.pid)==USB_ID and p.device}
    except OSError:
        raise ValueError('无法读取 USB 设备列表，请检查系统串口权限。') from None


def identity(name):
    devices = ports()
    if not isinstance(name,str) or name not in devices:
        raise ValueError('未找到原生 USB 口，请检查数据线并重新扫描。')
    return devices[name]


class Wire:
    def __init__(self, port):
        self.port = port

    def recv(self, size):
        return self.port.read(size)

    def sendall(self, data):
        if self.port.write(data)!=len(data):
            raise ConnectionError

    def upload(self, payload, number, receive, control):
        # INK2 header then bounded blocks; no retries after ambiguous delivery.
        size = len(payload)
        if size<=16:
            raise ValueError('书写任务缺少轨迹点。')
        self.sendall(payload[:16])
        for start in range(16,size,BLOCK):
            end = min(start+BLOCK,size)
            self.sendall(payload[start:end])
            magic,echo,offset,token = FRAME.unpack(receive(self))
            if echo!=number or offset!=end:
                raise ConnectionError
            if end<size and (magic!=b'IUD3' or token!=size):
                raise ConnectionError
        if magic!=b'IUR3':
            raise ConnectionError
        # Pause/stop during the upload must not initiate homing.
        go = control(0,0,False)==b'?'
        self.sendall(FRAME.pack(b'IUG3' if go else b'IUX3',number,size,token))
        return go


@contextmanager
def connect(name, expected):
    if identity(name)!=expected:
        raise ValueError('USB 设备已更换，请断开后重新连接并校准。')
    port = Serial(port=None,baudrate=115200,timeout=1.25,write_timeout=1.25,exclusive=True)
    port.dtr = port.rts = False
    port.port = name
    try:
        port.open()
        port.reset_input_buffer()
        yield Wire(port)
    finally:
        port.close()
