"""S3 white PETG case. PCB starts at y=0, USB faces -Y. All dimensions in mm."""
from pathlib import Path
from dataclasses import dataclass, replace
from argparse import ArgumentParser
import json
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED
import cadquery as cq
import trimesh

W, H, SEAM = 33.6, 13.4, 11.0  # SEAM is the original roof datum, independent of the rim.
PCB_THICKNESS, TOP = 1.50, 5.20
PCB = TOP-PCB_THICKNESS  # preserve the switch and optics datum
USB_X, USB_Z, BRIDGE = 5.70, TOP+1.60, 9.0
BACK, USB_BACK = 66.20, 7.0  # Fixed rear datums, including the socket keep-out.
PAD_STOP = 5.75
X_LED, Y_LED = -5.14, 18.4
R_LED = (3.35, 5.9, 8.45)
WINDOW_W, WINDOW_L = 6.4, 18.4
SHIELD_Z, POCKET_Z = 6.20, 7.60
# PCB coordinates of the recess behind the RGB emitter.
RELIEF_X, RELIEF_Y = (-9.50,-.90), (20.80,33.00)
RELIEF_Z, RELIEF_RADIUS = 7.80, .45
# Estimated envelopes from the board layout and photo. Heights are design
# allowances, not measurements. X min/max, Y min/max, height above PCB.
POWER_PARTS = {
    'regulator': (-6.55,-2.60,24.90,32.10,2.00),
    'capacitor': (-7.50,-1.65,21.55,24.90,2.00),
    'regulator_pads': (-8.80,-.40,25.30,31.90,.45),
}
BX, BY = 5.44, 28.25
KEY_R, BORE_R, SHOULDER_R = 4.4, 4.5, 4.8
TIP, POST_R, POST = TOP+2.1+.4, 2.75, 3.45
KEY_TOP = TIP+POST+3.35
# Internal keeper fits between the red shield and the rear latch.
A, B, LEFT, RIGHT = BY-5.1, BY+5.85, .35, 14.05
SLACK, SLOPE, FORK_R = .30, .9, 3.55
BUMP = .60
LIP = 14.15
STATIONS = (16, 39)
WALL_X = 14.37
STOP_BACK = 62.05
GUIDE_GAP, GUIDE_WIDTH = .16, 2.4
LATCH_LENGTH = 6.8
POCKET_BOTTOM, POCKET_HEIGHT = 7.20, 1.55
POCKET_TOP = POCKET_BOTTOM+POCKET_HEIGHT
FRONT_GUIDE, REAR_GUIDE = 4.8, 51.5
KEY_Z, KEY_Y, SOCKET_LENGTH = 6.2, 54.8, 4.64
KEY_OUTER, KEY_DX, KEY_DY = 15.39, .23, .20
KEY_LENGTH, LEAD = SOCKET_LENGTH-2*KEY_DY, .55


@dataclass(frozen=True)
class Optics:
    film: float
    band: float
    centre: float
    tip_w: float
    tip_l: float
    deep_shield: bool = False

    @property
    def mask_w(self):
        return round(WINDOW_W-2*self.band, 3)

    @property
    def mask_l(self):
        return round(WINDOW_L-2*self.band, 3)


ORIGINAL = Optics(.60, 1., 4.40, 1.30, 5.20)
NARROW = Optics(.80, .60, 5.40, 1.00, 3.20,deep_shield=True)
FINE = replace(NARROW,band=.40)


@dataclass(frozen=True)
class Front:
    revision: str
    usb_face: float    # PCB edge at 0, towards the cable is negative Y.
    outer: float
    inner: float
    width: float
    sill: float
    flat_rim: bool = False
    ring: bool = False
    optics: Optics = ORIGINAL
    short_lift: bool = False
    power_relief: bool = False

    @property
    def base_revision(self):
        return 'R7' if self.flat_rim else self.revision

    @property
    def rim(self):
        return BRIDGE if self.flat_rim else SEAM

    @property
    def latch_drop(self):
        # Leave 1.05 mm over each snap pocket on the lower rim.
        return .80 if self.flat_rim else 0

    @property
    def keeper_levels(self):
        # Top, bottom and dovetail transition. Pass under the unbroken skirt.
        return (8.80,7.60,8.60) if self.flat_rim else (9.55,7.95,9.15)

    @property
    def length(self):
        return round(BACK-self.outer, 3)

    @property
    def centre(self):
        return round((BACK+self.outer)/2, 3)

    @property
    def lip(self):
        return round(self.inner-self.outer, 3)

    @property
    def height(self):
        return round(BRIDGE-self.sill, 3)


# Keep the shipped R5 rebuildable. R6 follows the measured 2 mm overhang.
R5 = Front('R5', -.50, -.50, -.08, 24.0, USB_Z-4.4/2)
R6 = Front('R6', -2.0, -1.50, -.20, 22.0, 4.80)
R7 = replace(R6,revision='R7',flat_rim=True)
R8 = replace(R7,revision='R8',ring=True,optics=NARROW)
R9 = replace(R8,revision='R9',short_lift=True)
R10 = replace(R9,revision='R10',optics=FINE,power_relief=True)
REVISIONS={p.revision:p for p in (R5,R6,R7,R8,R9,R10)}


def options(preview=False):
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path,nargs='?')
    parser.add_argument('--revision',choices=REVISIONS,default='R5')
    parser.add_argument('--ring',action='store_true',help='Integral light band (optional on R7, standard from R8)')
    parser.add_argument('--dual',action='store_true',help='R10 base with interchangeable ring and full-window lids')
    if preview:
        group=parser.add_mutually_exclusive_group()
        group.add_argument('--products',action='store_true')
        group.add_argument('--website',action='store_true')
    args=parser.parse_args()
    args.front=REVISIONS[args.revision]
    if args.ring:
        if not args.front.flat_rim:
            parser.error('--ring requires --revision R7 or later')
        args.front=replace(args.front,ring=True)
    if args.dual:
        if args.front!=R10 or args.ring or (preview and (args.products or args.website)):
            parser.error('--dual requires --revision R10 and no other variant')
        if args.folder is None:
            args.folder=Path('print-r10-dual')
    if args.folder is None:
        args.folder=Path('print-'+args.revision.lower()+'-ring' if args.front.ring else
                         'print' if args.front==R5 else 'print-'+args.revision.lower())
    return args


