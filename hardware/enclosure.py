"""S3 white PETG case. PCB starts at y=0, USB faces -Y. All dimensions in mm."""
from pathlib import Path
import json
import sys
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED
import cadquery as cq
import trimesh

W, L, H = 33.6, 66.7, 13.4
Y, SEAM = 32.85, 11.0
PCB_THICKNESS, TOP = 1.50, 5.20
PCB = TOP-PCB_THICKNESS  # preserve the switch and optics datum
USB_X, USB_Z, USB_FACE = 5.70, TOP+1.60, -.50
USB_W, USB_H = 24.0, 4.4
SILL, BRIDGE = USB_Z-USB_H/2, USB_Z+USB_H/2
PAD_STOP = 5.75
X_LED, Y_LED = -5.14, 18.4
R_LED = (3.35, 5.9, 8.45)
FILM = .6  # one flat plane, three layers with the supplied 0.20 mm process
BX, BY = 5.44, 28.25
KEY_R, BORE_R, SHOULDER_R = 4.4, 4.5, 4.8
TIP, POST_R, POST = TOP+2.1+.4, 2.75, 3.45
KEY_TOP = TIP+POST+3.35
# Internal keeper fits between the red shield and the rear latch.
A, B, LEFT, RIGHT = BY-5.1, BY+5.85, .35, 14.05
HIGH, LOW, KNEE = 9.55, 7.95, 9.15
SLACK, SLOPE, FORK_R = .30, .9, 3.55
BUMP = .60
LIP = 14.15
STATIONS = (16, 39)
WALL_X = 14.37
STOP_BACK = 62.05
GUIDE_GAP, GUIDE_WIDTH = .16, 2.4
LATCH_LENGTH = 6.8
FRONT_GUIDE, REAR_GUIDE = 4.8, 51.5
KEY_Z, KEY_Y, SOCKET_LENGTH = 6.2, 54.8, 4.64
KEY_OUTER, KEY_DX, KEY_DY = 15.39, .23, .20
KEY_LENGTH, LEAD = SOCKET_LENGTH-2*KEY_DY, .55
STOP_TOP = SEAM


def block(w, d, h, x, y, z, r=0):
    a = cq.Workplane("XY").box(w, d, h, centered=(True,True,False))
    if r:
        a = a.edges("|Z").fillet(r)
    return a.translate((x,y,z))


def board():
    parts = {
        "pcb":block(27.94,57.15,PCB_THICKNESS,0,57.15/2,PCB),
        "antenna":block(18,6.24,.9,0,60.27,TOP),
        "shield":block(18,19.35,3.1,0,47.475,TOP),
        "rgb":block(5,5,1.6,X_LED,Y_LED,TOP),
    }
    for i,x in enumerate((-USB_X,USB_X)):
        parts[f"usb{i}"]=block(8.8,7.5,3.2,x,3.25,TOP)
    for i,y in enumerate((BY,33.49)):
        parts[f"key{i}"]=block(4.8,3.8,2.1,BX,y,TOP)
    for i,x in enumerate(R_LED):
        parts[f"red{i}"]=block(1.6,2.8,1.3,x,20.15,TOP)
    for i,x in enumerate((-12.7,12.7)):
        parts[f"pad{i}"]=block(1.8,55,.05,x,28.575,TOP)
    return parts


