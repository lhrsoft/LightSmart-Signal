"""Product and assembly views of the CAD. Tints identify the window and loose parts."""
from enclosure import *
from PIL import Image, ImageDraw, ImageFont
import vtk
from vtk.util.numpy_support import vtk_to_numpy


def surfaces(shape):
    """Use faces only. OCCT also emits wire and vertex cells along every CAD seam."""
    triangles=vtk.vtkTriangleFilter()
    triangles.SetInputData(shape.val().toVtkPolyData(.004,.05))
    triangles.PassLinesOff()
    triangles.PassVertsOff()
    clean=vtk.vtkCleanPolyData()
    clean.SetInputConnection(triangles.GetOutputPort())
    clean.SetAbsoluteTolerance(1e-5)
    clean.ToleranceIsAbsoluteOn()
    clean.ConvertPolysToLinesOff()
    normals=vtk.vtkPolyDataNormals()
    normals.SetInputConnection(clean.GetOutputPort())
    normals.SetFeatureAngle(24)
    normals.ComputePointNormalsOn()
    normals.ComputeCellNormalsOff()
    normals.Update()
    faces=normals.GetOutput()
    assert faces.GetNumberOfPolys()>0 and not faces.GetNumberOfLines() and not faces.GetNumberOfVerts()
    return faces


def view(items,eye,focus,w,h,scale,up=(0,0,1),transparent=False,*,presentation=False,viewport=None):
    win=vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetMultiSamples(0)
    if transparent:
        win.SetAlphaBitPlanes(1)
    win.SetSize(w*2,h*2)
    ren=vtk.vtkRenderer()
    ren.SetBackground(.910,.937,.957)
    if transparent:
        ren.SetBackground(0,0,0)
        ren.SetBackgroundAlpha(0)
    ren.SetUseSSAO(True)
    ren.SetSSAOKernelSize(64)
    ren.SetSSAORadius(4)
    ren.SetSSAOBias(.03)
    ren.SetSSAOBlur(True)
    win.AddRenderer(ren)
    for s,col in items:
        mapper=vtk.vtkPolyDataMapper()
        mapper.SetInputData(surfaces(s) if presentation else s.val().toVtkPolyData(.006,.08))
        mapper.ScalarVisibilityOff()
        actor=vtk.vtkActor()
        actor.SetMapper(mapper)
        prop=actor.GetProperty()
        if presentation:
            prop.SetInterpolationToPhong()
        prop.SetColor(*col)
        prop.SetAmbient(.33)
        prop.SetDiffuse(.74)
        prop.SetSpecular(.08)
        prop.SetSpecularPower(22)
        ren.AddActor(actor)
    for p,k in [((-40,-40,130),.72),((100,125,60),.45),((70,-60,30),.33)]:
        light=vtk.vtkLight()
        light.SetPosition(*p)
        light.SetFocalPoint(*focus)
        light.SetLightTypeToSceneLight()
        light.SetIntensity(k)
        light.SetPositional(False)
        ren.AddLight(light)
    camera=ren.GetActiveCamera()
    camera.SetPosition(*eye)
    camera.SetFocalPoint(*focus)
    camera.SetViewUp(*up)
    camera.ParallelProjectionOn()
    camera.SetParallelScale(scale)
    ren.ResetCameraClippingRange()
    win.Render()
    capture=vtk.vtkWindowToImageFilter()
    capture.SetInput(win)
    if viewport is not None:
        x,y,width,height=viewport
        capture.SetViewport(x/w,1-(y+height)/h,(x+width)/w,1-y/h)
        w,h=width,height
    if transparent:
        capture.SetInputBufferTypeToRGBA()
    capture.ReadFrontBufferOff()
    capture.Update()
    im=Image.fromarray(vtk_to_numpy(capture.GetOutput().GetPointData().GetScalars()).reshape(2*h,2*w,4 if transparent else 3)[::-1].copy())
    win.Finalize()
    return im.resize((w,h),Image.Resampling.LANCZOS)