def block(w, d, h, x, y, z, r=0):
    a = cq.Workplane("XY").box(w, d, h, centered=(True,True,False))
    if r:
        a = a.edges("|Z").fillet(r)
    return a.translate((x,y,z))


def board(front=R5):
    parts = {
        "pcb":block(27.94,57.15,PCB_THICKNESS,0,57.15/2,PCB),
        "antenna":block(18,6.24,.9,0,60.27,TOP),
        "shield":block(18,19.35,3.1,0,47.475,TOP),
        "rgb":block(5,5,1.6,X_LED,Y_LED,TOP),
    }
    for i,x in enumerate((-USB_X,USB_X)):
        parts[f"usb{i}"]=block(8.8,USB_BACK-front.usb_face,3.2,x,(USB_BACK+front.usb_face)/2,TOP)
    for i,y in enumerate((BY,33.49)):
        parts[f"key{i}"]=block(4.8,3.8,2.1,BX,y,TOP)
    for i,x in enumerate(R_LED):
        parts[f"red{i}"]=block(1.6,2.8,1.3,x,20.15,TOP)
    for i,x in enumerate((-12.7,12.7)):
        parts[f"pad{i}"]=block(1.8,55,.05,x,28.575,TOP)
    if front.power_relief:
        for name,(x0,x1,y0,y1,height) in POWER_PARTS.items():
            parts[name]=block(x1-x0,y1-y0,height,(x0+x1)/2,(y0+y1)/2,TOP)
    return parts


def power_clearance():
    x0,x1=RELIEF_X
    y0,y1=RELIEF_Y
    return block(x1-x0,y1-y0,RELIEF_Z,(x0+x1)/2,(y0+y1)/2,0,RELIEF_RADIUS)


def latch(side,y,front=R5):
    # Keep the insertion ramp, tip projection and base pocket unchanged.
    outline=[(LIP-.12,7.08),(LIP+BUMP,7.80)]
    if front.short_lift:
        # A short land bears on the pocket roof after 0.03 mm of lift.
        # Its root clears the guides' lateral travel. The outer 0.32 mm
        # remains a 45-degree release ramp. Print face down at 0.20 mm.
        shoulder=POCKET_TOP-.03
        end=WALL_X+.06
        outline.extend([(LIP+BUMP,shoulder-(LIP+BUMP-end)),(end,shoulder),
                        (WALL_X-GUIDE_GAP,shoulder),(LIP+.04,shoulder+.20),
                        (LIP-.12,shoulder+.36)])
    else:
        outline.extend([(LIP+BUMP,8.18),(LIP-.12,8.90)])
    return (cq.Workplane("XZ",origin=(0,y+LATCH_LENGTH/2,-front.latch_drop))
            .polyline([(side*x,z) for x,z in outline]).close().extrude(LATCH_LENGTH))


def guide(side,y):
    z=KEY_Z if y==FRONT_GUIDE else 7.6
    width=GUIDE_WIDTH
    return (block(width,6,SEAM-z+.1,side*(WALL_X-GUIDE_GAP-width/2),y,z)
            .faces("<Z").edges().chamfer(.35))


def wing(side):
    # The broad key and rear guide share a root. No separate pegs at the tail.
    inner=WALL_X-GUIDE_GAP-GUIDE_WIDTH
    return (block(KEY_OUTER-inner,KEY_LENGTH,SEAM-KEY_Z+.1,
                  side*(inner+KEY_OUTER)/2,KEY_Y,KEY_Z)
            .faces("<Z").edges().chamfer(LEAD))


def socket(side):
    # Open from the seam. No roof to bridge, and no through-hole on the outside.
    inner,outer=WALL_X-.2,KEY_OUTER+KEY_DX
    return block(outer-inner,SOCKET_LENGTH,SEAM-KEY_Z+.5,
                 side*(inner+outer)/2,KEY_Y,KEY_Z-.3)


def stop(side,front=R5):
    # Keep the original PCB stop and antenna clearance, extend up to the seam.
    return block(4.8,4.6,front.rim-1.55,side*12,STOP_BACK-2.3,1.55)


def nose_split(offset=0):
    # Carry the top edge around both corners, returning to the long seam on
    # the sides. The short ramps allow the full fore/aft play of the keys.
    return span(-W,W,[(-2,BRIDGE),(3.2+offset,BRIDGE),(8.2+offset,SEAM),
                      (8.2+offset,H+1),(-2,H+1)])


def base(front=R5):
    tray=block(W,front.length,front.rim,0,front.centre,0,3.4).faces("<Z").edges().chamfer(.6)
    tray=tray.cut(block(28.74,63,11,0,32.75,1.6,.8))
    # The PCB can drop in vertically. A full-depth rail below the board carries
    # the thin front lip. The upper edge of the single slot prints on the lid.
    tray=tray.cut(block(28.74,3,10,0,front.inner+1.5,PCB-.20))
    slot_start,slot_end=front.outer-1,2.5
    slot=block(front.width,slot_end-slot_start,10,0,(slot_start+slot_end)/2,front.sill)
    tray=tray.cut(slot)
    if not front.flat_rim:
        tray=tray.cut(nose_split(.25))
    for side in (-1,1):
        for y in STATIONS:
            tray=tray.union(block(2.4,8,PCB-1.55,side*13.35,y,1.55))
            tray=tray.cut(block(.92,7.3,POCKET_HEIGHT,side*14.59,y,POCKET_BOTTOM-front.latch_drop))
        # Horizontal stops support the board, not the antenna, on cable insertion.
        tray=tray.union(stop(side,front)).cut(socket(side))
        if not front.flat_rim:
            tray=tray.cut(block(1.55,10,2,side*16.45,28,10.2,.7))
    return tray


def slot_wire(w,length,z):
    return (cq.Workplane("XY",origin=(X_LED,Y_LED,z))
            .slot2D(length,w,90).val())


def centre_mask(optics=ORIGINAL):
    # The outside remains smooth. Printed face down, each layer is smaller
    # than its support and the mask narrows towards the LED, leaving the rays
    # from the centre of the package to both ends of the light band clear.
    return cq.Solid.makeLoft([slot_wire(optics.tip_w,optics.tip_l,H-optics.centre),
                              slot_wire(optics.mask_w,optics.mask_l,H-optics.film)],ruled=True)