def latch(side,y):
    # Two 45-degree ramps, including the roof-side ramp printed first.
    outline=[(LIP-.12,7.08),(LIP+BUMP,7.80),(LIP+BUMP,8.18),(LIP-.12,8.90)]
    return (cq.Workplane("XZ",origin=(0,y+LATCH_LENGTH/2,0))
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


def stop(side):
    # Keep the original PCB stop and antenna clearance, extend up to the seam.
    return block(4.8,4.6,STOP_TOP-1.55,side*12,STOP_BACK-2.3,1.55)


def nose_split(offset=0):
    # Carry the top edge around both corners, returning to the long seam on
    # the sides. The short ramps allow the full fore/aft play of the keys.
    return span(-W,W,[(-2,BRIDGE),(3.2+offset,BRIDGE),(8.2+offset,SEAM),
                      (8.2+offset,H+1),(-2,H+1)])


def base():
    tray=block(W,L,SEAM,0,Y,0,3.4).faces("<Z").edges().chamfer(.6)
    tray=tray.cut(block(28.74,63,11,0,32.75,1.6,.8))
    # The PCB can drop in vertically. A full-depth rail below the board carries
    # the thin front lip. The upper edge of the single slot prints on the lid.
    tray=tray.cut(block(28.74,3,10,0,1.42,PCB-.20))
    tray=tray.cut(block(USB_W,4,10,0,.5,SILL)).cut(nose_split(.25))
    for side in (-1,1):
        for y in STATIONS:
            tray=tray.union(block(2.4,8,PCB-1.55,side*13.35,y,1.55))
            tray=tray.cut(block(.92,7.3,1.55,side*14.59,y,7.20))
        # Horizontal stops support the board, not the antenna, on cable insertion.
        tray=tray.union(stop(side)).cut(socket(side))
        tray=tray.cut(block(1.55,10,2,side*16.45,28,10.2,.7))
    return tray


def slot_wire(w,length,z):
    return (cq.Workplane("XY",origin=(X_LED,Y_LED,z))
            .slot2D(length,w,90).val())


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


def keeper():
    # Sloped edges narrow towards the PCB. The open end enters first from +X.
    run=(KNEE-LOW)*SLOPE
    slide=span(LEFT,RIGHT,[(A,HIGH),(B,HIGH),(B,KNEE),(B-run,LOW),(A+run,LOW),(A,KNEE)])
    cut=block(BX-LEFT+1,2*FORK_R,3,(LEFT+BX-1)/2,BY,LOW-.3)
    return slide.cut(cylinder(FORK_R,LOW-.3,HIGH+.3)).cut(cut)


def button_guide(lid):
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


# Match the LightSmart curtain controller B cover, using the PCB as datum.
ENGRAVING = .8
LABELS = (('LightSmart',4.0,0,5.0),('PAIR',3.8,BX-2,BY+10),('HOLD',3.2,BX-2,BY+14))


def lettering():
    for label,size,x,y in LABELS:
        glyphs=cq.Workplane('XY').text(label,size,ENGRAVING+.1,font='Arial',kind='bold',combine=False)
        yield glyphs.translate((x,y,H-ENGRAVING))


def cover():
    lid=block(W,L,H-SEAM,0,Y,SEAM,3.4).faces(">Z").edges().chamfer(.6)
    nose=block(W,L,SEAM-BRIDGE+.1,0,Y,BRIDGE,3.4).intersect(nose_split())
    nose=nose.cut(block(28.74,10,4,0,6.45,BRIDGE-.1))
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
            lid=lid.union(latch(side,y))
        # Light traps inside the joint. Leave both the sliding keeper and the
        # four cantilevers unobstructed.
        for y0,y1 in [(7.65,11.24),(20.72,34.24 if side<0 else 22.4),(43.75,48.8)]:
            lid=lid.union(block(1.15,y1-y0,1.9,side*13.44,(y0+y1)/2,SEAM-1.8))
    # Opaque footprint and separator; respect the keys and both USB shells.
    lid=lid.union(block(12.3,10.6,4.1,4.85,17.55,7,.8))
    # Baffle between the power LED and the button pocket.
    lid=lid.union(block(11.7,.8,4.6,4.85,22.45,6.5))
    lid=lid.union(block(10.7,21.2,3.75,-5.90,Y_LED,7.35,2.6))
    lid=lid.union(block(1.5,11.6,4.6,-.72,18.8,6.5))
    # Clear the full projected aperture, including both rounded ends. With the
    # exterior on the bed the flat three-layer lens and straight walls need no bridge.
    chamber=cq.Solid.extrudeLinear(slot_wire(6.4,18.4,H-FILM),[],cq.Vector(0,0,-H))
    lid=lid.cut(chamber)
    lid=button_guide(lid)
    for label in lettering():
        lid=lid.cut(label)
    return lid


def is_clear(a,b):
    return a.intersect(b).val().Volume()<1e-6


def reverse(p):
    return p.rotate((0,Y,0),(0,Y,1),180)


def check_orientation(tray,lid,key,slide,ref):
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
    inv_lid=reverse(lid)
    assert is_clear(inv_lid.translate((0,0,SEAM-KEY_Z+.01)),tray)
    first=inv_lid.translate((0,0,SEAM-KEY_Z-.01)).intersect(tray).solids().vals()
    assert len(first)==4 and sum(s.Center().y<Y for s in first)==2
    gap=SEAM-KEY_Z
    for side in (-1,1):
        for feature,obstacle in [(reverse(guide(-side,FRONT_GUIDE)),stop(side)),(reverse(wing(-side)),tray)]:
            assert is_clear(feature.translate((0,0,gap+.01)),obstacle)
            for dx in (-.30,0,.30):
                for dy in (-1,0,1):
                    assert not is_clear(feature.translate((dx,dy,gap-.01)),obstacle)
    for p in (lid,key,slide):
        inv=reverse(p).translate((0,0,gap))
        for name,q in ref.items():
            assert is_clear(inv,q),("reverse",name)
    # Tilt the cover about its centre. At 0.15 mm past the lowest key's nominal
    # contact the empty tray must block it while all electronics remain clear.
    assembly=cq.Compound.makeCompound([reverse(p).val() for p in (lid,key,slide)])
    keys=cq.Compound.makeCompound([reverse(p).val() for side in (-1,1)
                                  for p in (guide(side,FRONT_GUIDE),wing(side))])
    count=0
    for pitch in (-8,-4,0,4,8):
        for roll in (-3,0,3):
            def pose(s):
                return (s.rotate((0,Y,SEAM),(1,Y,SEAM),pitch)
                         .rotate((0,Y,SEAM),(0,Y+1,SEAM),roll))
            posed=pose(assembly)
            tilted_keys=pose(keys)
            height=SEAM-.15-tilted_keys.BoundingBox().zmin
            raised=posed.translate((0,0,height))
            assert all(raised.intersect(p.val()).Volume()<1e-6 for p in ref.values()),(pitch,roll)
            assert tilted_keys.translate((0,0,height)).intersect(tray.val()).Volume()>.001,(pitch,roll)
            count+=1
    return dict(stops=2,wings=2,first_contact_count=len(first),
                reverse_block_gap_mm=round(SEAM-KEY_Z,2),
                pocket_outer_clearance_mm=KEY_DX,pocket_end_clearance_mm=KEY_DY,
                pocket_floor_clearance_mm=.3,wall_remaining_mm=round(W/2-KEY_OUTER-KEY_DX,2),
                reversed_angles_checked=count,physical_fit=False)


def check(tray,lid,key,slide):
    ref=board()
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
    assert abs(Y-L/2-USB_FACE)<1e-6
    for x in (-USB_X,USB_X):
        # A rectangular envelope checks lateral and vertical margins.
        shell=block(8.8,7.5,3.2,x,3.25,TOP)
        for dx in (-.25,.25):
            for dz in (-.3,.3):
                fit=shell.translate((dx,0,dz))
                assert is_clear(tray,fit) and is_clear(lid,fit)

        plug=block(13.6,12,7.8,x,-6.5,2.9)
        assert is_clear(tray,plug) and is_clear(lid,plug)
    for x in (-11.25,0,11.25):
        for part,z0,z1 in [(tray,1,SILL),(lid,BRIDGE,SEAM)]:
            web=block(.6,.38,z1-z0,x,USB_FACE+.20,z0)
            assert web.cut(part).val().Volume()<1e-6
    free=block(USB_W-.02,2,USB_H-.02,0,.49,SILL+.01)
    assert is_clear(tray,free) and is_clear(lid,free)
    # No vertical split or slots on the front, including above the two jambs.
    fascia=block(26.7,.38,SEAM-BRIDGE,0,USB_FACE+.20,BRIDGE)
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
    assert depth(-.72,20.15)==6.9
    # Verify both the entire flat inner face and the solid film to the exterior.
    window=slot_wire(6.4,18.4,H-FILM)
    sheet=cq.Solid.extrudeLinear(window,[],cq.Vector(0,0,FILM))
    assert sheet.cut(lid.val()).Volume()<1e-6
    aperture=cq.Solid.extrudeLinear(window,[],cq.Vector(0,0,-H))
    assert aperture.intersect(lid.val()).Volume()<1e-6
    flats=[face for face in lid.val().Faces() if face.geomType()=="PLANE"
           and abs(face.Center().z-(H-FILM))<1e-6 and face.normalAt().z<-.9999]
    assert len(flats)==1 and len(flats[0].Wires())==1
    assert abs(flats[0].Area()-sheet.Volume()/FILM)<1e-5
    assert all(depth(X_LED+x,Y_LED+y)==FILM for x in (-2,0,2) for y in (-8,-5,0,5,8))
    # Rigid fit checks, distinct from the elastic snap-in and real print tolerances.
    # Both former tab positions and the strip across the antenna are entirely flat.
    assert is_clear(lid,block(W,10,SEAM,0,63,0))
    # Check the full lid's travel in the R5 sockets, including the entry ramps.
    for d in (-1,1):
        assert is_clear(lid.translate((0,d*(KEY_DY-.01),0)),tray)
        assert not is_clear(lid.translate((0,d*(KEY_DY+.01),0)),tray)
        assert is_clear(lid.translate((0,d*.45,SEAM-KEY_Z-.20)),tray)
    for side in (-1,1):
        assert depth(side*11.8,63.15)==2.4
        assert wing(side).intersect(guide(side,REAR_GUIDE)).val().Volume()>12
        for dy in (-1,1):
            assert is_clear(lid.translate((side*.15,dy*.18,0)),tray)
        for y in (FRONT_GUIDE,REAR_GUIDE):
            assert not is_clear(guide(side,y).translate((side*.18,0,0)),tray)
        for y in STATIONS:
            tooth=latch(side,y)
            assert is_clear(tooth.translate((0,0,.17)),tray)
            assert not is_clear(tooth.translate((0,0,.22)),tray)
    assert is_clear(lid.translate((0,0,.17)),tray)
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
    assert not is_clear(key.translate((0,0,-1.65)),slide)
    assert not is_clear(slide.translate((.36,0,0)),tray)
    assert not is_clear(slide.translate((-.36,0,0)),lid)
    assert not is_clear(slide.translate((0,0,-.05)),lid)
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
                keeper_rst_clearance_mm=round(LOW-TOP-2.1,3),force_measured=False),
                size_mm=[W,L,H],pcb_proxies=len(ref),hard_intersections=0,
                rear_stop_gap=.30,usb_plug_envelope_mm=[13.6,7.8],
                pcb_thickness_mm=PCB_THICKNESS,underside_clearance_mm=round(PCB-1.6,2),
                pad_clearance_mm=round(PAD_STOP-TOP-.05,2),labels=LABELS,engraving_mm=ENGRAVING,
                port_centres_x_mm=[-USB_X,USB_X],port_centre_z_mm=round(USB_Z,2),opening_mm=[USB_W,USB_H],
                usb_setback_mm=0,front_lip_mm=.42,shared_slot=True,continuous_front_edge=True,
                revision="S3-R5",base_revision="S3-R5",orientation=check_orientation(tray,lid,key,slide,ref),
                snap_interference_during_assembly_mm=round(LIP+BUMP-WALL_X,2),
                fit=dict(tabs=0,flat_tail_start_y_mm=58,guide_width_mm=GUIDE_WIDTH,
                         key_root_mm=[round(KEY_OUTER-WALL_X+GUIDE_GAP+GUIDE_WIDTH,2),round(KEY_LENGTH,2)],
                         key_lead_mm=LEAD,key_socket_length_mm=SOCKET_LENGTH,
                         longitudinal_clearance_per_side_mm=KEY_DY,
                         lateral_clearance_per_side_mm=GUIDE_GAP,side_guides=4,
                         latches=4,latch_length_mm=LATCH_LENGTH,
                         rigid_lift_before_contact_mm=round(8.75-(8.18+LIP+BUMP-WALL_X),2),
                         snap_force_measured=False),
                flat_window=True,inner_plane_area_mm2=round(flats[0].Area(),2),
                red_cover_mm=depth(5.9,20.15),window_mm=[18.4,6.4,FILM],
                centre_mm=depth(X_LED,Y_LED),window_area_mm2=round(12*6.4+3.141593*3.2**2,2),
                physical_fit=False,optics_tested=False)


