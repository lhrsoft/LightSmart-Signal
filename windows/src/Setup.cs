using System;
using System.Collections.Generic;
using System.Linq;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Web.Script.Serialization;
using FilePath = System.IO.Path;
using System.Runtime.InteropServices;

[assembly:AssemblyTitle("轻智能 · Codex 状态灯")]
[assembly:AssemblyProduct("轻智能")]
[assembly:AssemblyVersion("1.7.0.0")]

partial class LiveState {
    public string phase {get;set;}
    public string source {get;set;}
    public double stamp {get;set;}
    public string result {get;set;}
    public string online {get;set;}
    public string color {get;set;}
    public string effect {get;set;}
    public int level {get;set;}
    public bool reported {get;set;}
}

class SignalChoice {
    public bool ring {get;set;}
    public string id {get;set;}
    public string name {get;set;}
    public string state {get;set;}
    public bool phone {get;set;}
    public string label {get;set;}
    public string stateText {get{return state=="ready"?"在线":state=="offline"?"离线":state=="pending"?"设置中":"需升级";}}
    public string tint {get{return state=="ready"?"#08785D":state=="offline"?"#718399":"#9C590B";}}
}

class ConfigResult {
    public bool questionPreview {get;set;}
    public bool shareTasks {get;set;}
    public string previewRevision {get;set;}
    public int trialSlot {get;set;}
    public int trialMs {get;set;}
    public bool reported {get;set;}
    public string singleId {get;set;}
    public string singleResult {get;set;}
    public string selection {get;set;}
    public bool choose {get;set;}
    public bool ring {get;set;}
    public bool stored {get;set;}
    public bool tested {get;set;}
    public string region {get;set;}
    public string result {get;set;}
    public int trusted {get;set;}
    public int enabled {get;set;}
    public bool onlySignal {get;set;}
    public Dictionary<string,string> events {get;set;}
    public string savedId {get;set;}
    public string maskedKey {get;set;}
    public string phone {get;set;}
    public SignalChoice[] lights {get;set;}
}

partial class Setup {
    readonly Grid root;
    readonly bool preview;
    Window window;
    PasswordBox key;
    Button primary;
    bool busy, stored, checking, questionPreview, shareTasks;
    string previewRevision="";
    string roster="";
    int generation, subscription;
    bool closed;
    LiveState latest;
    string page="", lastRegion="cn", savedId="", singleId="", mask="", lastChoice="";
    int lookup, titleRequest;
    bool replacing, suppress;
    ListBox lights;
    Dictionary<string,string> details;
    DateTime checkedAt=DateTime.MinValue;
    const string PrimaryColor="#126BE8", Muted="#526783", Green="#08785D", Error="#BB402A";
    readonly string[] names={"工作中","等待选择","已完成","已中断"};
    readonly string[] states={"working","waiting","done","interrupted"};
    readonly string[] modes={"蓝色呼吸","橙色呼吸","绿色常亮","红色常亮"};
    readonly string[] colors={"#298BFF","#FF8600","#00DA58","#FF2828"};
    readonly string[] surfaces={"#EBF4FF","#FFF3E4","#EAF9F2","#FFF0EF"};
    readonly Button[] choices=new Button[4];
    int lit=-1;
    string illuminated="";