def cylinder(r,z0,z1):
    return cq.Workplane("XY",origin=(BX,BY,z0)).circle(r).extrude(z1-z0)


def button():
    # The B cap and chamfer are unchanged. Its post compensates for the taller roof.
    shoulder=TIP+POST
    taper=cq.Solid.makeCone(SHOULDER_R,KEY_R,SHOULDER_R-KEY_R,
                            cq.Vector(BX,BY,shoulder+.4))
    cap=cylinder(KEY_R,shoulder+.4,KEY_TOP).faces(">Z").edges().chamfer(.2)
    return (cap.union(cq.Workplane().newObject([taper]))
            .union(cylinder(SHOULDER_R,shoulder,shoulder+.4))
            .union(cylinder(POST_R,TIP,shoulder+.05)))


def span(x0,x1,yz):
    return cq.Workplane("YZ",origin=(x0,0,0)).polyline(yz).close().extrude(x1-x0)


def keeper(front=R5):
    # Sloped edges narrow towards the PCB. The open end enters first from +X.
    HIGH,LOW,KNEE=front.keeper_levels
    run=(KNEE-LOW)*SLOPE
    slide=span(LEFT,RIGHT,[(A,HIGH),(B,HIGH),(B,KNEE),(B-run,LOW),(A+run,LOW),(A,KNEE)])
    cut=block(BX-LEFT+1,2*FORK_R,3,(LEFT+BX-1)/2,BY,LOW-.3)
    slide=slide.cut(cylinder(FORK_R,LOW-.3,HIGH+.3)).cut(cut)
    if front.flat_rim:
        # Free the underside above RST, including the keeper's lateral play.
        slide=slide.cut(block(6.6,5,1,BX,33.50,7))
    return slide


def button_guide(lid,front=R5):
    HIGH,LOW,KNEE=front.keeper_levels
    ceiling=HIGH+.35
    # The cylindrical pocket guides the cap. The open lateral channel stays internal.
    wall=block(13.1,B-A+3.6,SEAM-ceiling+.1,BX,(A+B)/2,ceiling,1.2)
    lid=lid.union(wall)
    for edge,sign,floor in [(A,1,7.05),(B,-1,7.85)]:
        face=edge-sign*SLACK
        outer=face-sign*1.6
        inner=face+sign*1.6
        toe=edge+sign*(KNEE-floor)*SLOPE
        rail=span(-1.7,12.15,[(outer,SEAM+.1),(inner,SEAM+.1),(inner,ceiling),
                         (face,ceiling),(face,KNEE+SLACK/SLOPE),(toe,floor),(outer,floor)])
        lid=lid.union(rail)
    lid=lid.union(block(1.4,B-A+1.2,SEAM-LOW+.1,LEFT-SLACK-.7,(A+B)/2,LOW))
    # The face has just one round opening. An entry chamfer compensates for first-layer spread.
    lid=lid.cut(cylinder(5.30,0,H-1.4)).cut(cylinder(BORE_R,0,H+1))
    bevel=cq.Solid.makeCone(BORE_R,BORE_R+.17,.17,cq.Vector(BX,BY,H-.15))
    return lid.cut(cq.Workplane().newObject([bevel]))


# Match the LightSmart Net Lights controller B cover, using the PCB as datum.
ENGRAVING = .8
LABELS = (('LightSmart',4.0,0,5.0),('PAIR',3.8,BX-2,BY+10),('HOLD',3.2,BX-2,BY+14))


def lettering():
    for label,size,x,y in LABELS:
        glyphs=cq.Workplane('XY').text(label,size,ENGRAVING+.1,font='Arial',kind='bold',combine=False)
        yield glyphs.translate((x,y,H-ENGRAVING))


def cover(front=R5):
    lid=block(W,front.length,H-SEAM,0,front.centre,SEAM,3.4).faces(">Z").edges().chamfer(.6)
    nose=block(W,front.length,SEAM-BRIDGE+.1,0,front.centre,BRIDGE,3.4)
    if front.flat_rim:
        # One level skirt continues from the USB brow around both sides and the tail.
        nose=nose.cut(block(29.8,62.8,4,0,32.85,BRIDGE-.1,1.5))
    else:
        nose=nose.intersect(nose_split()).cut(block(28.74,10,4,0,6.45,BRIDGE-.1))
    lid=lid.union(nose)
    # Back the logo above the plugs. Block the line of sight to the power LED
    # inside the enclosure without introducing a partition between the sockets.
    lid=lid.union(block(22.8,6.25,1.65,0,4.48,SEAM-1.55,.7))
    lid=lid.union(block(12.2,1.6,5.25,4.85,12.4,5.85,.35))
    for side in (-1,1):
        for y in (FRONT_GUIDE,REAR_GUIDE):
            lid=lid.union(guide(side,y))
        lid=lid.union(wing(side))
        for y in STATIONS:
            lid=lid.union(block(1.6,9,SEAM-PAD_STOP+.1,side*(LIP-.8),y,PAD_STOP))
            lid=lid.union(latch(side,y,front))
        # Light traps inside the joint. Leave both the sliding keeper and the
        # four cantilevers unobstructed.
        for y0,y1 in [(7.65,11.24),(20.72,34.24 if side<0 else 22.4),(43.75,48.8)]:
            lid=lid.union(block(1.15,y1-y0,1.9+SEAM-front.rim,side*13.44,(y0+y1)/2,front.rim-1.8))
    # Opaque footprint and separator; respect the keys and both USB shells.
    lid=lid.union(block(12.3,10.6,4.1,4.85,17.55,7,.8))
    # Baffle between the power LED and the button pocket.
    lid=lid.union(block(11.7,.8,4.6,4.85,22.45,6.5))
    lid=lid.union(block(10.7,21.2,3.75,-5.90,Y_LED,7.35,2.6))
    lid=lid.union(block(1.5,11.6,4.6,-.72,18.8,6.5))
    optics=front.optics
    if optics.deep_shield:
        # A single skirt reaches below the LED's emitting plane. Back the small
        # gap behind the engraved logo without lowering the USB clearance.
        # At the front end the extra 0.15 mm accommodates the slicer's wall
        # paths, leaving 0.15 mm behind a fully shifted USB socket.
        y0,y1=7.65,30.40
        lid=lid.union(block(11.2,y1-y0,SEAM+.1-SHIELD_Z,-5.90,(y0+y1)/2,SHIELD_Z,1.8))
        lid=lid.union(block(11,2.5,1.65,-5.9,7.8,SEAM-1.55,.5))
        # Widen just the mouth: allow board play and leave the upper slot intact.
        lid=lid.cut(block(7.6,8.,POCKET_Z,X_LED,Y_LED,0,.7))
    # The outer surface is placed on the bed. No bridge across the light band.
    chamber=cq.Solid.extrudeLinear(slot_wire(WINDOW_W,WINDOW_L,H-optics.film),[],cq.Vector(0,0,-H))
    lid=lid.cut(chamber)
    if front.ring:
        lid=lid.union(cq.Workplane().newObject([centre_mask(optics)]))
    lid=button_guide(lid,front)
    if front.power_relief:
        # Cut last so the rail's unused end cannot grow back over the capacitor.
        lid=lid.cut(power_clearance())
    for label in lettering():
        lid=lid.cut(label)
    return lid