def usb_section(folder):
    """Section both cases at the same socket, using the measured board in both."""
    page=Image.new('RGB',(1580,994),'#f7fafb')
    draw=ImageDraw.Draw(page)
    ink,muted='#112d3c','#475f6d'
    def text(x,y,s,n,color=ink,bold=False,anchor='lt'):
        font=ImageFont.truetype('C:/Windows/Fonts/'+('msyhbd.ttc' if bold else 'msyh.ttc'),n)
        draw.text((x,y),s,fill=color,font=font,anchor=anchor)
    text(58,38,'开放灯    /    Type-C 侧剖面',40,bold=True)
    text(1520,54,'同一块主板     ·     接口朝左     ·     单位 mm',23,muted,anchor='rt')
    draw.line((58,109,1522,109),fill='#b9cbd2',width=2)
    ref=board(R6)
    slab=block(.20,6.5,6.4,USB_X,-.15,3.3)
    for i,f in enumerate((R5,R6)):
        left=60+i*767
        x=lambda y:round(left+100*(y+3.4))
        z=lambda h:round(193+100*(9.7-h))
        text(left,139,f.revision+('    原外壳' if i==0 else '    加厚前挡边'),29,bold=True)
        draw.rectangle((x(-3.4),z(9.7),x(3.1),z(3.3)),fill='#ffffff')
        for body,fill,line in [(base(f),'#c7e4ec','#417585'),(cover(f),'#c7e4ec','#417585'),
                                (ref['usb1'],'#dae1e7','#536c7a'),(ref['pcb'],'#126658','#0d5146')]:
            for face in body.intersect(slab).faces('>X').vals():
                pts=[(x(v.Center().y),z(v.Center().z)) for v in face.outerWire().Vertices()]
                draw.polygon(pts,fill=fill,outline=line,width=2)
        text(x(.5),z(9.35),'上盖',22,ink,True,'mm')
        text(x(1.55),z(4.45),'电路板    1.50',24,'white',True,'mm')
        text(x(.55),z(7.70),'Type-C 金属口外廓',26,ink,True,'mm')
        text(x(1.45),z(6.26),'伸出板边',23,muted,False,'mm')
        a,b=x(R6.usb_face),x(0)
        def dim(a,b,y,t):
            draw.line((a,y,b,y),fill=ink,width=2)
            for px,sign in [(a,1),(b,-1)]:
                draw.polygon([(px,y),(px+sign*10,y-5),(px+sign*10,y+5)],fill=ink)
            text((a+b)/2,y-12,t,18 if b-a<60 else 23,ink,True,'mb')
        dim(a,b,z(6.1),'2.00')
        draw.line((b,z(6.6),b,z(TOP)),fill=ink,width=2)
        c=x(f.outer)
        draw.line((a,z(TOP),a,z(4.05)),fill=ink,width=2)
        dim(a,c,z(4.14),f'{f.outer-R6.usb_face:.2f}')
        text(a-12,z(4.14),'外露',22,muted,False,'rm')
        draw.line((c,z(3.55),c,z(3.55)-26),fill='#007363',width=2)
        draw.line((x(f.inner),z(3.55),x(f.inner),z(3.55)-26),fill='#007363',width=2)
        draw.line((c,z(3.55)-13,x(f.inner),z(3.55)-13),fill='#007363',width=4)
        text(left,864,f'挡边厚 {f.lip:.2f}     /     板前留空 {-f.inner:.2f}     /     开口 {f.width:g} × {f.height:g}',24,ink,True)
    text(60,938,'蓝色为外壳截面。图中主板处于名义位置，实际外露量会随装配间隙变化。',22,muted)
    page.save(folder/'usb-section.png')