def plate(path,objects):
    root=ET.Element('model',{'unit':'millimeter','xml:lang':'en-US',
        'xmlns':'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'})
    resources=ET.SubElement(root,'resources')
    build=ET.SubElement(root,'build')
    settings=ET.Element('config')
    for i,(name,m) in enumerate(objects.items(),1):
        obj=ET.SubElement(resources,'object',id=str(i),type='model',name=name)
        mesh=ET.SubElement(obj,'mesh')
        vertices=ET.SubElement(mesh,'vertices')
        for x,y,z in m.vertices:
            ET.SubElement(vertices,'vertex',x=f'{x:.9f}',y=f'{y:.9f}',z=f'{max(0,z):.9f}')
        faces=ET.SubElement(mesh,'triangles')
        for a,b,c in m.faces:
            ET.SubElement(faces,'triangle',v1=str(a),v2=str(b),v3=str(c))
        x,y={"01_base":(106,128),"02_lid":(149,128),"03_button":(189,115),"04_keeper":(189,141)}[name]
        ET.SubElement(build,'item',objectid=str(i),transform=f'1 0 0 0 1 0 0 0 1 {x} {y} 0')
        cfg=ET.SubElement(settings,'object',id=str(i))
        ET.SubElement(cfg,'metadata',key='name',value=name)
        if name=='01_base':
            # Retain the edge in front of the PCB below the shared opening.
            ET.SubElement(cfg,'metadata',key='detect_thin_wall',value='1')
            ET.SubElement(cfg,'metadata',key='bottom_shell_layers',value='8')
            ET.SubElement(cfg,'metadata',key='bottom_shell_thickness',value='1.6')
        # Solid white PETG at the light shield and through the cap and post.
        if name in ('02_lid','03_button'):
            ET.SubElement(cfg,'metadata',key='bottom_shell_layers',value='35')
            ET.SubElement(cfg,'metadata',key='bottom_shell_thickness',value='7')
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