def is_clear(a,b):
    return a.intersect(b).val().Volume()<1e-6


def reverse(p,front=R5):
    Y=front.centre
    return p.rotate((0,Y,0),(0,Y,1),180)


def check_orientation(tray,lid,key,slide,ref,front):
    Y=front.centre
    for side in (-1,1):
        assert is_clear(wing(side).translate((side*(KEY_DX-.01),0,0)),tray)
        assert not is_clear(wing(side).translate((side*(KEY_DX+.01),0,0)),tray)
        assert is_clear(wing(side).translate((0,0,-.29)),tray)
        assert not is_clear(wing(side).translate((0,0,-.31)),tray)
        for d in (-1,1):
            assert is_clear(wing(side).translate((0,d*(KEY_DY-.01),0)),tray)
            assert not is_clear(wing(side).translate((0,d*(KEY_DY+.01),0)),tray)
    assert W/2-KEY_OUTER-KEY_DX>=1.17
    # Both ends must engage before any tooth.
    inv_lid=reverse(lid,front)
    gap=front.rim-KEY_Z
    assert is_clear(inv_lid.translate((0,0,gap+.01)),tray)
    first=inv_lid.translate((0,0,gap-.01)).intersect(tray).solids().vals()
    assert len(first)==4 and sum(s.Center().y<Y for s in first)==2
    for side in (-1,1):
        for feature,obstacle in [(reverse(guide(-side,FRONT_GUIDE),front),stop(side,front)),(reverse(wing(-side),front),tray)]:
            assert is_clear(feature.translate((0,0,gap+.01)),obstacle)
            for dx in (-.30,0,.30):
                for dy in (-1,0,1):
                    assert not is_clear(feature.translate((dx,dy,gap-.01)),obstacle)
    for p in (lid,key,slide):
        inv=reverse(p,front).translate((0,0,gap))
        for name,q in ref.items():
            assert is_clear(inv,q),("reverse",name)
    # Tilt the cover about its centre. At 0.15 mm past the lowest key's nominal
    # contact the empty tray must block it while all electronics remain clear.
    assembly=cq.Compound.makeCompound([reverse(p,front).val() for p in (lid,key,slide)])
    keys=cq.Compound.makeCompound([reverse(p,front).val() for side in (-1,1)
                                  for p in (guide(side,FRONT_GUIDE),wing(side))])
    count=0
    for pitch in (-8,-4,0,4,8):
        for roll in (-3,0,3):
            def pose(s):
                return (s.rotate((0,Y,SEAM),(1,Y,SEAM),pitch)
                         .rotate((0,Y,SEAM),(0,Y+1,SEAM),roll))
            posed=pose(assembly)
            tilted_keys=pose(keys)
            height=front.rim-.15-tilted_keys.BoundingBox().zmin
            raised=posed.translate((0,0,height))
            assert all(raised.intersect(p.val()).Volume()<1e-6 for p in ref.values()),(pitch,roll)
            assert tilted_keys.translate((0,0,height)).intersect(tray.val()).Volume()>.001,(pitch,roll)
            count+=1
    return dict(stops=2,wings=2,first_contact_count=len(first),
                reverse_block_gap_mm=round(gap,2),
                pocket_outer_clearance_mm=KEY_DX,pocket_end_clearance_mm=KEY_DY,
                pocket_floor_clearance_mm=.3,wall_remaining_mm=round(W/2-KEY_OUTER-KEY_DX,2),
                reversed_angles_checked=count,physical_fit=False)


