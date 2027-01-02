"""封存新的独立授权助手。旧助手的源文件、二进制和访问身份都保留。"""
from pathlib import Path
import json,hashlib,sys,subprocess,os,re,shutil,tempfile
root=Path(__file__).resolve().parents[1]
build=root/'.build'
lock=root/'license/v3-resume-lock.json'
frozen=build/'pinned-helpers/resume/license-helper-v3'
if '--freeze' in sys.argv:frozen.parent.mkdir(exist_ok=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
keys=json.loads((root/'license/v3-public.json').read_text())
if sorted(keys)!=['main','next','update'] or len(set(keys.values()))!=3 or any(not re.fullmatch(r'[\w-]{43}',v,re.ASCII) for v in keys.values()):sys.exit('签发公钥不正确')
s=(root/'license/License.swift').read_text()
def rewrite(a,b):
    global s
    if s.count(a)!=1:sys.exit('旧助手模板有变，拒绝重新生成')
    s=s.replace(a,b)
rewrite('http://127.0.0.1:41871','https://aitrading1000.com')
rewrite('"model":"Mac"','"model":hardwareName()')
rewrite('body=["dev":dev,"lic":lic]',r'body=["dev":dev,"lic":lic,"os":"\(os.majorVersion).\(os.minorVersion)","version":clientVersion]')
rewrite('if [400,403].contains(h.statusCode){throw Failure.denied}', 'if h.statusCode==403,(try? parse(data))?["error"] as? String=="授权码或设备验证失败"{throw Failure.denied}')
rewrite('请检查网络、时间或体验服务','请检查网络和系统时间')
rewrite('if op != "updates" {','if op != "updates" && op != "download" {')
rewrite('if op=="updates"{','if op=="updates" || op=="download"{\n  try require(["ACTIVE","UNSAFE"].contains(result["state"] as? String ?? ""))')
i=s.index('   result["versions"]=')
s=s[:i]+'''   let selected=try releases.filter{($0["version"] as? String ?? "").compare(clientVersion,options:.numeric) == .orderedDescending}.map{try Update($0,clientVersion)}
   result["versions"]=selected.map{$0.version}
   result["releases"]=selected.map{$0.summary}
   if op=="download"{
    guard let wanted=action["code"] as? String, let choice=selected.first(where:{$0.version==wanted}) else{throw Failure.invalid}
    let lease=try parse(JSONEncoder().encode(record.envelope))
    try await choice.download(dir,key) {
     let (reply,_)=try await request("/api/updates",lease,key,trusted>0 ? trusted*1000 : nil)
     guard let list=try JSONSerialization.jsonObject(with:reply) as? [Object],
           let exact=list.first(where:{$0["version"] as? String==wanted}) else{throw Failure.invalid}
     return try Update(exact,clientVersion)
    }
    result["downloaded"]=choice.summary
   }
'''+s[s.index('\n  }',i):]
s+='\\n'.replace('\\n','\n')+'let publicKeys:[String:String]=['+','.join('"'+k+'":"'+v+'"' for k,v in sorted(keys.items()))+']\nlet testService="com.wenruiwei.tradingagent.deepseek.license-v3"\n'
ext=root/'license/UpdateV3.swift'
info={'generated':hashlib.sha256(s.encode()).hexdigest(),'update':sha(ext)}
with tempfile.TemporaryDirectory(dir=build) as folder:
    p=Path(folder)/frozen.name
    if '--freeze' in sys.argv:
        if lock.exists() or frozen.exists():sys.exit('拒绝覆盖已封存的助手')
        src=Path(folder)/'LicenseV3.swift'
        src.write_text(s)
        subprocess.run(['xcrun','swiftc','-O','-parse-as-library','-module-cache-path',build/'clang','-D','PERSONAL',src,ext,'-o',p],check=True)
        p.chmod(0o500)
        os.link(p,frozen)
        lock.write_text(json.dumps(dict(info,sha256=sha(frozen)),indent=2)+'\n')
    else:
        wanted=json.loads(lock.read_text())
        if frozen.is_symlink() or wanted!=dict(info,sha256=sha(frozen)):sys.exit('授权助手 V3 不匹配')
        shutil.copyfile(frozen,p)
        p.chmod(0o700)
        if sha(p)!=wanted['sha256']:sys.exit('授权助手复制失败')
        os.replace(p,build/'resources'/p.name)