def export(folder):
    folder.mkdir(exist_ok=True,parents=True)
    tray,lid,key,slide=base(),cover(),button(),keeper()
    rep=check(tray,lid,key,slide)
    meshes={}
    parts={"01_base":tray,"02_lid":lid,"03_button":key,"04_keeper":slide}
    for name,part in parts.items():
        cq.exporters.export(part,str(folder/(name+'.step')))
        p=part.translate((0,-Y,0))
        if name!='01_base':
            b=part.val().BoundingBox()
            p=part.translate((-b.center.x,-b.center.y,-b.zmax)).rotate((0,0,0),(1,0,0),180)
        stl=folder/(name+'.stl')
        p.val().exportStl(str(stl),tolerance=.007,angularTolerance=.09,relative=False)
        m=meshes[name]=trimesh.load_mesh(stl)
        assert m.is_volume and single_body(m) and abs(m.bounds[0,2])<1e-5
        assert abs(p.val().Volume()/m.volume-1)<.001
        rep[name]=dict(triangles=len(m.faces),volume_mm3=round(m.volume,1),watertight=m.is_watertight)
    plate(folder/'LightSmart_Signal_S3_R5_Full.3mf',meshes)
    plate(folder/'LightSmart_Signal_S3_R5_Shell.3mf',{n:meshes[n] for n in ('01_base','02_lid')})
    (folder/'inspection.json').write_text(json.dumps(rep,indent=2)+'\n',encoding='utf-8')
    print(rep)


if __name__=='__main__':
    export(Path(sys.argv[1]) if len(sys.argv)>1 else Path("print"))