def check(tray,lid,key,slide,front=R5):
    ref=board(front)
    HIGH,LOW,KNEE=front.keeper_levels
    parts=(tray,lid,key,slide)
    for i,p in enumerate(parts):
        assert p.val().isValid() and len(p.solids().vals())==1
        for q in parts[i+1:]:
            assert is_clear(p,q),("overlap",i)
    # The board drops through the top of the tray; the lid lowers from above.
    for name,p in ref.items():
        b=p.val().BoundingBox()
        above=block(b.xlen,b.ylen,15,b.center.x,b.center.y,b.zmin)
        below=block(b.xlen,b.ylen,b.zmax,b.center.x,b.center.y,0)
        assert is_clear(tray,above),("tray",name)
        assert all(is_clear(p,below) for p in (lid,key,slide)),("lid assembly",name)
    rear_play=round(STOP_BACK-4.6-57.15,3)
    proud_usb=round(front.outer-front.usb_face,3)
    for part in (tray,lid):
        bounds=part.val().BoundingBox()
        assert abs(bounds.ymin-front.outer)<1e-5 and abs(bounds.ymax-BACK)<1e-5
    for i,x in enumerate((-USB_X,USB_X)):
        shell=ref[f'usb{i}']
        assert abs(shell.val().BoundingBox().ymin-front.usb_face)<1e-5
        if front.optics.deep_shield:
            for dx in (-.56,.56):
                assert is_clear(lid,shell.translate((dx,rear_play+KEY_DY,.50)))
        for dx in (-.40,.40):
            for dz in (-.30,.30,.50):
                fit=shell.translate((dx,0,dz))
                assert is_clear(tray,fit) and is_clear(lid,fit)
        plug=block(13.6,12,7.8,x,front.usb_face-6,USB_Z-3.9)
        assert is_clear(tray,plug) and is_clear(lid,plug)
        if front!=R5:
            # A fully seated cable pushes the PCB against both rear stops.
            # Even with the lid slid all the way forward, its face clears the shoulder.
            assert round(proud_usb-rear_play-KEY_DY,3)>=0
            seated=plug.translate((0,rear_play,0))
            assert is_clear(tray,seated) and is_clear(lid.translate((0,-KEY_DY,0)),seated)
    # All the way across the opening, not just at sample points.
    for part,z0,z1 in [(tray,1,front.sill),(lid,BRIDGE,SEAM)]:
        web=block(front.width,front.lip,z1-z0,0,(front.inner+front.outer)/2,z0)
        assert web.cut(part).val().Volume()<1e-6
    # The fascia ends at y=1.45. Further inside, R5 intentionally has side
    # guides at y=1.8. Socket clearance behind the fascia is checked above.
    end=1.49 if front==R5 else 2.0
    free=block(front.width-.02,end-front.outer,front.height-.02,0,(end+front.outer)/2,front.sill+.01)
    assert is_clear(tray,free) and is_clear(lid,free)
    # No vertical split or slots on the front, including above the two jambs.
    fascia=block(26.7,front.lip,SEAM-BRIDGE,0,(front.inner+front.outer)/2,BRIDGE)
    assert fascia.cut(lid).val().Volume()<1e-6
    assert abs(PCB+1.5-TOP)<1e-6
    for name,p in ref.items():
        if name.startswith('pad'):
            assert is_clear(lid,p.translate((0,0,.49)))
            assert not is_clear(lid,p.translate((0,0,.51)))
    def depth(x,y):
        chunks=lid.intersect(block(.2,.2,H,x,y,0)).solids().vals()
        return round(max(chunks,key=lambda s:s.BoundingBox().zmax).Volume()/.04,3)
    assert all(depth(x,20.15)==6.4 for x in R_LED)
    optics=front.optics
    film=optics.film
    assert depth(-.72,20.15)==(7.2 if optics.deep_shield else 6.9)
    # Verify both the entire flat inner face and the solid film to the exterior.
    window=slot_wire(WINDOW_W,WINDOW_L,H-film)
    sheet=cq.Solid.extrudeLinear(window,[],cq.Vector(0,0,film))
    assert sheet.cut(lid.val()).Volume()<1e-6
    inner=[slot_wire(optics.mask_w,optics.mask_l,H-film)] if front.ring else []
    aperture=cq.Solid.extrudeLinear(window,inner,cq.Vector(0,0,-H))
    assert aperture.intersect(lid.val()).Volume()<1e-6
    flats=[face for face in lid.val().Faces() if face.geomType()=="PLANE"
           and abs(face.Center().z-(H-film))<1e-6 and face.normalAt().z<-.9999]
    assert len(flats)==1 and len(flats[0].Wires())==1+len(inner)
    assert abs(flats[0].Area()-aperture.Volume()/H)<1e-5
    if front.ring:
        assert round((WINDOW_L-optics.mask_l)/2,4)==round((WINDOW_W-optics.mask_w)/2,4)==optics.band
        assert abs((WINDOW_L-WINDOW_W)-(optics.mask_l-optics.mask_w))<1e-6
        assert centre_mask(optics).cut(lid.val()).Volume()<1e-6
        assert depth(X_LED,Y_LED)==optics.centre
        dx,dy=(WINDOW_W-optics.band)/2,(WINDOW_L-optics.band)/2
        assert all(depth(X_LED+x,Y_LED+y)==film for x in (-dx,dx) for y in (-6,-3,0,3,6))
        assert all(depth(X_LED,Y_LED+y)==film for y in (-dy,dy))
        emitter=ref['rgb'].val().BoundingBox().zmax
        assert H-optics.centre-emitter>(1.19 if optics.deep_shield else 2.19)
        if optics.deep_shield:
            assert SHIELD_Z<emitter and round(H-SHIELD_Z,2)==7.20
            # The tip fits inside the projection of the inner edge from the LED centre.
            ratio=(H-optics.centre-emitter)/(H-film-emitter)
            assert optics.tip_w<ratio*optics.mask_w and optics.tip_l<ratio*optics.mask_l
            for dx,dy in ((-4.3,0),(4.3,0),(0,-9.9)):
                assert depth(X_LED+dx,Y_LED+dy)==7.20
            if front.power_relief:
                assert is_clear(lid,power_clearance())
                assert RELIEF_X[1]<LEFT-SLACK and RELIEF_Z<H-optics.centre
                # Both side screens and the opaque roof around the rear arc.
                for x in (-10.2,-.60):
                    assert depth(x,24.9)==7.20
                for x,y in ((X_LED,28.3),(-8.9,24.9),(-1.4,24.9),(-1.4,22.4)):
                    assert depth(x,y)==round(H-RELIEF_Z,2)
                # Sweep the whole tolerance box, not just the nominal PCB.
                for name,(x0,x1,y0,y1,height) in POWER_PARTS.items():
                    dx,dy=.56,.40
                    sweep=block(x1-x0+2*dx,y1-y0+2*dy,height+.5,(x0+x1)/2,(y0+y1)/2,TOP)
                    assert all(is_clear(p,sweep) for p in (lid,key,slide)),name
            else:
                for dx,dy in ((0,9.9),(-4.3,6.5),(4.3,6.5)):
                    assert depth(X_LED+dx,Y_LED+dy)==7.20
            assert depth(X_LED+4.3,Y_LED-6.5)==7.55  # Existing cross baffle.
            # Includes board play, cover movement and 0.5 mm extra LED height.
            assert is_clear(lid,block(6.6,6.4,2.1,X_LED,Y_LED,TOP))
    else:
        assert all(depth(X_LED+x,Y_LED+y)==film for x in (-2,0,2) for y in (-8,-5,0,5,8))
    # Rigid fit checks, distinct from the elastic snap-in and real print tolerances.
    # Both former tab positions and the strip across the antenna are entirely flat.
    assert is_clear(lid,block(27.6,6,SEAM,0,61,0) if front.flat_rim else block(W,10,SEAM,0,63,0))
    if front.flat_rim:
        # The outermost 1 mm of the perimeter is solid above and below the
        # joint everywhere except the common USB cutout. No pry slots or ramps.
        ring=block(W,front.length,1,0,front.centre,front.rim-1,3.4)
        ring=ring.cut(block(W-2,front.length-2,2,0,front.centre,front.rim-1.5,2.4))
        assert abs(tray.val().BoundingBox().zmax-front.rim)<1e-5
        assert ring.translate((0,0,1)).cut(lid).val().Volume()<1e-6
        ring=ring.cut(block(front.width,5,2,0,0,front.rim-1.5))
        assert ring.cut(tray).val().Volume()<1e-6
        assert front.rim-(POCKET_TOP-front.latch_drop)>=1
    # Measure the actual portion of the tooth extending past the inner wall.
    tip=latch(1,STATIONS[0],front).intersect(block(2,8,H,WALL_X+1,STATIONS[0],0))
    lift=round(POCKET_TOP-front.latch_drop-tip.val().BoundingBox().zmax,3)
    assert lift==(.03 if front.short_lift else .19)
    # Check the full lid's travel in the sockets, including the entry ramps.
    for d in (-1,1):
        assert is_clear(lid.translate((0,d*(KEY_DY-.01),0)),tray)
        assert not is_clear(lid.translate((0,d*(KEY_DY+.01),0)),tray)
        assert is_clear(lid.translate((0,d*.45,front.rim-KEY_Z-.20)),tray)
    for side in (-1,1):
        assert depth(side*11.8,63.15)==2.4
        assert wing(side).intersect(guide(side,REAR_GUIDE)).val().Volume()>12
        for dy in (-1,1):
            assert is_clear(lid.translate((side*.15,dy*.18,0)),tray)
        for y in (FRONT_GUIDE,REAR_GUIDE):
            assert not is_clear(guide(side,y).translate((side*.18,0,0)),tray)
        for y in STATIONS:
            tooth=latch(side,y,front)
            assert is_clear(tooth.translate((0,0,lift-.01)),tray)
            assert not is_clear(tooth.translate((0,0,lift+.01)),tray)
            assert not is_clear(tooth.translate((0,0,.20)),tray)
    assert is_clear(lid.translate((0,0,lift-.01)),tray)
    assert not is_clear(lid.translate((0,0,lift+.01)),tray)
    assert not is_clear(lid.translate((0,0,.20)),tray)
    # Nominal axial travel: 0.40 free + 0.20 assumed switch stroke.
    gap=round(TIP-ref['key0'].val().BoundingBox().zmax,3)
    # Vertical insertion of the loose key, then lateral insertion of the fork.
    assert gap==.4 and depth(BX,BY+17)==2.4 and depth(BX,22.45)==6.9
    assert is_clear(lid,cylinder(BORE_R,0,H+1))
    for offset in (0,1,3,5,8,12):
        assert is_clear(lid,key.translate((0,0,-offset)))
    for x in (0,.30,1,3,5,7,10,13,17,21):
        moved=slide.translate((x,0,0))
        assert is_clear(moved,key) and is_clear(moved,lid),("slide",x)
    for dx,dy,dz in [(-.25,0,0),(.28,0,0),(0,0,.3),(0,.18,.25),(0,-.18,.25)]:
        moved=slide.translate((dx,dy,dz))
        assert is_clear(moved,key) and is_clear(moved,lid)
    # A rigid shoulder cannot leave through the bore or drop through the keeper.
    assert is_clear(key.translate((0,0,.14)),lid)
    assert not is_clear(key.translate((0,0,.17)),lid)
    assert not is_clear(key.translate((0,0,HIGH-(TIP+POST)-.05)),slide)
    assert not is_clear(slide.translate((.36,0,0)),tray)
    assert not is_clear(slide.translate((-.36,0,0)),lid)
    assert not is_clear(slide.translate((0,0,-.05)),lid)
    rst_gap=round((8.0 if front.flat_rim else LOW)-TOP-2.1,3)
    if front.flat_rim:
        assert abs(front.rim-HIGH-.2)<1e-6
        for dx in (-.30,.32):
            for dy in (-.3,.3):
                moved=slide.translate((dx,dy,0))
                assert is_clear(moved,ref["key1"].translate((0,0,rst_gap-.01)))
                assert not is_clear(moved,ref["key1"].translate((0,0,rst_gap+.01)))
        assert is_clear(lid,ref["key1"].translate((0,0,.50)))
    assert is_clear(key.translate((0,0,-.39)),ref["key0"])
    assert not is_clear(key.translate((0,0,-.41)),ref["key0"])
    for travel in (0,.2,.4,.6,.7):
        pressed=key.translate((0,0,-travel))
        assert is_clear(pressed,lid) and is_clear(pressed,slide)
        assert is_clear(pressed,ref["key1"])
    # The two switches have separate moving caps. RST never enters the button's path.
    for dx in (-.5,0,.5):
        for dy in (-.5,0,.5):
            shifted=key.translate((dx,dy,-.6))
            assert not is_clear(shifted,block(2.2,1.8,.3,BX,BY,TOP+1.8))
            assert all(is_clear(shifted,p) for k,p in ref.items() if k!="key0")
    # Verify the openings stop exactly 0.8 mm below the face.
    face=block(11,22,1.39,BX,BY+5.5,H-1.39).cut(cylinder(BORE_R+.16,0,H+1))
    for glyphs in lettering():
        face=face.cut(glyphs)
        assert is_clear(lid,glyphs)
        assert not is_clear(lid,glyphs.translate((0,0,-.02)))
    assert face.cut(lid).val().Volume()<1e-6
    proud=round(KEY_TOP-H,3)
    assert proud==1.1 and round(proud-gap-.2,3)==.5
    return dict(button=dict(x=BX,y=BY,boot_rest_gap_mm=gap,nominal_switch_stroke_mm=.2,
                cap_diameter_mm=KEY_R*2,guide_diameter_mm=BORE_R*2,shoulder_diameter_mm=SHOULDER_R*2,
                post_diameter_mm=POST_R*2,post_length_mm=POST,height_mm=round(KEY_TOP-TIP,3),
                nominal_projection_mm=proud,projection_on_contact_mm=round(proud-gap,3),
                projection_at_stroke_mm=round(proud-gap-.2,3),max_projection_mm=round(proud+.15,3),
                keeper_rst_clearance_mm=rst_gap,keeper_thickness_mm=round(HIGH-LOW,2),
                keeper_entry_gap_mm=round(front.rim-HIGH,2),force_measured=False),
                size_mm=[W,front.length,H],pcb_proxies=len(ref),hard_intersections=0,
                rear_stop_gap=rear_play,usb_plug_envelope_mm=[13.6,7.8],
                pcb_thickness_mm=PCB_THICKNESS,underside_clearance_mm=round(PCB-1.6,2),
                pad_clearance_mm=round(PAD_STOP-TOP-.05,2),labels=LABELS,engraving_mm=ENGRAVING,
                port_centres_x_mm=[-USB_X,USB_X],port_centre_z_mm=round(USB_Z,2),opening_mm=[front.width,front.height],
                usb_overhang_mm=-front.usb_face,usb_projection_mm=proud_usb,usb_setback_mm=0,
                pcb_front_clearance_mm=-front.inner,front_lip_mm=front.lip,shared_slot=True,continuous_front_edge=True,
                usb_side_clearance_mm=round(front.width/2-USB_X-4.4,2),
                usb_bottom_clearance_mm=round(TOP-front.sill,2),usb_top_clearance_mm=round(BRIDGE-TOP-3.2,2),
                usb_worst_case_shoulder_clearance_mm=round(proud_usb-rear_play-KEY_DY,3),
                revision="S3-"+front.revision,base_revision="S3-"+front.base_revision,
                flat_rim=front.flat_rim,side_pry_slots=0 if front.flat_rim else 2,
                rim_z_mm=front.rim,side_ramps=0 if front.flat_rim else 2,
                latch_pocket_roof_mm=round(front.rim-(POCKET_TOP-front.latch_drop),2),
                orientation=check_orientation(tray,lid,key,slide,ref,front),
                snap_interference_during_assembly_mm=round(LIP+BUMP-WALL_X,2),
                fit=dict(tabs=0,flat_tail_start_y_mm=58,guide_width_mm=GUIDE_WIDTH,
                         key_root_mm=[round(KEY_OUTER-WALL_X+GUIDE_GAP+GUIDE_WIDTH,2),round(KEY_LENGTH,2)],
                         key_lead_mm=LEAD,key_socket_length_mm=SOCKET_LENGTH,
                         longitudinal_clearance_per_side_mm=KEY_DY,
                         lateral_clearance_per_side_mm=GUIDE_GAP,side_guides=4,
                         latches=4,latch_length_mm=LATCH_LENGTH,
                         rigid_lift_before_contact_mm=lift,
                         snap_force_measured=False),
                flat_window=True,inner_plane_area_mm2=round(flats[0].Area(),2),
                ring_width_mm=optics.band if front.ring else None,
                mask_footprint_mm=[optics.mask_l,optics.mask_w] if front.ring else None,
                mask_led_clearance_mm=round(H-optics.centre-TOP-1.6,2) if front.ring else None,
                red_cover_mm=depth(5.9,20.15),window_mm=[WINDOW_L,WINDOW_W,film],
                centre_mm=depth(X_LED,Y_LED),window_area_mm2=round(flats[0].Area(),2),
                physical_fit=False,optics_tested=False)


