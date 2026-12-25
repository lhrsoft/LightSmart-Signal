using System;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Collections.Generic;
using System.Linq;
using System.Diagnostics;
using System.Security.Principal;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("轻智能 · Codex 状态灯")]
[assembly: AssemblyProduct("轻智能")]
[assembly: AssemblyVersion("1.3.2.0")]
internal static class Installer {
    const string Package = "LightSmart.Signal";
    const string App = Package + ".exe";
    const string Index = "SHA256SUMS.txt";
    const string Caption = "轻智能 · Codex 状态灯";
    static string Hash(Stream input){
        using(var h=SHA256.Create())return BitConverter.ToString(h.ComputeHash(input)).Replace("-","").ToLowerInvariant();
    }
    static string Hash(string path){
        using(var input=File.OpenRead(path))return Hash(input);
    }
    static void Require(bool ok){
        if(!ok)throw new InvalidDataException();
    }
    static void CheckDir(string dir){
        var info=new DirectoryInfo(dir);
        for(var node=info;node!=null;node=node.Parent){
            Require(!File.Exists(node.FullName));
            if(node.Exists)Require((node.Attributes & FileAttributes.ReparsePoint)==0);
        }
    }
    static string Item(string root,string name){
        Require(Regex.IsMatch(name,@"\A(?:runtime/)?[a-zA-Z0-9_.-]+\z"));
        string full=Path.GetFullPath(Path.Combine(root,name));
        Require(full.StartsWith(root+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase));
        return full;
    }
    static Dictionary<string,string> ReadManifest(string root,string digest){
        CheckDir(root);
        string list=Item(root,Index);
        Require(File.Exists(list)&&(File.GetAttributes(list)&FileAttributes.ReparsePoint)==0);
        Require(Hash(list)==digest);
        var records=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        foreach(var row in File.ReadAllLines(list,Encoding.ASCII)){
            Require(Regex.IsMatch(row,@"\A[a-f0-9]{64}  (?:runtime/)?[a-zA-Z0-9_.-]+\z"));
            string key=row.Substring(66);
            string file=Item(root,key);
            CheckDir(Path.GetDirectoryName(file));
            Require(File.Exists(file)&&(File.GetAttributes(file)&FileAttributes.ReparsePoint)==0);
            Require(Hash(file)==row.Substring(0,64));
            records.Add(key,row.Substring(0,64));
        }
        Require(records.ContainsKey(App)&&records.ContainsKey("runtime/python.exe")&&records.ContainsKey("instructions.json"));
        foreach(string dir in Directory.GetDirectories(root)){
            Require(Path.GetFileName(dir)=="runtime");
            CheckDir(dir);
            Require(Directory.GetDirectories(dir).Length==0);
        }
        Require(Directory.GetFiles(root,"*",SearchOption.AllDirectories).Length==records.Count+1);
        return records;
    }
    static void Unpack(string stage){
        using(var data=Assembly.GetExecutingAssembly().GetManifestResourceStream("Payload.zip")){
            Require(Hash(data)==Payload.Hash);
            data.Position=0;
            using(var zip=new ZipArchive(data,ZipArchiveMode.Read)){
                foreach(var e in zip.Entries){
                    string dest=Item(stage,e.FullName);
                    Directory.CreateDirectory(Path.GetDirectoryName(dest));
                    CheckDir(Path.GetDirectoryName(dest));
                    using(var source=e.Open())
                    using(var output=new FileStream(dest,FileMode.CreateNew, FileAccess.Write, FileShare.None)){
                        source.CopyTo(output);
                    }
                }
            }
        }
        ReadManifest(stage,Payload.Manifest);
    }
    static void VerifyScope(string app){
        CheckDir(app);
        string path=Item(app,Index);
        Require(File.Exists(path)&&(File.GetAttributes(path)&FileAttributes.ReparsePoint)==0);
        string hash=Hash(path);
        Require(hash==Payload.Manifest || Payload.Previous.Contains(hash));
        ReadManifest(app,hash);
    }
    static void Swap(string app,string stage,string backup,Action validate){
        // 目录同卷改名。已安装的文件、用户数据与凭据不在临时目录中。
        bool hadApp=Directory.Exists(app);
        if(hadApp)Directory.Move(app,backup);
        bool moved=false;
        try {
            Directory.Move(stage,app);
            moved=true;
            validate();
        } catch {
            if(moved)Directory.Move(app,stage);
            if(hadApp)Directory.Move(backup,app);
            throw;
        }
    }
    static bool Deploy(string root,bool verify){
        CheckDir(root);
        string app=Path.Combine(root,"app"),state=Path.Combine(root,"data");
        CheckDir(app);CheckDir(state);
        if(verify){
            Require(Directory.Exists(state));
            ReadManifest(app,Payload.Manifest);
            return false;
        }
        Directory.CreateDirectory(root);
        CheckDir(root);
        using(var guard=new FileStream(Path.Combine(root,".install.lock"),FileMode.CreateNew,FileAccess.Write,FileShare.None,1,FileOptions.DeleteOnClose)){
            if(Directory.Exists(app)){
                VerifyScope(app);
                if(Hash(Item(app,Index))==Payload.Manifest){
                    Directory.CreateDirectory(state);
                    return false;
                }
            }
            string suffix=Guid.NewGuid().ToString("N");
            string stage=Path.Combine(root,"stage-"+suffix);
            string backup=Path.Combine(root,"previous-"+suffix);
            Require(!File.Exists(stage)&&!Directory.Exists(stage)&&!Directory.Exists(backup));
            Directory.CreateDirectory(stage);
            CheckDir(stage);
            Unpack(stage);
            Directory.CreateDirectory(state);
            CheckDir(state);
            if(Directory.Exists(app))VerifyScope(app);
            Swap(app,stage,backup,delegate{ReadManifest(app,Payload.Manifest);});
            return true;
        }
    }
    static void Shortcut(string exe){
        // 已有同名快捷方式保持不动。无法创建快捷方式时，仍可正常启动。
        string programs=Environment.GetFolderPath(Environment.SpecialFolder.Programs);
        if(String.IsNullOrEmpty(programs))return;
        CheckDir(programs);
        string target=Path.Combine(programs,Caption+".lnk");
        if(File.Exists(target)||Directory.Exists(target))return;
        string temp=Path.Combine(programs,"LightSmart-"+Guid.NewGuid().ToString("N")+".lnk");
        dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic shortcut=shell.CreateShortcut(temp);
        shortcut.TargetPath=exe;
        shortcut.WorkingDirectory=Path.GetDirectoryName(exe);
        shortcut.IconLocation=exe+",0";
        shortcut.Save();
        File.Move(temp,target);
    }
    [STAThread]
    public static int Main(string[] args){
        bool silent=args.Length!=0;
        if(silent && (args.Length!=1 || (args[0]!="--verify" && args[0]!="--install")))return 2;
        try {
            bool verify=silent && args[0]=="--verify";
            if(!Environment.Is64BitOperatingSystem || Environment.OSVersion.Version.Major<10 ||
               Convert.ToInt32(Registry.GetValue(@"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full","Release",0))<528040)
                throw new InvalidOperationException("需要 Windows 10 或更新版本、x64 和 .NET Framework 4.8。");
            using(var id=WindowsIdentity.GetCurrent()){
                if(new WindowsPrincipal(id).IsInRole(WindowsBuiltInRole.Administrator))
                    throw new InvalidOperationException("请使用普通用户权限打开。");
            }
            string local=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if(String.IsNullOrEmpty(local))throw new InvalidDataException();
            string root=Path.Combine(local,"LightSmart","Signal");
            string exe=Path.Combine(root,"app",App);
            Deploy(root,verify);
            if(!verify){
                try{Shortcut(exe);}catch{}
                if(!silent)Process.Start(new ProcessStartInfo{FileName=exe, WorkingDirectory=Path.GetDirectoryName(exe),UseShellExecute=false});
            }
            return 0;
        } catch(InvalidOperationException ex){
            if(!silent)MessageBox.Show(ex.Message,Caption,MessageBoxButtons.OK,MessageBoxIcon.Information);
            return 3;
        } catch(InvalidDataException){
            if(!silent)MessageBox.Show("安装文件校验失败，请检查原安装目录或重新下载。",Caption,MessageBoxButtons.OK,MessageBoxIcon.Error);
            return 4;
        } catch{
            if(!silent)MessageBox.Show("安装未完成，请关闭配置器后重试。",Caption,MessageBoxButtons.OK,MessageBoxIcon.Warning);
            return 5;
        }
    }
}
