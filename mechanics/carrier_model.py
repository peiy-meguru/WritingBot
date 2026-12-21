"""Pressure carriage in local coordinates: bottom face Z=0; pin axis Z=13.9."""
from build123d import Pos
from mechanics.geometry import assembly, CENTER
from mechanics.cad import components


def build():
    cage=[p for p in assembly(0,0,CENTER) if p.group=='cage']
    return Pos(0,0,-83.1)*next(components(cage))[1]


def interfaces():
    return []  # Custom fits: see docs/simulation.md. No catalog standard is applicable.


def checks():
    return [
        {'feature':'height','bbox_z':{'min':24.99,'max':25.01}},
        {'feature':'through sleeve','clear':{'cylinder':10.98,'axis':'z','at':[(0,0)]}},
        {'feature':'pin travel','clear':{'box':(3.8,6.4,2.18),'at':[(-9.6,-.8,13.9)]}},
        {'feature':'front loading aperture','clear':{'box':(14.8,18,18.9),'at':[(0,-2,12.5)]}},
        {'feature':'T slider','material':{'box':(3.9,7.9,24.9),'at':[(13,0,12.5)]},'min_mm3':767},
        {'feature':'rear rib','material':{'box':(5,2,19),'at':[(0,8.8,12.5)]},'min_mm3':189},
    ]
