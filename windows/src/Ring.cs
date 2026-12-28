using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Shapes;
using System.Windows.Threading;

partial class LiveState {
    public int taskDetailsVersion {get;set;}
    public RingTask[] taskDetails {get;set;}
    public bool canDisplay {get;set;}
    public int hosts {get;set;}
    public string slots {get;set;}
    public string mode {get;set;}
    public int speed {get;set;}
    public int minute {get;set;}
    public int mask {get;set;}
    public string allocation {get;set;}
    public bool joined {get;set;}
    public int first {get;set;}
    public int count {get;set;}
    public int overflow {get;set;}
}

class RingTask {
    public string @ref {get;set;}
    public int source {get;set;}
    public int slot {get;set;}
    public string state {get;set;}
    public bool local {get;set;}
    public string title {get;set;}
    public string step {get;set;}
    public string question {get;set;}
    public int? completed {get;set;}
    public int? total {get;set;}
    public long? startedAt {get;set;}
}

partial class Setup {
    bool isRing;
    int highlighted=-1,trialSlot=0,notice=0;
    bool ringNotice;
    readonly DispatcherTimer ringTimer=new DispatcherTimer();
    readonly Grid[] cells=new Grid[24];
    readonly Rectangle[] marks=new Rectangle[24];
    readonly TextBlock[] counters=new TextBlock[4];
    readonly int[] seconds={8,6,4,3,2};
    static readonly string[] effects={"steady","breathe","chase","comet","rainbow","cycle","wave","duo","reverseRainbow","clock","off"};
    static readonly string[] effectTitles={"常亮","呼吸","单点跑马","跑马流水","彩虹流转","整环渐变","蓝白追光","冰火追光","逆向彩虹","24 小时时钟","灯环已关闭"};