def sheet(folder, products_only=False, *, website=False, front=R5, dual=False):
    folder.mkdir(exist_ok=True,parents=True)
    if (folder/'inspection.json').is_file():
        report=json.loads((folder/'inspection.json').read_text(encoding='utf-8-sig'))
        if (bool(report.get('ring_width_mm'))!=front.ring or report['revision']!='S3-'+front.revision
                or ('05_full_lid' in report)!=dual):
            raise ValueError('Preview and CAD must use the same revision and lid.')
    Y,L,rev=front.centre,front.length,front.revision
    white=(.985,.99,1)
    dark=(.08,.18,.21)
    teal=(.06,.84,.80)
    tray,key,cap,slide=base(front),button(),cover(front),keeper(front)
    ref=board(front)
    populated=[(tray,white)]
    for k,p in ref.items():
        col=dark if k in ['pcb','antenna'] else (.64,.68,.72)
        if k.startswith('pad'):col=(.82,.62,.32)
        if k.startswith('red'):col=(.82,.27,.18)
        if k=='rgb':col=teal
        if k.startswith('usb'):
            x=p.val().BoundingBox().center.x
            # Round the visual shell and recess the tongue. The fit check in
            # enclosure.py still uses the larger rectangular keep-out.
            p=p.edges('|Y').fillet(1.48)
            opening=block(8.1,3.6,2.54,x,front.usb_face+1.10,USB_Z-1.27).edges('|Y').fillet(1.19)
            p=p.cut(opening)
            back=block(8.09,.08,2.53,x,front.usb_face+2.86,USB_Z-1.265).edges('|Y').fillet(1.18)
            tongue=block(6.5,2.2,.62,x,front.usb_face+1.68,USB_Z-.31).edges('|Y').fillet(.27)
            populated.extend([(back,(.07,.09,.12)),(tongue,(.34,.39,.43))])
        populated.append((p,col))
    if website:
        # Keep the camera locked to the PCB and the interactive hit target.
        eye,focus=(95,-33,82),(0,31.8,7)
        populated.extend([(cap,white),(slide,white)])
        product=view([*populated,(key,white)],eye,focus,960,640,29,transparent=True,presentation=True)
        product.save(folder/f'signal-case-{rev.lower()}.webp',lossless=True)
        # Keep the exact same camera and ambient occlusion. Only the switch moves.
        pressed=view([*populated,(key.translate((0,0,-.7)),white)],eye,focus,
                     960,640,29,transparent=True,presentation=True,viewport=(409,236,144,120))
        pressed.save(folder/f'signal-pressed-{rev.lower()}.webp',lossless=True)
        return
    optics=front.optics
    mask=cq.Workplane('XY',origin=(X_LED,Y_LED,H+.01)).slot2D(WINDOW_L,WINDOW_W,90).extrude(.02)
    full_mask=mask
    if front.ring:
        mask=mask.cut(cq.Workplane('XY',origin=(X_LED,Y_LED,H)).slot2D(optics.mask_l,optics.mask_w,90).extrude(.05))
    if products_only:
        # Render all states from the same assembled solids, without UI or text.
        for name,rgb in dict(working=0x298bff,waiting=0xff8600,done=0x00da58,interrupted=0xff2828,off=0xc7c9cd).items():
            tint=tuple(ch/255 for ch in rgb.to_bytes(3,'big'))
            parts=[*populated,(cap,white),(key,white),(slide,white),(mask,tint)]
            product=view(parts,(95,-33,82),(0,Y,7),960,640,29,transparent=True)
            product.save(folder/f'signal-{name}.webp',lossless=True)
            if name in ('working','off'):
                product.resize((480,320),Image.Resampling.LANCZOS).save(folder/f'signal-{name}.png')
        return
    page=Image.new('RGB',(1760,1100),'#f9fbfc')
    d=ImageDraw.Draw(page)
    ink='#112d3c'
    muted='#475f6d'
    def label(x,y,s,n,col=ink,b=False):
        ft=ImageFont.truetype('C:/Windows/Fonts/'+('msyhbd.ttc' if b else 'msyh.ttc'),n)
        d.text((x,y),s,fill=col,font=ft,anchor='lt')
    style='   环形灯窗' if front.ring else ''
    label(60,50,f'LightSmart   /   开放灯   {rev}{style}',47,ink,True)
    label(1304,65,'S3     ·     WHITE  PETG     /     01',24,muted,True)
    d.line((60,125,1700,125),fill='#c1cfd5',width=2)
    unit=[*populated,(cap,white),(key,white),(slide,white),(mask,teal)]
    page.paste(view(unit,(85,-42,76),(0,Y,7),930,700,31.5,presentation=True),(60,158))
    if front.ring:
        page.paste(view(unit,(X_LED,Y_LED,116),(X_LED,Y_LED,H),680,340,5.55,(-1,0,0),
                        presentation=True),(1020,158))
    else:
        page.paste(view(unit,(BX-1,BY-32,116),(BX-1,BY+5.5,H),680,340,12,(0,1,0),presentation=True),(1020,158))
    page.paste(view(unit,(0,-95,USB_Z),(0,0,USB_Z),680,340,10.4,presentation=True),(1020,518))
    label(88,187,'01    装配示意',24,ink,True)
    label(1090,180,f'02    {optics.band:.2f} mm 等宽光环' if front.ring else '02    配网键',21,ink,True)
    label(1090,540,'03    共用开口',21,ink,True)
    label(88,802,f'机身    {L:g} × {W:g} × {H:g} mm',24,ink,True)
    detail_window=('18.4 × 6.4 mm 环形灯窗',f'中心厚 {optics.centre:g} mm，外表面平整。') if front.ring else (
            '18.4 × 6.4 mm 灯窗','未配网时柔白呼吸，配网时蓝色呼吸。')
    for x,title,detail in [(60,'HOLD PAIR    /    配网键','长按 5 秒再松开，短按熄灭提醒。'),
                            (620,*detail_window),
                            (1170,f'{front.width:g} × {front.height:g} mm 横向开口','两个 Type-C 口共用，只接一根线。')]:
        label(x,910,title,30,ink,True)
        label(x,963,detail,24,muted)
    label(60,1040,'机身高度不含按键。四件均用白色 PETG 打印，青色仅标出灯窗。实际透光和按键手感待试印确认。',21,muted)
    if dual:
        page=Image.new('RGB',(1760,1060),'#f9fbfc')
        d=ImageDraw.Draw(page)
        label(60,48,f'LightSmart   /   开放灯   {rev}    双上盖套装',43,ink,True)
        label(1310,64,'S3     ·     WHITE  PETG',23,muted,True)
        d.line((60,120,1700,120),fill='#c1cfd5',width=2)
        label(60,154,'一个底盒，两款上盖任选其一。换盖前请断电，将同一套配网键和薄挡片装到所选上盖。',25,muted)
        full=cover(replace(front,ring=False))
        for i,(lid,light,name,detail) in enumerate((
                (cap,mask,'02_lid     /     环形灯窗','内侧有中心遮光柱，透光环宽 0.40 mm。'),
                (full,full_mask,'05_full_lid     /     整面透光灯窗','内侧为平底凹槽，整块灯窗透光。'))):
            x=60+840*i
            scene=[*populated,(lid,white),(key,white),(slide,white),(light,teal)]
            page.paste(view(scene,(85,-42,76),(0,Y,7),800,520,29.8,presentation=True),(x,220))
            label(x,780,name,30,ink,True)
            label(x,837,detail,25,muted)
        d.line((60,920,1700,920),fill='#c1cfd5',width=2)
        label(60,956,'两款均保留 2.60 mm 元件净高和 0.80 mm 透光层。青色只标示透光区域，所有零件均用白色 PETG 打印。',23,muted)
    page.save(folder/'preview.png')
    if front.flat_rim:
        # Match the view of the unassembled tray in the slicer, USB on the right.
        page=Image.new('RGB',(1632,888),'#f9fbfc')
        d=ImageDraw.Draw(page)
        label(60,48,f'LightSmart   /   {front.base_revision} 平边底座',43,ink,True)
        label(1236,64,'S3     ·     WHITE  PETG',23,muted,True)
        d.line((60,119,1572,119),fill='#c1cfd5',width=2)
        page.paste(view([(tray,white)],(-110,Y-36,61),(0,Y,4.5),1512,636,17.5,
                        presentation=True),(60,142))
        label(61,814,'两侧外壁完整，USB 端与长边等高。内侧保留四处扣槽和两处防反装定位槽。',25,ink,True)
        page.save(folder/'base.png')

    # Inside view with USB end above. The fork moves along -X, to the left.
    page=Image.new('RGB',(1760,965),'#f9fbfc')
    d=ImageDraw.Draw(page)
    label(60,50,'LightSmart   /   配网键装配',45,ink,True)
    label(1304,65,'S3     ·     WHITE  PETG     /     02',24,muted,True)
    d.line((60,125,1700,125),fill='#c1cfd5',width=2)
    label(60,156,'拔下 USB，将上盖翻至内侧朝上。下图均从盖内看，接口端在图上方。',26,muted)
    def flipped(p):
        return p.rotate((0,0,0),(1,0,0),180)
    top,stem,fork=map(flipped,(cap,key,slide))
    blue=(.15,.65,.76)
    gold=(1,.64,.24)
    for i,(title,first,second) in enumerate([
        ('放入配网键','大圆面朝下，穿入圆孔。','小圆柱朝上，对着主板。'),
        ('推入挡片','宽面贴盖，叉口朝向小圆柱。',
         '薄槽朝上，沿导轨从右向左推。' if front.flat_rim else '从靠近圆孔的长边沿槽推入。'),
        ('确认位置','挡片的两叉应包住小圆柱。','扶住挡片翻盖，键柱对准配网键。')]):
        x=60+i*555
        elements=[(top,white),(stem,gold)]
        if i:
            elements.append((fork.translate((8.5 if i==1 else 0,0,0)),blue))
        focus=(9.4,-BY,-9)
        image=view(elements,(9.4,-85,102),focus,530,450,12.6,(0,1,0))
        page.paste(image,(x,230))
        if i==1:
            a,t=x+278,281
            d.line((a+15,t,a+176,t),fill=ink,width=7)
            d.polygon([(a,t),(a+26,t-16),(a+26,t+16)],fill=ink)
        label(x,718,'0'+str(i+1)+'    '+title,29,ink,True)
        label(x,775,first,23,muted)
        label(x,816,second,23,muted)
    d.line((60,877,1700,877),fill='#c1cfd5',width=2)
    label(60,904,'橙色代表配网键，蓝色代表挡片，均为示意色。扣盖后先断电试按，确认松手能回弹，再松开配网键通电。',22,muted)
    page.save(folder/'assembly.png')

    # Matching CAD views of the two rear corners. Highlight the locating geometry
    # separately from the moving button and the four existing latch positions.
    page=Image.new('RGB',(1760,940),'#f9fbfc')
    d=ImageDraw.Draw(page)
    label(60,48,f'LightSmart   /   {rev} 合盖定位',45,ink,True)
    label(1280,66,'S3     ·     WHITE  PETG     /     03',24,muted,True)
    d.line((60,124,1700,124),fill='#c1cfd5',width=2)
    label(60,156,'将蓝色凸耳对准底座两侧的蓝色凹槽。上盖应平放，四周间隙均匀。',25,muted)
    wings=[wing(s) for s in (-1,1)]
    seats=[block(1.18,4.35,.08,s*15,KEY_Y,KEY_Z-.3) for s in (-1,1)]
    lid_parts=[(cap.cut(wings[0]).cut(wings[1]),white)]
    lid_parts+=[(p,blue) for p in wings]
    lid_parts=[(p.rotate((0,0,0),(0,1,0),180),color) for p,color in lid_parts]
    base_parts=[(tray,white)]+[(p,blue) for p in seats]
    for i,(items,eye,focus,up) in enumerate([
        (lid_parts,(-10,24,78),(0,58,-8),(0,1,0)),
        (base_parts,(-4,48,120),(0,58,6),(0,1,0))]):
        page.paste(view(items,eye,focus,800,433,10.8,up),(60+840*i,222))
    label(60,690,'01    上盖内侧',29,ink,True)
    label(60,747,'两角留平，带斜面的宽凸耳与侧边导向筋连成一体。',24,muted)
    label(900,690,'02    底座内侧',29,ink,True)
    label(900,747,'清理槽内拉丝，垂直落盖，再对称按紧四个卡扣。',24,muted)
    d.line((60,824,1700,824),fill='#c1cfd5',width=2)
    reuse='R4、R5' if front==R6 else 'R4'
    note=('只可沿用旧圆键，挡片请换成 R7 薄款。' if front.flat_rim else f'已有 {reuse} 配网键和挡片可继续使用。')
    fit_note=(f'{rev} 上盖沿用 {front.base_revision} 平边底座、圆键和薄挡片。'
              if front.base_revision!=rev else f'{rev} 底座和上盖请成套使用。{note}')
    label(60,850,fit_note+'蓝色仅标示定位结构，无需换色。',23,muted)
    page.save(folder/'fit.png')

    if front.power_relief:
        # Look inside the cap and down on the board. Keep USB on the right
        # in both views, at exactly the same scale and longitudinal position.
        page=Image.new('RGB',(1760,920),'#f9fbfc')
        d=ImageDraw.Draw(page)
        label(60,48,f'LightSmart   /   {rev} 上盖内侧',44,ink,True)
        label(1290,65,'S3     ·     WHITE  PETG',23,muted,True)
        d.line((60,120,1700,120),fill='#c1cfd5',width=2)
        label(60,152,'两图的 USB 端都朝右。把左图的上盖沿长边翻过来，蓝色凹位就会对准右图的橙色元件。',25,muted)
        def underside(p):
            return p.rotate((0,0,0),(0,1,0),180)
        # Tint only the new recessed faces, leaving the ring cavity visible.
        patch=cap.intersect(power_clearance().translate((0,0,.03)))
        upper=[(underside(cap),white),(underside(patch.translate((0,0,-.035))),blue)]
        lower=[(p,gold if p is ref['regulator'] else (1,.46,.16) if p is ref['capacitor'] else c)
               for p,c in populated]
        for i,scene in enumerate((upper,lower)):
            page.paste(view(scene,(0,31.5,110),(0,31.5,0),800,430,19.6,(1,0,0),
                            presentation=True),(60+840*i,220))
        label(60,683,'01    局部凹位',29,ink,True)
        label(60,738,'从板面到凹位的高度由 1.0 mm 增至 2.6 mm。',24,muted)
        label(900,683,'02    主板正面',29,ink,True)
        label(900,738,'青色为灯珠，橙色为相邻芯片和贴片电容。',24,muted)
        d.line((60,806,1700,806),fill='#c1cfd5',width=2)
        label(60,837,'元件位置按板图和实拍估算，颜色仅作定位。上盖用单色白色 PETG 打印，断电试合，遇阻请勿强压。',23,muted)
        page.save(folder/'relief.png')

    # Show the real contact faces on one long wall. USB is on the left in all four views.
    page=Image.new('RGB',(1760,1050),'#f9fbfc')
    d=ImageDraw.Draw(page)
    label(60,50,f'LightSmart   /   {rev} 防反装',45,ink,True)
    label(1280,66,'S3     ·     WHITE  PETG     /     04',24,muted,True)
    d.line((60,124,1700,124),fill='#c1cfd5',width=2)
    label(60,156,'USB 开口朝左，灯窗也要靠左。将上盖放平，侧边凸耳入槽后，再按两侧卡扣。',25,muted)
    window_side=block(10,75,25,-16,Y,0)
    tray_side=tray.intersect(window_side)
    end=stop(-1,front).intersect(window_side)
    cut_base=[(tray_side.cut(end),white),(end,blue)]
    gap=front.rim-KEY_Z
    def place(p,backwards):
        return reverse(p,front).translate((0,0,gap)) if backwards else p
    for i,title in enumerate(('正向    /    灯窗靠近 USB 端','反向    /    两端同时挡住')):
        x=60+i*840
        label(x,224,title,30,'#05695f' if not i else '#aa4320',True)
        scene=[(tray,white)]+[(place(p,i),c) for p,c in ((cap,white),(key,white),(slide,white),(mask,teal))]
        page.paste(view(scene,(112,-5,73),(0,Y,9),800,393,21.5),(x,290))
        side=1 if i else -1
        rib=place(guide(side,FRONT_GUIDE),i)
        ear=place(wing(side),i)
        upper=place(cap,i).intersect(window_side).cut(rib).cut(ear)
        cross=cut_base+[(upper,(.79,.84,.9)),(rib,gold),(ear,gold)]
        page.paste(view(cross,(120,Y,9),(0,Y,9),800,226,10.5),(x,700))
        label(x,950,('凸耳进入尾端凹槽，盖缝齐平。' if not i else
            f'反放时留缝约 {gap:g} mm。提起上盖，转半圈再放。'),24,muted)
    page.save(folder/'orientation.png')
    if front==R6:
        usb_section(folder)


if __name__=='__main__':
    args=options(preview=True)
    sheet(args.folder,args.products,website=args.website,front=args.front,dual=args.dual)
