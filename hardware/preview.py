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


def sheet(folder, products_only=False, *, website=False):
    white=(.985,.99,1)
    dark=(.08,.18,.21)
    teal=(.06,.84,.80)
    tray,key,cap,slide=base(),button(),cover(),keeper()
    ref=board()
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
            opening=block(8.1,3.6,2.54,x,.6,USB_Z-1.27).edges('|Y').fillet(1.19)
            p=p.cut(opening)
            back=block(8.09,.08,2.53,x,2.36,USB_Z-1.265).edges('|Y').fillet(1.18)
            tongue=block(6.5,2.2,.62,x,1.18,USB_Z-.31).edges('|Y').fillet(.27)
            populated.extend([(back,(.07,.09,.12)),(tongue,(.34,.39,.43))])
        populated.append((p,col))
    if website:
        folder.mkdir(exist_ok=True,parents=True)
        # Keep the camera locked to the PCB. The R5 enclosure is shorter at
        # the USB end, but the web light and hit target stay in the same place.
        eye,focus=(95,-33,82),(0,31.8,7)
        populated.extend([(cap,white),(slide,white)])
        product=view([*populated,(key,white)],eye,focus,960,640,29,transparent=True,presentation=True)
        product.save(folder/'signal-case-r5.webp',lossless=True)
        # Keep the exact same camera and ambient occlusion. Only the switch moves.
        pressed=view([*populated,(key.translate((0,0,-.7)),white)],eye,focus,
                     960,640,29,transparent=True,presentation=True,viewport=(409,236,144,120))
        pressed.save(folder/'signal-pressed-r5.webp',lossless=True)
        return
    mask=cq.Workplane('XY',origin=(X_LED,Y_LED,H+.01)).slot2D(18.4,6.4,90).extrude(.02)
    if products_only:
        # Render all states from the same assembled solids, without UI or text.
        folder.mkdir(exist_ok=True,parents=True)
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
    label(60,50,'LightSmart   /   开放灯   R5',47,ink,True)
    label(1304,65,'S3     ·     WHITE  PETG     /     01',24,muted,True)
    d.line((60,125,1700,125),fill='#c1cfd5',width=2)
    unit=[*populated,(cap,white),(key,white),(slide,white),(mask,teal)]
    page.paste(view(unit,(85,-42,76),(0,Y,7),930,700,31.5,presentation=True),(60,158))
    page.paste(view(unit,(BX-1,BY-32,116),(BX-1,BY+5.5,H),680,340,12,(0,1,0),presentation=True),(1020,158))
    page.paste(view(unit,(0,-95,USB_Z),(0,0,USB_Z),680,340,10.4,presentation=True),(1020,518))
    label(88,187,'01    装配示意',24,ink,True)
    label(1090,180,'02    配网键',21,ink,True)
    label(1090,540,'03    共用开口',21,ink,True)
    label(88,802,f'机身    {L:g} × {W:g} × {H:g} mm',24,ink,True)
    for x,title,detail in [(60,'HOLD PAIR    /    配网键','长按 5 秒再松开，短按熄灭提醒。'),
                            (620,'18.4 × 6.4 mm 灯窗','未配网时柔白呼吸，配网时蓝色呼吸。'),
                            (1170,'24 × 4.4 mm 横向开口','两个 Type-C 口共用，只接一根线。')]:
        label(x,910,title,30,ink,True)
        label(x,963,detail,24,muted)
    label(60,1040,'机身高度不含按键。四件均用白色 PETG 打印，青色仅标出灯窗。实际透光和按键手感待试印确认。',21,muted)
    page.save(folder/'preview.png')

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
        ('推入挡片','宽面贴盖，叉口朝向小圆柱。','从靠近圆孔的长边沿槽推入。'),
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
    label(60,48,'LightSmart   /   R5 合盖定位',45,ink,True)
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
    label(60,850,'R5 底座和上盖请成套使用。已有 R4 配网键和挡片可继续使用。蓝色仅标示定位结构，无需换色。',23,muted)
    page.save(folder/'fit.png')

    # Show the real contact faces on one long wall. USB is on the left in all four views.
    page=Image.new('RGB',(1760,1050),'#f9fbfc')
    d=ImageDraw.Draw(page)
    label(60,50,'LightSmart   /   R5 防反装',45,ink,True)
    label(1280,66,'S3     ·     WHITE  PETG     /     04',24,muted,True)
    d.line((60,124,1700,124),fill='#c1cfd5',width=2)
    label(60,156,'USB 开口朝左，灯窗也要靠左。将上盖放平，侧边凸耳入槽后，再按两侧卡扣。',25,muted)
    window_side=block(10,75,25,-16,Y,0)
    tray_side=tray.intersect(window_side)
    end=stop(-1).intersect(window_side)
    cut_base=[(tray_side.cut(end),white),(end,blue)]
    gap=SEAM-KEY_Z
    def place(p,backwards):
        return reverse(p).translate((0,0,gap)) if backwards else p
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


if __name__=='__main__':
    sheet(Path(sys.argv[1]) if len(sys.argv)>1 else Path('print'), '--products' in sys.argv[2:],
          website='--website' in sys.argv[2:])