    static Stream Asset(string name){return Assembly.GetExecutingAssembly().GetManifestResourceStream(name);}
    static BitmapSource ImageAsset(string name){
        using(var stream=Asset(name)){
            return BitmapFrame.Create(stream,BitmapCreateOptions.PreservePixelFormat, BitmapCacheOption.OnLoad);
        }
    }
    static SolidColorBrush Ink(string color){return new SolidColorBrush((Color)ColorConverter.ConvertFromString(color));}
    T Find<T>(string name) where T:class { return (T)root.FindName(name); }
    TextBlock Text(string name){return Find<TextBlock>(name);}
    Button Btn(string name){return Find<Button>(name);}
    RadioButton R(string name){return Find<RadioButton>(name);}
    void Show(string name,bool visible){Find<FrameworkElement>(name).Visibility=visible?Visibility.Visible:Visibility.Collapsed;}
    void Tell(string message, string color=Muted){Text("Note").Text=message; Text("Note").Foreground=Ink(color);}
    string Region(){return R("US").IsChecked==true?"us":"cn";}
    bool UseSaved(){return stored && Region()==lastRegion && !replacing && key.Password.Length==0 && mask.Length>0;}
    void Saved(ConfigResult r){
        bool changed=singleId!=(r.singleId??"") || savedId!=r.savedId || lastRegion!=r.region || mask!=r.maskedKey || isRing!=r.ring ||
            previewRevision!=(r.previewRevision??"") || stored!=r.stored;
        if(changed){
            ++subscription;
            CloseOverview();
            latest=null;
            Light(-1);
            singleId=r.singleId??"";
            isRing=r.ring;
            ClearRing();
            Feedback("");
        }
        stored=r.stored;
        previewRevision=r.previewRevision??"";
        UpdateNotice(r.questionPreview,r.shareTasks);
        Show("OpenOverview",stored&&isRing);
        lastRegion=r.region=="us"?"us":"cn";savedId=r.savedId??"";
        mask=Regex.IsMatch(r.maskedKey??"", @"\Als_key_[\w-]{3}\*{8}[\w-]{4}\z")?r.maskedKey:"";
        Text("GuideKey").Text=mask;
        if(changed){
            ++titleRequest;
            // 设备名只用于展示，始终用完整 ID 匹配。断网时用型号和当前设备尾号。
            DeviceName(singleId!=""?"开放灯 01 + Ring 24":(isRing?"Ring 24":"开放灯")+(savedId.Length>=4?" · "+savedId.Substring(savedId.Length-4).ToUpperInvariant():""));
            if(stored && page!="Form")ReadDeviceName();
        }
        if(page=="Guide")ProductMode(isRing);
    }
    void DeviceName(string name){
        if(String.IsNullOrWhiteSpace(name))return;
        Text("DeviceTitle").FontSize=singleId!=""?20:25;
        Text("DeviceTitle").Text=name;
        Text("DeviceTitle").ToolTip=name;
    }
    async void ReadDeviceName(){
        if(preview||closed||String.IsNullOrEmpty(savedId))return;
        int ticket=titleRequest;
        string region=lastRegion;
        var result=await Task.Run(()=>Call("discover","",region,true));
        ApplyNames(ticket,result);
    }
    void ApplyNames(int ticket,ConfigResult result){
        if(closed||ticket!=titleRequest||result.result!="ok"||result.lights==null||
           result.region!=lastRegion||result.savedId!=savedId||(result.singleId??"")!=singleId||result.maskedKey!=mask)return;
        if(result.choose && page=="Guide" && !busy){
            ResetInput();Go("Form");
            return;
        }
        var matches=result.lights.Where(item=>item.id==savedId&&item.ring==isRing).ToArray();
        if(matches.Length==1){
            var single=result.lights.SingleOrDefault(item=>item.id==singleId&&!item.ring);
            if(single!=null)PairTitle(DeviceLabel(single,result.lights)+" + "+DeviceLabel(matches[0],result.lights));
            else if(singleId=="")DeviceName(DeviceLabel(matches[0],result.lights));
        }
    }
    void PairTitle(string description){
        DeviceName("开放灯 01 + Ring 24");
        Text("DeviceTitle").ToolTip=description;
    }
    static string DeviceLabel(SignalChoice item,SignalChoice[] list){
        if(!list.Any(v=>v.id!=item.id && v.name==item.name))return item.name;
        // 重名时才显示能区分两台设备的最短尾号，避免长设备名挤掉识别信息。
        int size=4;
        while(size<32 && list.Any(v=>v.id!=item.id && v.id.EndsWith(item.id.Substring(item.id.Length-size),StringComparison.Ordinal)))size+=2;
        return item.id.Substring(item.id.Length-size).ToUpperInvariant()+" · "+item.name;
    }
    void ResetInput(){
        suppress=true;
        key.Clear(); replacing=false;
        R(lastRegion=="us"?"US":"China").IsChecked=true;
        suppress=false;lastChoice="";
    }
    void EmptyList(string hint){
        ++lookup;
        roster="";
        lights.ItemsSource=null;lights.IsEnabled=false;
        Text("Found").Text="";Show("LampHint",true);Text("LampHint").Text=hint;
        Btn("Refresh").IsEnabled=false;
        primary.IsEnabled=false;
    }
    void Hint(){
        if(page!="Form"||busy||suppress)return;
        var text=key.Password.Trim();
        bool saved=UseSaved();
        Show("Hint",key.Password.Length==0);
        var hint=Text("Hint");
        hint.FontFamily=saved?new FontFamily("Consolas"):new FontFamily("Microsoft YaHei UI");
        hint.Text=saved?mask:"粘贴开发者 Key";
        hint.Foreground=Ink(saved?"#1E3C63":"#6A7D99");
        Show("ChangeKey",stored&&Region()==lastRegion);
        Btn("ChangeKey").Content=saved?"更换":"恢复";
        EmptyList("粘贴 Key 后自动查找");
        if(saved||Regex.IsMatch(text,@"\Als_key_[A-Za-z0-9_-]{43}\z")){
            Discover(false);return;
        }
        if(text.Length==0)Tell(stored&&Region()!=lastRegion?"请使用新地区的 Key。":replacing?"重置后，旧 Key 会失效。":"");
        else Tell("请复制完整的开发者 Key。",text.Length>=50?Error:Muted);
    }
    void FillLights(SignalChoice[] list,string previous){
        Text("Found").Text="共 "+list.Length+" 盏";
        if(list.Length==0){
            Text("LampHint").Text="账号下暂无开放灯";
            Tell("在轻智能添加设备后点「刷新」。");
            return;
        }
        foreach(var entry in list)
            entry.label=(entry.ring?"Ring 24":"开放灯 01")+" · "+DeviceLabel(entry,list);
        selecting=true;
        try{
            lights.ItemsSource=list;
            lights.IsEnabled=true;
            var ids=previous.Split('+');
            foreach(var entry in list)
                if(ids.Contains(entry.id))lights.SelectedItems.Add(entry);
            if(list.Length==1 && previous=="" && (!UseSaved()||list[0].id==savedId))
                lights.SelectedItem=list[0];
        }finally{selecting=false;}
        Show("LampHint",false);
        Selected(null);
    }
    bool selecting;
    void Selected(SelectionChangedEventArgs change){
        if(selecting||page!="Form"||busy)return;
        if(change!=null && change.AddedItems.Count==1){
            var added=(SignalChoice)change.AddedItems[0];
            selecting=true;
            try{
                foreach(var old in lights.SelectedItems.Cast<SignalChoice>().Where(x=>x!=added&&x.ring==added.ring).ToArray())
                    lights.SelectedItems.Remove(old);
            }finally{selecting=false;}
        }
        var items=lights.SelectedItems.Cast<SignalChoice>().ToArray();
        lastChoice=String.Join("+",items.Select(x=>x.id));
        primary.Content=items.Length>1?"确认使用两盏灯":"确认使用这盏灯";
        primary.IsEnabled=items.Length>0 && items.All(x=>x.state=="ready");
        ProductMode(items.Any(x=>x.ring));
        var blocked=items.FirstOrDefault(x=>x.state!="ready");
        if(blocked!=null)Tell((blocked.ring?"Ring 24":"开放灯 01")+" · "+Explain(blocked.state),Error);
        else if(items.Length>1)Tell("01 显示汇总状态，Ring 24 每个任务一颗灯。");
        else if(lights.Items.Cast<SignalChoice>().Any(x=>x.ring) && lights.Items.Cast<SignalChoice>().Any(x=>!x.ring))
            Tell("可同时勾选开放灯 01 和 Ring 24，每种型号选一盏。");
        else Tell(items.Length==0?"请勾选接收状态的灯。":items[0].ring?"确认后切回 AI 状态，每个任务一颗灯。":"已选中开放灯 01。");
    }
    async void Discover(bool refresh){
        if(page!="Form"||busy)return;
        string region=Region(), previous=lastChoice;
        bool reuse=UseSaved();
        EmptyList("正在查找开放灯…");
        int request=lookup;
        Tell("");
        if(preview)return;
        if(!refresh)await Task.Delay(420);
        if(request!=lookup||page!="Form")return;
        string input=reuse?"":key.Password.Trim();
        var r=await Task.Run(()=>Call("discover",input,region,reuse));
        input=null;
        if(request!=lookup||page!="Form")return;
        Btn("Refresh").IsEnabled=true;
        if(r.result!="ok"||r.lights==null){
            Text("LampHint").Text="暂时无法获取设备列表";
            Tell(Explain(r.result),Error);return;
        }
        roster=r.selection;
        if(!refresh && reuse && !r.choose && r.savedId==savedId && (r.singleId??"")==singleId)
            previous=savedId+(singleId!=""?"+"+singleId:"");
        FillLights(r.lights,previous);
    }
    void Back(){
        ++lookup; ResetInput();Go("Guide");Check();
    }
    public Setup(bool isPreview){
        preview=isPreview;
        using(var stream=Asset("Setup.xaml")) root=(Grid)XamlReader.Load(stream);
        Find<Border>("Brand").Background=new ImageBrush(ImageAsset("App.png"));
        Find<Image>("Product").Source=ImageAsset("Light.png");
        RenderOptions.SetBitmapScalingMode(Find<Border>("Brand"),BitmapScalingMode.HighQuality);
        key=Find<PasswordBox>("Key"); primary=Btn("Primary");
        lights=Find<ListBox>("Lights");
        lights.SelectionChanged+=(s,e)=>Selected(e);
        Btn("Refresh").Click+=delegate{Discover(true);};
        Btn("ChangeKey").Click+=delegate{
            bool change=UseSaved();suppress=true;key.Clear();replacing=change;lastChoice="";suppress=false;
            Hint();if(change)key.Focus();
        };
        RoutedEventHandler regionChanged=delegate{
            if(suppress||page!="Form")return;
            suppress=true;key.Clear();replacing=false;suppress=false;lastChoice="";Hint();
        };
        R("China").Checked+=regionChanged;R("US").Checked+=regionChanged;
        key.PasswordChanged+=delegate{
            if(suppress)return;
            if(key.Password.Length>0)replacing=true;
            lastChoice="";Hint();
        };
        key.GotKeyboardFocus+=delegate{Find<Border>("KeyBorder").BorderBrush=Ink(PrimaryColor);};
        key.LostKeyboardFocus+=delegate{Find<Border>("KeyBorder").BorderBrush=Ink("#C7D5E8");};
        Btn("Paste").Click+=delegate{
            try{
                if(!Clipboard.ContainsText()) {Tell("剪贴板中没有文本，请输入完整的开发者 Key。",Error);return;}
                string value=Clipboard.GetText().Trim();
                if(!Regex.IsMatch(value,@"^ls_key_[A-Za-z0-9_-]{43}$")) {Tell("剪贴板中没有完整的开发者 Key，请重新复制。",Error);return;}
                key.Password=value; key.Focus(); key.SelectAll();
            }catch{Tell("暂时无法访问剪贴板，请使用 Ctrl+V。",Error);}
        };
        Btn("Back").Click+=delegate{Back();};
        Btn("SeeEvents").Click+=delegate{Go("Details");};
        Btn("SeeNotifications").Click+=delegate{Go("Notifications");};
        Btn("OpenOverview").Click+=delegate{OpenOverview();};
        R("GenericNotice").Checked+=delegate{NoticeChanged();};
        R("QuestionNotice").Checked+=delegate{NoticeChanged();};
        Btn("CopyRequest").Click+=delegate{
            try{
                Clipboard.SetText(@"请读取 %LOCALAPPDATA%\LightSmart\Signal\app\instructions.json，为我连接本机 Codex 和开放灯。让我勾选一盏灯或各一盏开放灯 01 和 Ring 24，确认前不要推送。只追加缺失的联动，不改已有设置，不读取密钥，信任操作由我完成。");
                Feedback("已复制",Green);
            } catch { Feedback("请稍后重新复制。",Error); }
        };
        Btn("RefreshTrust").Click+=delegate{Check();};
        Btn("Edit").Click+=delegate{ResetInput();Go("Form");};
        primary.Click+=delegate{
            if(busy)return;
            switch(page){
                case "Details":Go("Guide");Check();break;
                case "Notifications":SaveNotice();break;
                case "Form":SaveConnection();break;
                case "Error":Start();break;
            }
        };
        for(int i=0;i<4;i++)AddChoice(i);
        SetupRing();
    }
    void AddChoice(int i){
        var row=new StackPanel{Orientation=Orientation.Horizontal, Width=88};
        var dot=new Grid{Width=19,Height=19,Margin=new Thickness(0,0,10,0)};
        dot.Children.Add(new Ellipse{Fill=Ink(colors[i]),Opacity=.14});
        dot.Children.Add(new Ellipse{Fill=Ink(colors[i]),Width=10,Height=10});
        row.Children.Add(dot);
        row.Children.Add(new TextBlock{Text=names[i],FontSize=14,FontWeight=FontWeights.SemiBold,VerticalAlignment=VerticalAlignment.Center});
        var b=new Button{Content=row,Height=48,Margin=new Thickness(4),Foreground=Ink("#203B61"),Background=Ink("#FBFDFF"),ToolTip=modes[i]+"，同时向手机发送测试通知"};
        System.Windows.Automation.AutomationProperties.SetName(b,names[i]+"，"+modes[i]+"，发送测试通知");
        b.Click+=delegate{SendState(i);};
        Find<UniformGrid>("Legend").Children.Add(b); choices[i]=b;
    }
    void Light(int i){
        Illuminate(i,i<0?"":colors[i],i==0||i==1);
    }
    void Illuminate(int i,string color,bool pulse){
        var signature=color+(pulse?"b":"s");
        if(lit==i && illuminated==signature && Find<Canvas>("Diffuser").Visibility==Visibility.Visible)return;
        illuminated=signature;
        lit=i;
        var diff=Find<Canvas>("Diffuser");
        diff.BeginAnimation(UIElement.OpacityProperty,null);
        Show("Diffuser",color.Length>0);
        for(int k=0;k<choices.Length;k++){
            choices[k].Background=Ink(i==k?"#1D385A":"#FBFDFF");
            choices[k].Foreground=Ink(i==k?"#FFFFFF":"#203B61");
        }
        if(color.Length==0)return;
        Find<Rectangle>("Glow").Fill=Find<Rectangle>("Lamp").Fill=Ink(color);
        if(!preview && pulse && SystemParameters.ClientAreaAnimation){
            var breath=new DoubleAnimation(1,.16,TimeSpan.FromSeconds(2)){
                AutoReverse=true,RepeatBehavior=RepeatBehavior.Forever,
                EasingFunction=new SineEase{EasingMode=EasingMode.EaseInOut}
            };
            diff.BeginAnimation(UIElement.OpacityProperty,breath);
        }
    }
    void Display(LiveState state){
        if(state==null || state.result=="busy")return;
        if(isRing){DisplayRing(state);return;}
        int i=Array.IndexOf(states,state.phase);
        bool test=state.source=="test", offline=state.online=="offline";
        bool ok=state.result=="device_applied";
        bool pending=state.result=="queued";
        bool unconfirmed=state.result=="unconfirmed";
        bool visible=i>=0 && (ok||pending||unconfirmed) && !offline;
        bool other=state.source=="device" && ok && Regex.IsMatch(state.color??"", @"\A[A-F0-9]{6}\z") && state.level>=1 && state.level<=100;
        bool unavailable=state.result=="unavailable" || state.online=="unavailable" || state.online=="changed" || state.result=="changed";
        string title, info;
        if(unavailable){
            title="暂时无法同步";info="请检查开放灯连接";visible=false;
        }else if(offline){
            title="开放灯离线";info="请检查电源和 Wi-Fi";
        }else if(state.result=="off"){
            title="开放灯已熄灭";info="再次亮灯后自动同步";
        }else if(state.result=="unknown"){
            title="暂时无法读取灯色";info="请在轻智能 App 中检查固件版本";
        }else if(other){
            title="开放灯已亮";info=(state.effect=="breathe"?"呼吸":"常亮")+" · 亮度 "+state.level+"%";
            visible=true;
        }else if(i<0){
            title="等待 Codex 任务";info="联动后将在这里显示灯色";
        }else if(!visible){
            title="灯光未同步"; info=names[i]+" · "+modes[i]+"未确认";
        }else{
            title=test?"手动试灯":"Codex "+names[i];
            info=modes[i]+" · "+(ok?(state.reported?"亮度 "+state.level+"%":"设备已确认"):pending?"等待设备确认":"未收到设备确认");
        }
        if(!busy && !test && latest!=null && (state.stamp!=latest.stamp||state.source!=latest.source))
            Feedback("");
        latest=state;
        string ink=visible?(other?"#"+state.color:colors[i]):"#778BA5";
        if(visible && other)Illuminate(-1,ink,state.effect=="breathe");
        else Light(visible?i:-1);
        Text("LiveTitle").Text=title;
        Text("LiveMode").Text=info;
        Find<Border>("LivePanel").Background=Ink(visible?(other?"#17"+state.color:surfaces[i]):"#F1F5FA");
        Find<Ellipse>("LiveDot").Fill=Find<Ellipse>("LiveHalo").Fill=Ink(ink);
        Find<Ellipse>("LiveDot").Stroke=Ink("#220E2747");
        var badge=Find<Border>("SavedBadge");
        bool online=state.online=="ready";
        badge.Background=Ink(offline?"#EEF2F6":"#E3F7F0");
        Text("SavedText").Text=offline?"离线":online?"在线":"已配置";
        Text("SavedText").Foreground=Ink(offline?Muted:Green);
    }
    // 主界面和小组件共用一次只读订阅。最后一个观察窗口退出时关闭管道。
    bool Watching(int ticket){
        return !closed && ticket==subscription && stored && (page=="Guide" || overview!=null);
    }
    async void Watch(){
        int ticket=++subscription;
        if(preview || !Watching(ticket))return;
        string id=savedId,region=lastRegion;
        var json=new JavaScriptSerializer();
        string expected=json.Serialize(new{deviceId=id,region=region,ring=isRing,singleId=singleId,previewRevision=previewRevision});
        int failures=0;
        while(Watching(ticket)){
            try{
                var info=Worker("live.py","");
                using(var proc=Process.Start(info)){
                    proc.BeginErrorReadLine();
                    using(var pipe=proc.StandardInput){
                        await pipe.WriteLineAsync(expected);
                        string previous=null;
                        while(Watching(ticket)){
                            await pipe.WriteLineAsync("poll");
                            var line=await proc.StandardOutput.ReadLineAsync();
                            if(!Watching(ticket))return;
                            if(String.IsNullOrEmpty(line))break;
                            failures=0;
                            if(busy){previous=null;}
                            else if(previous!=line){
                                var view=json.Deserialize<LiveState>(line);
                                if(view!=null && (view.online=="changed" || view.result=="changed")){
                                    ++subscription;latest=null;CloseOverview();
                                    if(!closed)Start();
                                    return;
                                }
                                if(page=="Guide")Display(view);
                                else if(isRing){latest=view;FilterDetails(view);RefreshOverview(view);}
                                previous=line;
                            }
                            await Task.Delay(isRing?1000:350);
                        }
                    }
                }
            }catch{}
            if(!Watching(ticket))return;
            if(!busy){
                latest=new LiveState{result="unavailable"};
                if(page=="Guide")Display(latest);
                else RefreshOverview(latest);
            }
            failures=Math.Min(failures+1,5);
            await Task.Delay(failures==5?30000:failures*1500);
        }
    }
    void Go(string next){
        if(overview==null)++subscription;
        page=next;
        ++lookup;
        foreach(var p in new[]{"Form","Guide","Details","Notifications","Error"})Show(p,p==next);
        bool home=next=="Guide";
        primary.IsEnabled=!busy;
        primary.IsDefault=!home;
        Show("TestArea",home);
        Show("ProductCaption",!home);
        Show("ProductIntro",next=="Form");
        Show("Note",!home && next!="Details");
        Show("Receipt",home);
        Show("Actions",!home);
        Show("Back",next=="Notifications"||next=="Form"&&stored);
        ProductMode(isRing);
        Show("Diffuser",!isRing && home && lit>=0);
        if(home){
            if(latest!=null)Display(latest);
            else{
                Text("LiveTitle").Text="正在读取灯光";
                Text("LiveMode").Text="";
                Find<Border>("LivePanel").Background=Ink("#F1F5FA");
                Find<Ellipse>("LiveDot").Fill=Find<Ellipse>("LiveHalo").Fill=Ink("#778BA5");
                Text("SavedText").Text="已配置";
                Light(-1);
            }
            if(overview==null)Watch();
        }
        Tell("");
        switch(next){
            case "Form":
                Text("FormTitle").Text=stored?"选择接收状态的灯":"连接开放灯";
                primary.Content="确认使用这盏灯";Hint();break;
            case "Details":
                primary.Content="返回";
                EventDetails();
                break;
            case "Notifications":
                Text("NoticeTitle").Text=isRing?"通知与同步":"iPhone 通知内容";
                Text("NoticeIntro").Text=isRing?"选择桌面小组件和 iPhone 通知显示的内容。":"本机 Codex 等你选择时，通知将显示以下内容。";
                Text("QuestionTitle").Text=isRing?"任务详情":"具体问题";
                Text("QuestionHint").Text=isRing?"同步任务名、进度和待答问题，手机显示具体问题。":"例如「要把新版本安装到测试手机吗？」";
                Text("GenericHint").Text=isRing?"只显示灯位和状态，不同步任务文字。":"Codex 正在等待你的选择，请回到电脑查看。";
                Text("NoticePrivacy").Text=isRing?"同一账号的主机可查看同步的详情。问题经轻智能和 Apple 推送，可能显示在 iPhone 锁屏上。":"具体问题会经轻智能和 Apple 发送到同一账号已订阅的 iPhone，可能显示在锁屏上。";
                System.Windows.Automation.AutomationProperties.SetName(R("QuestionNotice"),Text("QuestionTitle").Text);
                System.Windows.Automation.AutomationProperties.SetHelpText(R("QuestionNotice"),Text("NoticePrivacy").Text);
                System.Windows.Automation.AutomationProperties.SetHelpText(R("GenericNotice"),Text("GenericHint").Text);
                R(questionPreview?"QuestionNotice":"GenericNotice").IsChecked=true;
                NoticeChanged();
                break;
            case "Error":primary.Content="重试";break;
        }
    }
    void UpdateNotice(bool showQuestion,bool share){
        shareTasks=isRing&&share&&showQuestion;
        questionPreview=isRing?shareTasks:showQuestion;
        Btn("SeeNotifications").Content=(isRing?"通知与同步":"通知内容")+" · "+(questionPreview?(isRing?"任务详情":"具体问题"):"通用提醒")+" ›";
        if(isRing && latest!=null){FilterDetails(latest);RefreshOverview(latest);}
    }
    bool ShareRequested(){return isRing && R("QuestionNotice").IsChecked==true;}
    void NoticeChanged(){
        if(page!="Notifications"||busy)return;
        bool available=stored && !String.IsNullOrEmpty(previewRevision);
        Find<StackPanel>("Notifications").IsEnabled=available;
        bool showQuestion=R("QuestionNotice").IsChecked==true;
        primary.IsEnabled=available && (showQuestion!=questionPreview || ShareRequested()!=shareTasks);
        primary.Content="保存";
        Tell(available?"":"请返回并重新读取连接设置。",Error);
    }
    async void SaveNotice(){
        if(busy||page!="Notifications"||!primary.IsEnabled||!stored||previewRevision=="")return;
        bool requested=R("QuestionNotice").IsChecked==true;
        bool share=ShareRequested();
        if(requested==questionPreview && share==shareTasks)return;
        string region=lastRegion,id=savedId,other=singleId,revision=previewRevision;
        Busy(true,"正在保存…");Tell("");
        ConfigResult response=await Task.Run(()=>Call("preview_mode","",region,true,id,
            requested?"question":"generic","",false,other,revision,share));
        if(closed||page!="Notifications")return;
        Busy(false,"");
        NoticeResult(response,requested,revision);
    }
    void NoticeResult(ConfigResult response,bool requested,string revision){
        NoticeChanged();
        if(response.result=="ok" && response.questionPreview==requested && response.shareTasks==ShareRequested() &&
           response.previewRevision==revision && revision==previewRevision){
            UpdateNotice(requested,response.shareTasks);
            primary.IsEnabled=false;
            primary.Content="已保存";
            Tell(requested?(isRing?"已选择显示任务详情。":"已选择显示具体问题。"):"已选择通用提醒。",Green);
        }else if(response.result=="wrong_device"||response.result=="missing"||
                 revision!=previewRevision||response.result=="ok"){
            primary.IsEnabled=false;
            Find<StackPanel>("Notifications").IsEnabled=false;
            latest=null;CloseOverview();
            Tell("连接设置已更改，请返回后重新选择。",Error);
        }else{
            Tell("通知内容未保存，请重试。",Error);
        }
    }
    void EventDetails(){
        string[] code={"UserPromptSubmit","PreModelRequest","PostToolUse","Stop","Interrupt","SessionEnd"};
        string[] captions={"提交消息","继续工作","工具返回","回复结束","中断任务","会话关闭"};
        var box=Find<UniformGrid>("EventList");box.Children.Clear();
        for(int i=0;i<code.Length;i++){
            string id=Char.ToLowerInvariant(code[i][0])+code[i].Substring(1);
            string state=details!=null&&details.ContainsKey(id)?details[id]:"unknown";
            string label=state=="trusted"?"已信任":state=="disabled"?"已停用":state=="missing"?"未检测到":state=="review"?"待审核":state=="changed"?"请核对":"未读取";
            var row=new Grid();
            row.Children.Add(new TextBlock{Text=captions[i],FontWeight=FontWeights.SemiBold});
            row.Children.Add(new TextBlock{Text=code[i],Margin=new Thickness(85,0,0,0),Foreground=Ink(Muted),FontFamily=new FontFamily("Consolas")});
            row.Children.Add(new TextBlock{Text=label,HorizontalAlignment=HorizontalAlignment.Right,Foreground=Ink(state=="trusted"?Green:state=="review"?"#965B12":Muted)});
            box.Children.Add(row);
        }
    }
    void Progress(int count,int enabled,bool onlySignal){
        bool ready=count==6 && enabled==6;
        Show("LivePanel",ready && !isRing);
        Show("RingPanel",ready && isRing);
        Show("Membership",ready && isRing && latest!=null && latest.result=="plan");
        Show("StatusPanel",!ready);
        bool unknown=count<0 || enabled<0;
        bool missing=details!=null && details.Values.Contains("missing");
        bool changed=details!=null && details.Values.Contains("changed");
        bool disabled=enabled<6 && !unknown && !missing;
        bool steps=!ready && !unknown && !missing && !disabled;
        bool batch=steps && onlySignal && !changed;
        var title=Text("StatusTitle");
        var message=Text("StatusMessage");
        Text("Count").Text=unknown?"状态未知":"已启用并信任 "+count+" / 6";
        Show("Steps",steps);
        Show("CopyRequest",missing&&!ready&&!unknown);
        Show("StatusMessage",!steps);
        Show("RefreshTrust",!ready);
        if(ready)return;
        Find<Border>("StatusPanel").Background=Ink(unknown?"#F2F6FD":"#FFF6E6");
        var badge=Find<Border>("StatusBadge");
        badge.Background=Ink(unknown?Muted:"#BD5909");
        Text("StatusSymbol").Text=unknown?"?":"!";
        title.Foreground=Ink(unknown?"#294569":"#873800");
        if(unknown){
            title.Text="暂时无法检查自动变色";
            message.Text="打开 Codex 后点「重新检查」。";
        }else if(missing){
            title.Text="连接 Codex";
            message.Text="在 Codex 中粘贴指令并运行。";
        }else if(disabled){
            title.Text="自动变色需要启用钩子";
            message.Text="在 Codex「设置 → 钩子 → 用户配置」中启用轻智能。";
        }else{
            title.Text=changed?"轻智能钩子有变化，请核对":"开启自动变色";
            Text("ReviewLabel").Text=batch?(6-count)+" 项待审核":"待审核";
            Text("StepAction").Text=batch?"确认只有轻智能的 6 项，再点 ":"核对轻智能的命令，逐项点 ";
            Text("TrustLabel").Text=batch?"全部信任":"信任";
        }
    }
    void Busy(bool value,string activity){
        busy=value;
        foreach(var b in new[]{"Form","Guide","Legend","Primary","Back","Notifications"})Find<UIElement>(b).IsEnabled=!value;
        if(value && page!="Guide") primary.Content=activity;
    }
    static string Explain(string result){
        switch(result){
            case "full":return "主机已满，请先断开一台电脑。";
            case "not_joined":return "请先连接本机，再试灯。";
            case "missing":return "此用户尚未保存开发者 Key，请重新配置连接。";
            case "choose_device":return "设备列表已变化，请刷新并重新确认要使用的灯。";
            case "bad_key":return "请填入以 ls_key_ 开头的 50 位开发者 Key。";
            case "wrong_device":return "账号中未找到所选开放灯，请刷新列表后重新选择。";
            case "region_mismatch":return "该 Key 属于其他地区，请核对轻智能 App 中的地区。";
            case "unsupported":return "设备暂不支持呼吸模式，请先更新开放灯固件。";
            case "offline":return "开放灯离线，请接通电源并等它连上 Wi-Fi 后重试。";
            case "pending":case "http_409":return "设备正在应用其他设置，请稍后再试。";
            case "queued":case "receipt_error":case "not_applied":return "尚未收到试灯确认。请检查灯是否联网，再试一次。";
            case "http_401":case "http_403":return "密钥未通过验证，请检查地区和开发者 Key。";
            case "http_422":case "ring_sync":return "灯环正在同步设置，请稍后再试。";
            case "trial_ended":return "本次试灯已结束，继续显示当前状态。";
            case "submitted":return "试灯请求已提交，尚未收到灯环回报。";
            case "http_500":case "http_502":case "http_503":return "服务暂时不可用，请稍后再试。";
            case "http_429":return "请求较频繁，请稍等一分钟后重试。";
            case "vault_error":return "无法访问 Windows 凭据管理器，请检查当前 Windows 用户。";
            case "service":return "无法读取本机配置，请检查配置器安装。";
            default:return "连接失败，请检查网络和所选地区后重试。";
        }
    }
    static ProcessStartInfo Worker(string script,string op){
        return new ProcessStartInfo{
            FileName=FilePath.Combine(AppDomain.CurrentDomain.BaseDirectory,"runtime","python.exe"),
            Arguments="-I -B \""+FilePath.Combine(AppDomain.CurrentDomain.BaseDirectory,script)+"\" "+op,
            UseShellExecute=false, CreateNoWindow=true,
            WorkingDirectory=AppDomain.CurrentDomain.BaseDirectory,
            RedirectStandardInput=true, RedirectStandardOutput=true, RedirectStandardError=true
        };
    }
    ConfigResult Call(string op,string val,string region,bool useSaved=false,string deviceId="",string state="",string selection="",bool ring=false,string selectedSingle="",string revision="",bool share=false){
        if(preview) return new ConfigResult{result="service",trusted=-1,enabled=-1};
        var json=new JavaScriptSerializer();
        try{
            var info=Worker("configurator.py",op);
            using(var proc=Process.Start(info)){
                Task<string> output=proc.StandardOutput.ReadToEndAsync();
                proc.StandardError.ReadToEndAsync();
                if(op=="preview_mode")
                    proc.StandardInput.WriteLine(json.Serialize(new {region,deviceId,singleId=selectedSingle,state,previewRevision=revision,shareTasks=share}));
                else
                    proc.StandardInput.WriteLine(json.Serialize(new {region=region,key=val,useSaved=useSaved,deviceId=deviceId,selection=selection,ring=ring,singleId=op=="save"?selectedSingle:singleId,notify=op=="test",state=state}));
                proc.StandardInput.Close();
                if(!proc.WaitForExit(op=="trust"?33000:53000)){
                    try{proc.Kill();}catch{}
                } else if(proc.ExitCode==0){
                    var response=json.Deserialize<ConfigResult>(output.Result);
                    if(response!=null && !String.IsNullOrEmpty(response.result))return response;
                }
            }
        }catch{}
        return new ConfigResult{result="service",trusted=-1,enabled=-1};
    }
    async void Start(){
        Busy(true,"正在读取配置…");
        ConfigResult result=await Task.Run(()=>Call("status","",""));
        Busy(false,"");
        if(result.result=="service"||result.result=="vault_error"){Go("Error");Tell(Explain(result.result),Error);return;}
        Saved(result); ResetInput();
        Go(stored?"Guide":"Form");
        if(stored)Check();
    }
    async void Check(){
        if(busy||checking)return;
        checking=true;
        int current=++generation;
        Btn("RefreshTrust").Content="正在检查…";
        ConfigResult result=await Task.Run(()=>Call("trust","",""));
        if(current!=generation)return;
        checking=false;
        Btn("RefreshTrust").Content="重新检查";
        checkedAt=DateTime.UtcNow;
        details=result.events;
        Progress(result.trusted,result.enabled,result.onlySignal);
        if(page=="Details"){EventDetails();return;}
        if(page!="Guide"||busy)return;
        if(result.result=="vault_error"){Go("Error");Tell(Explain(result.result),Error);return;}
        if(result.result!="service"&&!result.stored){Saved(result);ResetInput();Go("Form");Tell(Explain("missing"),Error);return;}
        if(result.stored){
            int before=subscription;
            Saved(result);
            if(before!=subscription)Watch();
        }
    }
    void Feedback(string text,string color=Muted,string remedy=""){
        var outcome=Text("Outcome");
        outcome.ToolTip=null;
        outcome.Text=text;
        outcome.Foreground=Ink(color);
        outcome.FontWeight=color==Muted?FontWeights.Normal:FontWeights.SemiBold;
        Text("Remedy").Text=remedy;
        Show("Remedy",remedy.Length>0);
    }
    void Report(ConfigResult r,int i){
        bool applied=r.result=="device_applied";
        bool accepted=r.phone=="accepted";
        string phone,tip;
        switch(r.phone){
            case "accepted":phone="手机通知已提交";tip="";break;
            case "queued":phone="通知发送中";tip="";break;
            case "not_enabled":phone="未开启通知";tip="请在轻智能「设置」和 iPhone 系统设置中允许推送通知。";break;
            case "not_supported":phone="暂不支持通知";tip="请检查固件版本和所在地区的通知服务。";break;
            case "failed":phone="通知发送失败";tip="请检查 iPhone 通知权限和网络。";break;
            case "not_requested":phone="通知未发出";tip="请检查手机通知设置。";break;
            default:phone="通知待确认";tip="请查看 iPhone 的通知中心。";break;
        }
        if(applied)Display(new LiveState{phase=states[i],source="test",result="device_applied",online="ready"});
        else if(r.result=="offline")Display(new LiveState{result="idle",online="offline"});
        var lamp=applied?modes[i]+"已确认":"灯光未确认";
        Feedback(lamp+"，"+phone,applied?(accepted?Green:"#955007"):Error,applied?tip:Explain(r.result));
        Text("Outcome").ToolTip=accepted?"Apple 已受理，请在 iPhone 通知中心查看。":null;
    }
    async void SaveConnection(){
        if(busy||page!="Form")return;
        bool reuse=UseSaved();
        string input=reuse?"":key.Password.Trim();
        if(!reuse && !Regex.IsMatch(input,@"^ls_key_[A-Za-z0-9_-]{43}$")){
            key.Focus();Tell(Explain("bad_key"),Error);return;
        }
        var items=lights.SelectedItems.Cast<SignalChoice>().ToArray();
        if(items.Length==0||items.Any(x=>x.state!="ready")||items.GroupBy(x=>x.ring).Any(g=>g.Count()>1)){
            Tell("请勾选在线设备，每种型号选一盏。",Error);return;
        }
        var item=items.OrderByDescending(x=>x.ring).First();
        string other=items.Length>1?items.Single(x=>!x.ring).id:"";
        string region=Region(),id=item.id,selection=roster;
        if(String.IsNullOrEmpty(selection)){Tell(Explain("choose_device"),Error);return;}
        ++generation;++lookup;checking=false;
        Busy(true,"正在连接…");Tell("");
        ConfigResult answer=await Task.Run(()=>Call("save",input,region,reuse,id,"",selection,item.ring,other));
        input=null;Busy(false,"");
        if(answer.result=="saved" && answer.stored && answer.savedId==id && (answer.singleId??"")== (other)){
            Saved(answer);++titleRequest;
            if(other!="")PairTitle(String.Join(" + ",items.Select(x=>x.label)));
            else DeviceName(DeviceLabel(item,(SignalChoice[])lights.ItemsSource));
            ResetInput();
            Feedback(isRing?"正在获取本机灯位…":"已连接",Green);
            Go("Guide");Check();return;
        }
        primary.Content=other!=""?"确认使用两盏灯":"确认使用这盏灯";
        if(answer.result=="choose_device"){lastChoice="";EmptyList("请刷新设备列表");Btn("Refresh").IsEnabled=true;}
        Tell(Explain(answer.result),Error);
    }
    async void SendState(int i){
        if(busy||page!="Guide"||!stored)return;
        if(isRing){SendRing(i);return;}
        string id=savedId, region=lastRegion, state=states[i];
        Busy(true,"");
        Feedback("正在测试「"+names[i]+"」…",PrimaryColor);
        ConfigResult r=await Task.Run(()=>Call("test","",region,true,id,state));
        Busy(false,"");
        Report(r,i);
    }
    Window CreateMainWindow(){
        var area=SystemParameters.WorkArea;
        double scale=Math.Min(1,Math.Min((area.Width-34)/root.Width,(area.Height-65)/root.Height));
        var host=new Viewbox{Width=root.Width*scale,Height=root.Height*scale,Child=root,Stretch=Stretch.Uniform};
        window=new Window{Title="轻智能 · Codex 状态灯",WindowStartupLocation=WindowStartupLocation.CenterScreen,
            SizeToContent=SizeToContent.WidthAndHeight,ResizeMode=ResizeMode.CanMinimize,Content=host,Icon=ImageAsset("App.ico"),
            Background=Ink("#EEF4FD")};
        window.Closed+=delegate{
            window=null;
            host.Child=null;
            ringTimer.Stop();
            ++lookup;++titleRequest;++generation;checking=false;
            suppress=true;key.Clear();suppress=false;
            lights.ItemsSource=null;
            if(overview!=null){page="Overview";return;}
            closed=true;++subscription;
        };
        window.Activated+=delegate{
            if(!busy && page=="Guide" && ((DateTime.UtcNow-checkedAt).TotalSeconds>4 || Btn("RefreshTrust").Visibility==Visibility.Visible))Check();
        };
        window.Closing+=(s,e)=>{if(busy && (page=="Guide"||page=="Form"||page=="Notifications"))e.Cancel=true;};
        window.PreviewKeyDown+=(s,e)=>{if(!busy && e.Key==System.Windows.Input.Key.Escape){
            if(page=="Details"||page=="Notifications"){Go("Guide");Check();}
            else if(page=="Form"&&stored)Back();else window.Close();
        }};
        return window;
    }
    void Run(){
        var app=new Application{ShutdownMode=ShutdownMode.OnLastWindowClose};
        var main=CreateMainWindow();
        main.ContentRendered+=delegate{Start();};
        app.Run(main);
    }
    [DllImport("shell32.dll",CharSet=CharSet.Unicode)]
    static extern int SetCurrentProcessExplicitAppUserModelID(string appID);
    [STAThread]
    static int Main(string[] args){
        if(args.Length!=0)return 2;
        try{
            SetCurrentProcessExplicitAppUserModelID("LightSmart.Signal.Desktop");
            new Setup(false).Run();
            return 0;
        } catch {
            MessageBox.Show("无法打开配置器，请检查安装文件。","轻智能",MessageBoxButton.OK,MessageBoxImage.Warning);
            return 1;
        }
    }
}