    void SetupRing(){
        Find<Image>("RingProduct").Source=ImageAsset("Ring.png");
        SetupPixels(Find<Canvas>("Pixels"),cells,marks);
        SetupCounters();
    }
    static void SetupPixels(Canvas layer,Grid[] cells,Rectangle[] marks){
        // 与手机和官网共用 960 × 640 斜视图，先旋转灯盘，再按相机仰角投影。
        double xy=Math.Sqrt(95*95+64.8*64.8), dist=Math.Sqrt(xy*xy+75*75);
        var projection=new Matrix();
        projection.Rotate(Math.Atan2(95,64.8)*180/Math.PI);
        projection.Scale(1,75/dist);
        projection.Translate(480,320-6.3*640/58*xy/dist);
        layer.RenderTransform=new MatrixTransform(projection);
        for(int i=0;i<24;i++){
            double theta=i*Math.PI/12, mm=640.0/58;
            Grid cell=new Grid{Width=1.5*mm,Height=3.5*mm,Opacity=0,
                RenderTransformOrigin=new Point(.5,.5),RenderTransform=new RotateTransform(15*i)};
            Canvas.SetLeft(cell,28*mm*Math.Sin(theta)-cell.Width/2);
            Canvas.SetTop(cell,-28*mm*Math.Cos(theta)-cell.Height/2);
            marks[i]=new Rectangle{RadiusX=9,RadiusY=9};
            marks[i].Effect=new DropShadowEffect{ShadowDepth=0,BlurRadius=16,Opacity=.9};
            cell.Children.Add(marks[i]);
            cell.Children.Add(new Rectangle{RadiusX=6,RadiusY=6,Margin=new Thickness(4),Fill=Brushes.White,Opacity=.25});
            layer.Children.Add(cell);cells[i]=cell;
        }
    }
    void SetupCounters(){
        for(int i=0;i<4;i++){
            counters[i]=new TextBlock{FontSize=14,FontWeight=FontWeights.Medium,
                Margin=new Thickness(6,0,0,0),VerticalAlignment=VerticalAlignment.Center,Visibility=Visibility.Collapsed};
            ((StackPanel)choices[i].Content).Children.Add(counters[i]);
        }
        ringTimer.Interval=TimeSpan.FromMilliseconds(50);
        ringTimer.Tick+=delegate{DrawRing((DateTime.UtcNow.Ticks/10000L%360000L)/1000.0);};
        Btn("ResumeTasks").Click+=delegate{SendRing(-1);};
        Btn("Membership").Click+=delegate{ToggleHost();};
        ProductMode(false);
    }
    void ProductMode(bool ring){
        Show("Ring",ring);Show("Product",!ring);
        if(ring)Show("Diffuser",false);
        Text("ProductTitle").Text=ring?"开放灯 Ring 24 · LS-SG02":"开放灯 · LS-SG01";
        Text("ProductUse").Text=ring?"同时查看多个 AI，最多 24 个任务":"用灯色显示 AI 工作状态";
        Text("ProductBoard").Text=ring?"一颗灯显示一项任务":"采用通用 ESP32 开发板";
        Text("ProductFeatures").Text=ring?"支持常亮、呼吸、灯效和时钟":"固件和外壳开源，无需二次开发";
        Text("ActionTitle").Text=ring?"点选状态，用空闲灯位试灯 8 秒":"点选状态试灯并通知手机";
        for(int i=0;i<4;i++){
            counters[i].Visibility=ring?Visibility.Visible:Visibility.Collapsed;
            if(!ring)choices[i].IsEnabled=true;
            ((StackPanel)choices[i].Content).Width=ring?114:88;
            string hint=modes[i]+(ring?"，切回 AI 状态并试灯 8 秒":"，同时向手机发送测试通知");
            choices[i].ToolTip=hint;
            System.Windows.Automation.AutomationProperties.SetName(choices[i],names[i]+"，"+hint);
        }
        if(page!="Guide"||!ring){
            ringTimer.Stop();ClearTrial();
            for(int i=0;i<24;i++){
                cells[i].Opacity=ring && page=="Form"?1:0;
                if(cells[i].Opacity>0)Paint(i,Rainbow(i/24.0));
            }
        }
    }
    void ClearTrial(){
        ++notice;ringNotice=false;highlighted=-1;trialSlot=0;
    }
    void ClearRing(){
        ClearTrial();
        Show("ResumeTasks",false);
        ringTimer.Stop();
        for(int i=0;i<4;i++)counters[i].Text="";
        for(int i=0;i<24;i++)cells[i].Opacity=0;
        Show("Membership",false);
        Show("RingCloseTip",false);
        Show("RingPanel",false);
        Show("LivePanel",false);
        Show("StatusPanel",true);
        Text("RingMode").Text="正在读取灯环";
        Text("RingDetail").Text="";
        Text("Local").Text=Text("Hosts").Text="—";
    }
    bool RingReady(LiveState s){
        return s!=null&&s.result=="plan"&&s.canDisplay&&s.joined&&s.allocation=="active"&&s.online=="ready";
    }
    async void RingResult(int index,ConfigResult answer){
        ClearTrial();
        int ticket=notice;
        ringNotice=true;
        string single=singleId==""||index<0?"":answer.singleResult=="device_applied"?"01 已确认，":answer.singleResult=="queued"?"01 等待确认，":"01 未确认，";
        if(answer.result=="trial" && index>=0 && answer.trialSlot>=1 && answer.trialSlot<=24){
            highlighted=index;trialSlot=answer.trialSlot;
            Feedback(single+trialSlot+" 号灯「"+names[index]+"」"+(answer.reported?"已收到亮灯回报。":"已下发，等待灯环回报。"),PrimaryColor);
        }else if(answer.result=="resumed")Feedback("已切回 AI 状态，空闲时灯环熄灭。",Green);
        else if(answer.result=="occupied")Feedback(single+"灯环已恢复 AI 状态，灯位已满。");
        else Feedback(single+Explain(answer.result),Error);
        await Task.Delay(highlighted>=0?Math.Min(8000,Math.Max(1,answer.trialMs)):5500);
        if(ticket!=notice||closed||page!="Guide"||!isRing)return;
        ClearTrial();
        if(latest!=null&&!busy)DisplayRing(latest);
    }
    async void SendRing(int index){
        if(preview||busy||!isRing||!RingReady(latest))return;
        string id=savedId,region=lastRegion,action=index<0?"resume_tasks":"trial";
        string state=index<0?"":states[index];
        ++subscription;ClearTrial();Busy(true,"");
        Feedback(index<0?"正在恢复 AI 状态…":"正在发送「"+names[index]+"」…",PrimaryColor);
        ConfigResult answer=await Task.Run(()=>Call(action,"",region,true,id,state));
        Busy(false,"");
        if(closed||!isRing||id!=savedId||region!=lastRegion||page!="Guide")return;
        RingResult(index,answer);
        Watch();
    }
    async void ToggleHost(){
        if(preview||busy||!isRing||latest==null||latest.result!="plan")return;
        ClearTrial();
        bool join=!latest.joined;
        Busy(true,"");++subscription;
        Feedback(join?"正在连接这台主机…":"正在释放本机灯位…",PrimaryColor);
        ConfigResult result=await Task.Run(()=>Call(join?"join":"pause","",lastRegion,true,savedId));
        Busy(false,"");
        if(result.result=="joining")Feedback("正在分配本机灯位…");
        else if(result.result=="paused")Feedback("已断开这台主机，其他主机继续联动。");
        else if(result.result=="releasing")Feedback("本机已停止，原灯位最长约 90 秒后释放。");
        else Feedback(Explain(result.result),Error);
        highlighted=-1;
        Watch();
    }
    void DisplayRing(LiveState s){
        FilterDetails(s);
        RefreshOverview(s);
        if(s.result=="syncing" && latest!=null && latest.result=="plan"){
            // 保留上次读到的真实任务，标明暂未更新，停止操作直到握手完成。
            latest=s;
            ClearTrial();ringTimer.Stop();
            Text("SavedText").Text="同步中";
            Find<Border>("SavedBadge").Background=Ink("#EEF2F6");
            Text("SavedText").Foreground=Ink(Muted);
            foreach(var choice in choices)choice.IsEnabled=false;
            Show("ResumeTasks",false);Show("Membership",false);
            Feedback("正在同步灯环，暂时显示上次的任务。");
            return;
        }
        latest=s;
        bool valid=s.result=="plan"&&s.slots!=null&&s.slots.Length==24;
        bool online=valid&&s.online=="ready";
        if(!online || !s.joined || (highlighted>=0 && (s.mode!="tasks" || s.slots[trialSlot-1]!='0' ||
            trialSlot<s.first || trialSlot>=s.first+s.count)))ClearTrial();
        var badge=Find<Border>("SavedBadge");
        badge.Background=Ink(!online?"#EEF2F6":"#E3F7F0");
        Text("SavedText").Text=!valid?"待同步":(singleId!=""?"灯环":"")+(online?"在线":"离线");
        Text("SavedText").Foreground=Ink(!online?Muted:Green);
        Show("Membership",valid && Find<Border>("RingPanel").Visibility==Visibility.Visible);
        Btn("Membership").Content=singleId!=""?(s.joined?"暂停灯环":"连接灯环"):(s.joined?"断开本机":"连接本机");
        // 排队中的工作也算进行中，不占灯位。已完成和中断的任务只计入各自的状态。
        var counts=new int[4];
        if(valid)foreach(var task in VisibleTasks(s))counts[Array.IndexOf(states,task.state)]++;
        int kind=Array.IndexOf(effects,s.mode);
        string mode=s.result=="syncing"?"正在同步灯环":!valid?"暂时无法同步":kind<0?"AI 工作状态":effectTitles[kind];
        string detail="";
        if(valid){
            if(s.mode=="tasks")detail="进行中 "+(counts[0]+counts[1])+" · 灯位 "+s.slots.Count(c=>c!='0')+"/24";
            else if(s.mode=="clock")detail=s.minute<0?"时区不可用":(s.minute/60).ToString("00")+":"+(s.minute%60).ToString("00");
            else if(s.mode!="off")detail="亮度 "+s.level+"%"+(s.mode=="steady"?"":" · "+(4.0/seconds[s.speed-1]).ToString("0.0")+"×");
        }
        Text("RingMode").Text=mode;
        Text("RingDetail").Text=detail;
        Text("Hosts").Text=valid?s.hosts+" / 4":"—";
        string local="—";
        if(valid)switch(s.allocation){
            case "active":local=s.first.ToString("00")+"–"+(s.first+s.count-1).ToString("00")+" 号灯"+(s.overflow>0?" · 排队 "+s.overflow:"");break;
            case "full":local="主机已满";break;
            case "rate":local="稍后重试";break;
            case "pending":local="正在分配灯位";break;
            case "stopped":local="连接中断";break;
            default:local="未连接";break;
        }
        Text("Local").Text=local;
        bool manual=RingReady(s)&&s.mode!="tasks";
        Show("ResumeTasks",manual);
        Show("RingCloseTip",!manual&&valid&&s.joined&&s.allocation=="active");
        Text("ActionTitle").Text=singleId!=""?"点选状态同时试灯，灯环试亮 8 秒":manual?"点选状态，切回 AI 并试灯 8 秒":"点选状态，用空闲灯位试灯 8 秒";
        for(int i=0;i<4;i++){
            int count=counts[i];
            counters[i].FontSize=count>=100?12:14;
            counters[i].Text=valid?count.ToString():"—";
            choices[i].IsEnabled=RingReady(s);
            choices[i].Background=Ink(i==highlighted?"#1D385A":"#FBFDFF");
            choices[i].Foreground=Ink(i==highlighted?"#FFFFFF":"#203B61");
            System.Windows.Automation.AutomationProperties.SetName(choices[i],names[i]+"，"+count+" 项，"+modes[i]+"，实灯试亮 8 秒");
        }
        if(ringNotice){ /* 保留本次操作回执，待试灯结束或切换目标后清除。 */ }
        else if(s.result=="syncing")Feedback("灯环正在同步设置，稍后自动刷新。");
        else if(s.result=="auth")Feedback(Explain("http_401"),Error);
        else if(s.result=="server")Feedback(Explain("http_503"),Error);
        else if(s.result=="limited")Feedback(Explain("http_429"),Error);
        else if(!valid)Feedback("请检查网络，稍后自动重试。",Error);
        else if(!online)Feedback("灯环离线，仅显示云端记录。");
        else if(s.allocation=="full")Feedback("最多连接 4 台主机，请先断开一台再试。",Error);
        else if(s.allocation=="stopped")Feedback(singleId!=""?"灯环联动已停止，点「连接灯环」重试。":"联动已停止，点击「连接本机」重试。",Error);
        else if(!s.joined)Feedback(singleId!=""?"点「连接灯环」自动分配灯位。":"点「连接本机」自动分配灯位。");
        else if(!s.canDisplay)Feedback("请先在轻智能中更新灯环固件，才能试灯。");
        else if(manual)Feedback("手机灯效正在播放，AI 任务仍在同步。");
        else if(s.mode=="tasks"&&s.slots.All(ch=>ch=='0'))Feedback("当前没有任务，灯环熄灭。可点左侧状态试灯。");
        else Feedback("");
        DrawRing(preview ? .25 : (DateTime.UtcNow.Ticks/10000L%360000L)/1000.0);
        if(!preview && SystemParameters.ClientAreaAnimation && page=="Guide" && valid &&
            (highlighted==0||highlighted==1||highlighted==-1&&(kind>=1&&kind<=9 || kind==-1&&s.slots.IndexOfAny(new[]{'1','2'})>=0)))
            ringTimer.Start();
        else ringTimer.Stop();
    }
    static Color Rainbow(double position){
        double hue=6*((position+1)%1);
        byte up=(byte)Math.Round(255*(hue-Math.Floor(hue))),down=(byte)(255-up);
        switch((int)hue){
            case 0:return Color.FromRgb(255,up,0);
            case 1:return Color.FromRgb(down,255,0);
            case 2:return Color.FromRgb(0,255,up);
            case 3:return Color.FromRgb(0,down,255);
            case 4:return Color.FromRgb(up,0,255);
            default:return Color.FromRgb(255,0,down);
        }
    }
    readonly double[] tail={1,.65,.4,.22,.1,.04};
    readonly Color[] palette={Color.FromRgb(41,139,255),Color.FromRgb(255,134,0),Color.FromRgb(0,218,88),Color.FromRgb(255,40,40)};
    void DrawRing(double time){
        var s=latest;
        if(s==null||s.result!="plan"||s.slots==null||s.slots.Length!=24){
            foreach(var c in cells)c.Opacity=0;
            return;
        }
        double period=seconds[Math.Max(0,Math.Min(4,s.speed-1))];
        if(s.mode=="cycle")period*=3;
        if(s.mode=="wave"||s.mode=="duo")period*=.5;
        if(s.mode=="reverseRainbow")period*=.75;
        double phase=time/period%1;
        double level=Math.Max(.01,Math.Min(1,s.level/100.0));
        Color chosen=s.mode=="tasks"?palette[0]:Ink("#"+s.color).Color;
        for(int i=0;i<24;i++){
            double amount=level;
            Color color=chosen;
            int slot=s.slots[i]-'1';
            int distance=((int)(phase*24)+24-i)%24;
            if(highlighted>=0 && trialSlot==i+1 && s.mode=="tasks" && slot<0){
                color=palette[highlighted];
                if(highlighted<2)amount*=.58+.42*Math.Cos(time*Math.PI/2);
            }else switch(s.mode){
                case "tasks":
                    if(slot<0||slot>=4)amount=0;
                    else{color=palette[slot];if(slot<2)amount*=.58+.42*Math.Cos(time*Math.PI/2);}
                    break;
                case "clock":
                    if(s.minute<0)amount=0;
                    else if(i==(int)(time%60/2.5))color=chosen.B>chosen.R?Color.FromRgb(255,133,0):Color.FromRgb(0,225,255);
                    else amount*=Math.Max(0,Math.Min(60,s.minute-i*60))/60.0;
                    break;
                case "steady":case "breathe":
                    if((s.mask&(1<<i))==0)amount=0;
                    else if(s.mode=="breathe")amount*=.52+.48*Math.Cos(phase*2*Math.PI);
                    break;
                case "cycle":color=Rainbow(phase);break;
                case "wave":case "duo":color=Wave(i,phase,s.mode=="wave"?wave:duo);break;
                case "reverseRainbow":color=Rainbow(i/24.0+phase);break;
                case "chase":if(distance!=0)amount=0;break;
                case "comet":amount*=distance<tail.Length?tail[distance]:0;break;
                case "rainbow":color=Rainbow(i/24.0-phase);break;
                case "off":amount=0;break;
            }
            cells[i].Opacity=Math.Sqrt(amount);
            if(amount==0)continue;
            Paint(i,color);
        }
    }
    static readonly int[] wave={0xffffff,0xffffff,0xf0faff,0xdaf6ff,0xb3efff,0x84ddff,0x4bc6ff,0x1babff,0x008eff,0x007bff,0x0068ef,0x0059e3,0x004dd9};
    static readonly int[] duo={0xff3000,0xff4100,0xff5605,0xff7710,0xff9730,0xffcf86,0xfff7eb,0x93f4ff,0x27deff,0x00bdff,0x00abff,0x008de8,0x007be3};
    static Color Wave(int i,double phase,int[] table){
        double offset=i+24-phase*24,t=offset-Math.Floor(offset);
        int idx=(int)offset%24,next=(idx+1)%24,a=table[Math.Min(idx,24-idx)],b=table[Math.Min(next,24-next)];
        Func<int,byte> channel=shift=>(byte)Math.Round(((a>>shift)&255)*(1-t)+((b>>shift)&255)*t);
        return Color.FromRgb(channel(16),channel(8),channel(0));
    }
    void Paint(int i,Color color){
        var brush=marks[i].Fill as SolidColorBrush;
        if(brush==null||brush.Color!=color){
            marks[i].Fill=new SolidColorBrush(color);
            ((DropShadowEffect)marks[i].Effect).Color=color;
        }
    }