def plate(path,objects,front=R5):
    root=ET.Element('model',{'unit':'millimeter','xml:lang':'en-US',
        'xmlns':'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'})
    resources=ET.SubElement(root,'resources')
    build=ET.SubElement(root,'build')
    settings=ET.Element('config')
    positions={"01_base":(106,128),"02_lid":(149,128),"03_button":(189,115),"04_keeper":(189,141)}
    if '05_full_lid' in objects:
        positions={"01_base":(76,128),"02_lid":(119,128),"05_full_lid":(162,128),
                   "03_button":(202,115),"04_keeper":(202,141)}
    for i,(name,m) in enumerate(objects.items(),1):
        obj=ET.SubElement(resources,'object',id=str(i),type='model',name=name)
        mesh=ET.SubElement(obj,'mesh')
        vertices=ET.SubElement(mesh,'vertices')
        for x,y,z in m.vertices:
            ET.SubElement(vertices,'vertex',x=f'{x:.9f}',y=f'{y:.9f}',z=f'{max(0,z):.9f}')
        faces=ET.SubElement(mesh,'triangles')
        for a,b,c in m.faces:
            ET.SubElement(faces,'triangle',v1=str(a),v2=str(b),v3=str(c))
        x,y=positions[name]
        ET.SubElement(build,'item',objectid=str(i),transform=f'1 0 0 0 1 0 0 0 1 {x} {y} 0')
        cfg=ET.SubElement(settings,'object',id=str(i))
        ET.SubElement(cfg,'metadata',key='name',value=name)
        if name=='01_base':
            # Retain the edge in front of the PCB below the shared opening.
            ET.SubElement(cfg,'metadata',key='detect_thin_wall',value='1')
            ET.SubElement(cfg,'metadata',key='bottom_shell_layers',value='8')
            ET.SubElement(cfg,'metadata',key='bottom_shell_thickness',value='1.6')
        # Solid white PETG at the light shield and through the cap and post.
        if name in ('02_lid','05_full_lid','03_button'):
            layers=36 if name!='03_button' and front.optics.deep_shield else 35
            ET.SubElement(cfg,'metadata',key='bottom_shell_layers',value=str(layers))
            ET.SubElement(cfg,'metadata',key='bottom_shell_thickness',value=f'{layers/5:g}')
    with ZipFile(path,'w',compression=ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="config" ContentType="application/xml"/><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="r1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        for file,doc in [('3D/3dmodel.model',root),('Metadata/model_settings.config',settings)]:
            z.writestr(file,ET.tostring(doc,encoding='utf-8',xml_declaration=True))
    with ZipFile(path) as z:
        assert z.testzip() is None
        doc=ET.fromstring(z.read("3D/3dmodel.model"))
    assert len(doc.find("{*}build"))==len(objects)
    boxes=[]
    for node,item in zip(doc.find("{*}resources"),doc.find("{*}build"),strict=True):
        assert node.attrib["id"]==item.attrib["objectid"]
        pts=[[float(v.attrib[a]) for a in ("x","y","z")] for v in node.findall(".//{*}vertex")]
        tris=[[int(v.attrib[a]) for a in ("v1","v2","v3")] for v in node.findall(".//{*}triangle")]
        m=trimesh.Trimesh(vertices=pts,faces=tris,process=False)
        orig=objects[node.attrib["name"]]
        assert m.is_volume and (m.faces==orig.faces).all() and abs(m.vertices-orig.vertices).max()<1e-6
        tr=list(map(float,item.attrib["transform"].split()))
        assert tr[:9]==[1,0,0,0,1,0,0,0,1] and tr[-1]==0
        boxes.append(m.apply_translation(tr[9:]).bounds)
    for i,b in enumerate(boxes):
        assert abs(b[0,2])<1e-5
        for c in boxes[i+1:]:
            assert any(max(c[0,k]-b[1,k],b[0,k]-c[1,k])>9 for k in (0,1))


def single_body(m):
    neighbours=[set() for _ in m.vertices]
    for a,b in m.edges:
        neighbours[a].add(b)
        neighbours[b].add(a)
    todo=[0]
    seen=set()
    while todo:
        v=todo.pop()
        if v not in seen:
            seen.add(v)
            todo.extend(neighbours[v]-seen)
    return len(seen)==len(neighbours)


def full_window_lid(front,ring_lid):
    # Same mating geometry and component recess as the checked ring lid.
    # Only remove the central optical mask. Verify the entire flat window.
    lid=cover(replace(front,ring=False))
    film=front.optics.film
    window=slot_wire(WINDOW_W,WINDOW_L,H-film)
    sheet=cq.Solid.extrudeLinear(window,[],cq.Vector(0,0,film))
    cavity=cq.Solid.extrudeLinear(window,[],cq.Vector(0,0,-H))
    assert lid.val().isValid() and len(lid.solids().vals())==1
    assert sheet.cut(lid.val()).Volume()<1e-6
    assert cavity.intersect(lid.val()).Volume()<1e-6
    assert is_clear(lid,power_clearance())
    # The new lid is a subset of the assembled ring lid. Prove the only
    # difference is the mask so all contacts, guides and teeth remain intact.
    assert lid.cut(ring_lid).val().Volume()<1e-6
    assert abs(ring_lid.val().Volume()-lid.val().Volume()-centre_mask(front.optics).Volume())<1e-5
    return lid,dict(window_mm=[WINDOW_L,WINDOW_W,film],window_area_mm2=round(sheet.Volume()/film,2),
                    centre_mask=False,identical_outside_window=True,physical_fit=False)


def export(folder,front=R5,*,dual=False):
    if dual and front!=R10:
        raise ValueError("The dual plate uses the R10 mating and optical geometry.")
    folder.mkdir(exist_ok=True,parents=True)
    prior=folder/'inspection.json'
    if prior.is_file():
        history=json.loads(prior.read_text(encoding='utf-8-sig'))
        if (history['revision']!='S3-'+front.revision or bool(history.get('ring_width_mm'))!=front.ring
                or ('05_full_lid' in history)!=dual):
            raise ValueError("Choose a separate folder for each lid and revision.")
    tray,lid,key,slide=base(front),cover(front),button(),keeper(front)
    rep=check(tray,lid,key,slide,front)
    if front.optics.deep_shield:
        rep['light_shield']=dict(depth_mm=round(H-SHIELD_Z,2),board_gap_mm=round(SHIELD_Z-TOP,2),
                                 led_mouth_mm=[7.6,8.0,round(POCKET_Z-SHIELD_Z,2)],solid_layers=36)
    if front.power_relief:
        rep['power_relief']=dict(x_mm=RELIEF_X,y_mm=RELIEF_Y,radius_mm=RELIEF_RADIUS,
            clearance_from_pcb_mm=round(RELIEF_Z-TOP,2),shield_depth_at_rear_arc_mm=round(H-RELIEF_Z,2),
            assumed_packages_x0_x1_y0_y1_height_mm=POWER_PARTS,heights_measured=False,
            checked_xy_play_mm=[.56,.40],checked_upward_play_mm=.5)
    meshes={}
    parts={"01_base":tray,"02_lid":lid}
    if dual:
        parts['05_full_lid'],rep['full_window']=full_window_lid(front,lid)
    parts.update({"03_button":key,"04_keeper":slide})
    for name,part in parts.items():
        cq.exporters.export(part,str(folder/(name+'.step')))
        p=part.translate((0,-front.centre,0))
        if name!='01_base':
            b=part.val().BoundingBox()
            p=part.translate((-b.center.x,-b.center.y,-b.zmax)).rotate((0,0,0),(1,0,0),180)
        stl=folder/(name+'.stl')
        p.val().exportStl(str(stl),tolerance=.007,angularTolerance=.09,relative=False)
        m=meshes[name]=trimesh.load_mesh(stl)
        assert m.is_volume and single_body(m) and abs(m.bounds[0,2])<1e-5
        assert abs(p.val().Volume()/m.volume-1)<.001
        rep[name]=dict(triangles=len(m.faces),volume_mm3=round(m.volume,1),watertight=m.is_watertight)
    prefix=f'LightSmart_Signal_S3_{front.revision}_'
    if dual:
        shell={n:meshes[n] for n in ('01_base','02_lid','05_full_lid')}
        plate(folder/(prefix+'DualShell.3mf'),shell,front)
        plate(folder/(prefix+'DualFull.3mf'),meshes,front)
    elif front.ring:
        plate(folder/(prefix+'RingFull.3mf'),meshes,front)
        plate(folder/(prefix+'RingLid.3mf'),{'02_lid':meshes['02_lid']},front)
    else:
        plate(folder/(prefix+'Full.3mf'),meshes)
        shell=('01_base','02_lid','04_keeper') if front.flat_rim else ('01_base','02_lid')
        plate(folder/(prefix+'Shell.3mf'),{n:meshes[n] for n in shell})
    (folder/'inspection.json').write_text(json.dumps(rep,indent=2)+'\n',encoding='utf-8')
    print(rep)


if __name__=='__main__':
    args=options()
    export(args.folder,args.front,dual=args.dual)