    // 小组件没有第二个后台任务，也不向灯发送任何命令。
    Overview overview;
    void OpenOverview(){
        if(!stored||!isRing||page!="Guide"||closed)return;
        if(overview==null){
            overview=new Overview(this);
            RefreshOverview(latest);
            if(!preview)overview.window.Show();
        }else if(!preview)overview.window.Activate();
    }
    void CloseOverview(){
        if(overview!=null)overview.window.Close();
    }
    void FilterDetails(LiveState view){
        if(view==null || view.taskDetails==null)return;
        if(view.result!="plan" || view.online!="ready" || view.taskDetailsVersion!=1 || view.taskDetails.Length>192){
            view.taskDetails=null;return;
        }
        foreach(var item in view.taskDetails){
            if(item==null)continue;
            if(item.state!="waiting")item.question=null;
            if(shareTasks&&questionPreview)continue;
            // 通用提醒不保留任何任务文字或进度，本机与其他主机遵循同一个选项。
            item.title=item.step=item.question=null;
            item.startedAt=null;item.completed=item.total=null;
        }
    }
    void RefreshOverview(LiveState view){
        if(overview==null)return;
        overview.Render(view);
    }
    sealed class Overview {
        readonly Setup owner;
        public readonly Window window;
        public readonly Grid card;
        readonly Grid[] lamps=new Grid[24];
        readonly Rectangle[] lights=new Rectangle[24],outline=new Rectangle[24];
        readonly DispatcherTimer clock=new DispatcherTimer{Interval=TimeSpan.FromSeconds(15)};
        readonly Dictionary<string,Button> rows=new Dictionary<string,Button>();
        readonly string[] textColors={"#1367D7","#AD5002","#087D48","#B33925"};
        readonly StackPanel list;
        readonly ScrollViewer all,detail;
        string selected="",waiting="",rowOrder="",projected="";
        T Part<T>(string name) where T:class{return (T)card.FindName(name);}
        TextBlock Label(string name){return Part<TextBlock>(name);}
        Button Action(string name){return Part<Button>(name);}
        static Visibility Visible(bool value){return value?Visibility.Visible:Visibility.Collapsed;}
        public Overview(Setup setup){
            owner=setup;
            card=(Grid)((DataTemplate)owner.root.Resources["OverviewCard"]).LoadContent();
            list=Part<StackPanel>("Rows");
            all=Part<ScrollViewer>("TaskList");
            detail=Part<ScrollViewer>("TaskDetail");
            Part<Border>("Logo").Background=owner.Find<Border>("Brand").Background;
            Part<Image>("WidgetProduct").Source=owner.Find<Image>("RingProduct").Source;
            SetupPixels(Part<Canvas>("WidgetPixels"),lamps,lights);
            for(int i=0;i<24;i++){
                outline[i]=new Rectangle{Margin=new Thickness(-9),RadiusX=16,RadiusY=16,StrokeThickness=3.5,Opacity=0};
                lamps[i].Children.Add(outline[i]);
            }
            var work=SystemParameters.WorkArea;
            double scale=Math.Min(1,Math.Min(work.Width/card.Width,work.Height/card.Height));
            window=new Window{Title="轻智能 · Ring 24",Icon=ImageAsset("App.ico"),WindowStyle=WindowStyle.None,
                AllowsTransparency=true,Background=Brushes.Transparent,ResizeMode=ResizeMode.NoResize,
                Width=card.Width*scale,Height=card.Height*scale,WindowStartupLocation=WindowStartupLocation.CenterScreen,
                Content=new Viewbox{Child=card,Stretch=Stretch.Uniform}};
            Part<DockPanel>("WidgetHeader").MouseLeftButtonDown+=Drag;
            Part<StackPanel>("WidgetBoard").MouseLeftButtonDown+=Drag;
            Action("Settings").Click+=delegate{
                if(owner.window==null){
                    owner.CreateMainWindow();
                    owner.Go("Guide");
                    if(owner.preview)return;
                    owner.window.Show();
                    owner.Check();
                }
                if(owner.preview)return;
                owner.window.WindowState=WindowState.Normal;
                owner.window.Activate();
            };
            Action("Dismiss").Click+=delegate{window.Close();};
            Action("AllTasks").Click+=delegate{Back();};
            Action("Pin").Click+=delegate{
                window.Topmost=!window.Topmost;
                var pin=Action("Pin");
                pin.ToolTip=window.Topmost?"取消置顶":"置顶";
                System.Windows.Automation.AutomationProperties.SetName(pin,(string)pin.ToolTip);
                pin.Background=window.Topmost?Ink("#E5F1FF"):Brushes.Transparent;
                var mark=Part<System.Windows.Shapes.Path>("PinMark");
                mark.LayoutTransform=new RotateTransform(window.Topmost?0:37);
                mark.Stroke=Ink(window.Topmost?PrimaryColor:Muted);
            };
            window.PreviewKeyDown+=(sender,e)=>{
                if(e.Key!=Key.Escape)return;
                if(selected!="")Back();else window.Close();
                e.Handled=true;
            };
            window.Closed+=delegate{
                clock.Stop();Reset();
                owner.overview=null;
                if(owner.window==null&&owner.page=="Overview"){owner.closed=true;owner.latest=null;}
                if(owner.page!="Guide"||owner.closed)++owner.subscription;
            };
            clock.Tick+=delegate{RefreshTimes();};
            if(!owner.preview)clock.Start();
        }
        void Drag(object sender,MouseButtonEventArgs e){
            if(e.LeftButton==MouseButtonState.Pressed && window.IsVisible)window.DragMove();
        }
        int State(RingTask item){return Array.IndexOf(owner.states,item.state);}
        static string Lamp(RingTask item){return item.slot==0?"排队":item.slot.ToString("00")+" 号灯";}
        static string Title(RingTask item){return String.IsNullOrWhiteSpace(item.title)?(item.slot==0?"排队任务":Lamp(item)):item.title;}
        static string Host(RingTask item){return item.local?"本机":item.source>0?"主机 "+item.source:"";}
        static string Progress(RingTask item){
            return item.total>0&&item.total<=1000000&&item.completed>=0&&item.completed<=item.total?
                item.completed+" / "+item.total:"";
        }
        static string Duration(RingTask item){
            if(!item.startedAt.HasValue)return "";
            DateTime epoch=new DateTime(1970,1,1,0,0,0,DateTimeKind.Utc);
            long stamp=item.startedAt.Value,elapsed=(long)(DateTime.UtcNow-epoch).TotalSeconds-stamp;
            if(stamp<=0||elapsed<0)return "";
            if(item.state=="done"||item.state=="interrupted")return "开始于 "+epoch.AddSeconds(stamp).ToLocalTime().ToString("MM-dd HH:mm");
            if(elapsed<60)return "刚刚开始";
            long mins=elapsed/60;
            return "已用 "+(mins<60?mins+" 分钟":mins/60+" 小时"+(mins%60==0?"":" "+mins%60+" 分钟"));
        }
        static string Summary(RingTask item){
            return String.Join(" · ",new[]{Host(item),Lamp(item),Duration(item)}.Where(s=>s!=""));
        }
        static string Snippet(RingTask item){
            if(item.state=="waiting"&&!String.IsNullOrWhiteSpace(item.question))return item.question;
            return item.step??"";
        }
        static void TimeLabel(Button row,RingTask item){
            var progress=(TextBlock)row.FindName("Progress");
            var amount=Progress(item);
            progress.Text=item.state=="waiting"?"":amount!=""?amount:Duration(item);
            progress.Visibility=Visible(progress.Text!="");
            ((DockPanel)row.FindName("Subline")).Visibility=Visible(item.state!="done" && (progress.Text!=""||Snippet(item)!=""));
        }
        void RefreshTimes(){
            foreach(var row in rows.Values){
                var item=(RingTask)row.Tag;
                TimeLabel(row,item);
                if(item.@ref==selected)Label("DetailMeta").Text=Summary(item);
            }
        }
        void Reset(){
            rows.Clear();list.Children.Clear();selected=waiting=rowOrder=projected="";
            Part<WrapPanel>("WidgetLegend").Children.Clear();
            ClearDetail();
            foreach(var c in lamps){
                c.BeginAnimation(UIElement.OpacityProperty,null);c.Opacity=0;
            }
        }
        void ClearDetail(){
            detail.Visibility=Visibility.Collapsed;
            all.Visibility=Visibility.Visible;
            foreach(string id in new[]{"DetailTitle","DetailState","DetailStep","DetailQuestion","DetailMeta"})Label(id).Text="";
            FocusSlot(0);
        }
        void Back(){
            Button from;
            rows.TryGetValue(selected,out from);
            selected="";ClearDetail();
            if(from!=null)from.Focus();
        }
        void More(RingTask item){
            var k=State(item);
            bool opening=selected!=item.@ref;
            selected=item.@ref;
            all.Visibility=Visibility.Collapsed;
            detail.Visibility=Visibility.Visible;
            Label("DetailTitle").Text=Title(item);
            Label("DetailMeta").Text=Summary(item);
            Label("DetailStep").Text=item.step??"";
            Label("DetailStep").Visibility=Visible(!String.IsNullOrWhiteSpace(item.step));
            Label("DetailQuestion").Text=item.question??"";
            Label("DetailQuestion").Visibility=Visible(!String.IsNullOrWhiteSpace(item.question));
            var amount=Progress(item);
            Label("DetailState").Text=owner.names[k]+(amount==""?"":" · "+amount);
            Label("DetailState").Foreground=Ink(textColors[k]);
            Part<Border>("DetailCard").Background=Ink(owner.surfaces[k]);
            Part<Ellipse>("DetailDot").Fill=Ink(owner.colors[k]);
            var track=Part<Border>("Track");
            track.Visibility=Visible(amount!="");
            if(amount!=""){
                var columns=((Grid)track.Child).ColumnDefinitions;
                columns[0].Width=new GridLength(item.completed.Value,GridUnitType.Star);
                columns[1].Width=new GridLength(item.total.Value-item.completed.Value,GridUnitType.Star);
            }
            if(opening){detail.ScrollToTop();Action("AllTasks").Focus();}
            FocusSlot(item.slot);
        }
        void FocusSlot(int slot){
            for(int i=0;i<24;i++)outline[i].Opacity=slot==i+1?.95:0;
        }
        void Project(string slots){
            if(projected==slots)return;
            projected=slots;
            for(int i=0;i<24;i++){
                int state=slots[i]-'1';
                var cell=lamps[i];
                cell.BeginAnimation(UIElement.OpacityProperty,null);
                cell.Opacity=state<0?0:1;
                if(state<0)continue;
                lights[i].Fill=outline[i].Stroke=Ink(owner.colors[state]);
                ((DropShadowEffect)lights[i].Effect).Color=owner.palette[state];
                if(state<2 && !owner.preview && SystemParameters.ClientAreaAnimation)
                    cell.BeginAnimation(UIElement.OpacityProperty,new System.Windows.Media.Animation.DoubleAnimation(1,.4,TimeSpan.FromSeconds(2)){
                        AutoReverse=true,RepeatBehavior=System.Windows.Media.Animation.RepeatBehavior.Forever,
                        EasingFunction=new System.Windows.Media.Animation.SineEase{EasingMode=System.Windows.Media.Animation.EasingMode.EaseInOut}});
            }
        }
        void UpdateTask(Button row,RingTask item){
            int k=State(item);
            row.Tag=item;
            var status=(TextBlock)row.FindName("State");
            status.Text=owner.names[k];status.Foreground=Ink(textColors[k]);
            ((TextBlock)row.FindName("Number")).Text=item.slot==0?"排队":item.slot.ToString("00");
            ((TextBlock)row.FindName("Number")).Visibility=Visible(!String.IsNullOrWhiteSpace(item.title));
            ((TextBlock)row.FindName("Title")).Text=Title(item);
            ((TextBlock)row.FindName("Host")).Text=Host(item);
            var caption=(TextBlock)row.FindName("Description");
            caption.Text=Snippet(item);
            if(k==1){
                row.Background=Ink("#FFF5E7");
                caption.FontSize=14;caption.Foreground=Ink("#713709");
                ((TextBlock)row.FindName("Number")).Foreground=Ink(textColors[k]);
            }
            ((Ellipse)row.FindName("Dot")).Fill=Ink(owner.colors[k]);
            ((Border)row.FindName("Halo")).Background=Ink("#1C"+owner.colors[k].Substring(1));
            TimeLabel(row,item);
            System.Windows.Automation.AutomationProperties.SetName(row,Title(item)+"，"+Host(item)+"，"+owner.names[k]);
        }
        void AddTask(RingTask item,bool divider){
            var row=(Button)((DataTemplate)owner.root.Resources["WidgetRow"]).LoadContent();
            UpdateTask(row,item);
            row.Click+=delegate{More((RingTask)row.Tag);};
            row.MouseEnter+=delegate{FocusSlot(((RingTask)row.Tag).slot);};
            row.MouseLeave+=delegate{if(selected=="")FocusSlot(0);};
            row.GotKeyboardFocus+=delegate{FocusSlot(((RingTask)row.Tag).slot);};
            row.LostKeyboardFocus+=delegate{if(selected=="")FocusSlot(0);};
            if(divider)list.Children.Add(new Border{Height=1,Margin=new Thickness(40,0,12,0),Background=Ink("#E7EDF6")});
            list.Children.Add(row);rows[item.@ref]=row;
        }
        void Counts(List<RingTask> items){
            var legend=Part<WrapPanel>("WidgetLegend");
            legend.Children.Clear();
            var counts=new int[4];
            foreach(var item in items)counts[State(item)]++;
            Label("ActiveSummary").Text=counts[0]+counts[1]+" 个进行中";
            foreach(int k in new[]{1,0,2,3}){
                if(counts[k]==0)continue;
                var pair=new StackPanel{Orientation=Orientation.Horizontal,Margin=new Thickness(6,2,6,2)};
                pair.Children.Add(new Ellipse{Width=8,Height=8,Fill=Ink(owner.colors[k]),VerticalAlignment=VerticalAlignment.Center});
                pair.Children.Add(new TextBlock{FontSize=12,Text=owner.names[k]+" "+counts[k],Margin=new Thickness(6,0,0,0),Foreground=Ink("#58708C")});
                legend.Children.Add(pair);
            }
        }
        public void Render(LiveState view){
            bool valid=view!=null && view.result=="plan" && view.online=="ready" && view.slots!=null && view.slots.Length==24 && view.slots.All(c=>c>='0'&&c<='4');
            Label("HostCount").Text=valid?view.hosts+" 台主机":"待同步";
            var empty=Label("Empty");
            if(!valid){
                Reset();empty.Visibility=Visibility.Visible;
                empty.Text=view==null||view.result=="syncing"?"正在同步灯环":view.online=="offline"?"灯环离线":"暂时无法同步";
                Label("ActiveSummary").Text="Ring 24";Label("WidgetStatus").Text="";
                return;
            }
            var tasks=owner.VisibleTasks(view);
            Counts(tasks);Project(view.slots);
            int queued=Math.Max(view.overflow,tasks.Count(t=>t.slot==0));
            string status=view.mode!="tasks"?"灯环正在显示其他模式":"";
            if(queued>0)status+=(status==""?"":" · ")+"排队 "+queued;
            Label("WidgetStatus").Text=status;
            Label("WidgetStatus").Visibility=Visible(status!="");
            empty.Visibility=Visible(tasks.Count==0);empty.Text="等待 Codex 任务";
            string focus=rows.Where(p=>p.Value.IsKeyboardFocused).Select(p=>p.Key).FirstOrDefault();
            var head=tasks.FirstOrDefault(t=>t.state=="waiting");
            var first=head==null?"":head.@ref;
            if(first!="" && first!=waiting){all.ScrollToTop();focus=null;}
            waiting=first;
            // 只有行顺序或任务状态发生变化时重建列表，更新步骤时保留焦点和滚动位置。
            string order=String.Join("|",tasks.Select(t=>t.@ref+":"+t.state));
            if(order!=rowOrder){
                rows.Clear();list.Children.Clear();
                for(int i=0;i<tasks.Count;i++)
                    AddTask(tasks[i],i>0 && tasks[i-1].state!="waiting" && tasks[i].state!="waiting");
                rowOrder=order;
            }else foreach(var task in tasks)UpdateTask(rows[task.@ref],task);
            if(rows.ContainsKey(selected))More((RingTask)rows[selected].Tag);
            else{
                if(selected!=""){selected="";ClearDetail();}
                if(focus!=null&&rows.ContainsKey(focus))rows[focus].Focus();
            }
        }
    }
    List<RingTask> VisibleTasks(LiveState view){
        var result=new List<RingTask>();
        var ids=new HashSet<string>();
        var occupied=new HashSet<int>();
        foreach(var item in view.taskDetails??new RingTask[0]){
            if(item==null || item.source<1 || item.source>4 || item.slot<0 || item.slot>24 ||
               !System.Text.RegularExpressions.Regex.IsMatch(item.@ref??"",@"\A[a-f0-9]{32}\z"))continue;
            int state=Array.IndexOf(states,item.state);
            if(state<0 || (item.slot!=0 && (view.slots[item.slot-1]-'1'!=state||occupied.Contains(item.slot))) ||
               !ids.Add(item.@ref))continue;
            if(item.slot!=0)occupied.Add(item.slot);
            result.Add(item);
        }
        // 旧服务与不完整回报都以灯位为准，不从之前的计划推测任务名或远端来源。
        for(int i=0;i<24;i++){
            int state=view.slots[i]-'1';
            if(state<0||state>=states.Length||occupied.Contains(i+1))continue;
            bool local=view.allocation=="active"&&i+1>=view.first&&i+1<view.first+view.count;
            result.Add(new RingTask{@ref="slot-"+i,slot=i+1,state=states[state],local=local});
        }
        return result.OrderBy(t=>t.state=="waiting"?0:t.state=="working"?1:t.state=="done"?2:3)
            .ThenBy(t=>t.slot==0?25:t.slot).ThenBy(t=>t.source).ThenBy(t=>t.@ref,StringComparer.Ordinal).ToList();
    }
}
