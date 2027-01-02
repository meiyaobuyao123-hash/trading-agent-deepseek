"""Release only the newest accepted local manifest, with a resumable MoneyAgent-only transport."""
import hashlib,json,os,plistlib,re,select,stat,subprocess as sp,sys,time,urllib.request as http
from pathlib import Path
from deployment import verify_program
root=Path(__file__).resolve().parents[1]
def require(ok,reason):
 if not ok:raise ValueError(reason)
def versions(s):
 require(isinstance(s,str) and re.fullmatch(r'0\.(17|18)\.[0-9]{1,4}',s),'发布版本格式不对')
 return tuple(map(int,s.split('.')))
def sha(f):
 h=hashlib.sha256()
 with f.open('rb') as src:
  for b in iter(lambda:src.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def select_release(rows):
 item=max(rows,key=lambda r:versions(r['version']))
 require(item['accepted'] is True and sum(r['version']==item['version'] for r in rows)==1,'最新版尚未通过安装条件')
 require(re.fullmatch('[0-9a-f]{64}',item['sha']) and type(item['size'])==int and 1024<=item['size']<=1500000000,'安装包信息不对')
 require(0<len(item['notes'])<=1500 and not re.search('[\x00-\x1f<>]',item['notes']),'更新说明格式不对')
 return item
def ssh(op):
 key=Path.home()/'.moneyagent-deploy-v5/id_ed25519'
 require(not key.is_symlink() and key.stat().st_uid==os.getuid() and stat.S_IMODE(key.stat().st_mode)==0o600,'部署身份权限不对')
 return ['/usr/bin/ssh','-F','/dev/null','-i',str(key),'-oBatchMode=yes','-oIdentitiesOnly=yes','-oIdentityAgent=none','-oStrictHostKeyChecking=yes','-oUpdateHostKeys=no','-oClearAllForwardings=yes','-oConnectTimeout=12','-oServerAliveInterval=15','-oServerAliveCountMax=3','-T','moneyagent-deploy@43.156.207.26',op]
def remote(op,data=b''):
 return json.loads(sp.check_output(ssh(op),input=data,timeout=120))
def scan(m,f):
 digest=m['sha']
 app=root/'.build/archived-release'/digest/'MoneyAgent.app'
 require(not f.is_symlink() and f.stat().st_size==m['size'] and sha(f)==digest,'镜像摘要不一致')
 require(app.resolve()==app and app.stat().st_uid==os.getuid(),'归档位置异常')
 sp.run([sys.executable,'-B','scripts/check-trade-package.py','--archived',m['version'],digest],check=True,timeout=200)
 result=plistlib.loads(sp.check_output(['hdiutil','attach','-readonly','-noautoopen','-nobrowse','-plist',f]))
 paths=[Path(x['mount-point']) for x in result['system-entities'] if 'mount-point' in x]
 try:
  require(len(paths)==1,'镜像卷数量异常')
  verify_program(app,paths[0]/app.name)
  sp.run(['codesign','--verify',paths[0]/app.name],check=True)
 finally:
  for p in paths:sp.run(['hdiutil','detach',p],check=True)
 require(sha(f)==digest,'扫描时镜像改变')
def stream(f,op,offset,size):
 p=sp.Popen(ssh(op),stdin=sp.PIPE,stdout=sp.PIPE,bufsize=0)
 start=last=shown=time.monotonic()
 sent=pos=offset;buf=b''
 try:
  os.set_blocking(p.stdin.fileno(),False)
  with f.open('rb') as src:
   src.seek(offset)
   while pos<size:
    require(time.monotonic()-last<60,'连续 60 秒未收到服务器确认')
    r,w,_=select.select([p.stdout],[p.stdin] if sent<size else [],[],1)
    if r:
     b=os.read(p.stdout.fileno(),65536)
     if not b:raise BrokenPipeError
     buf+=b
     while b'\n' in buf:
      v,buf=buf.split(b'\n',1)
      n=json.loads(v)['offset']
      require(pos<n<=size,'上传进度不对')
      pos=n;last=time.monotonic()
     if last-shown>=5 or pos==size:
      speed=(pos-offset)/max(.01,last-start)
      print(f'已传 {pos/size:.1%}，剩余约 {(size-pos)/max(1,speed):.0f} 秒',flush=True);shown=last
    if w:
     src.seek(sent)
     try:sent+=os.write(p.stdin.fileno(),src.read(min(131072,size-sent)))
     except BlockingIOError:pass
  p.stdin.close()
  require(p.wait(60)==0,'上传未完成或摘要不一致')
 finally:
  if p.poll() is None:p.terminate();p.wait()
def upload(f,m):
 size,digest=m['size'],m['sha']
 for i in range(3):
  try:
   r=remote('status '+digest)
   pos=r['offset']
   require(0<=pos<=size,'断点不对')
   if pos==size:return
   gap=size-pos-r['free']
   if gap>0:raise SystemExit(f'服务器空间不足，还差 {(gap+1048575)//1048576} MiB')
   stream(f,f'upload {digest} {size} {pos}',pos,size)
   return
  except (OSError,ValueError,sp.SubprocessError):
   if i==2:raise
   print('重新查询服务器已收字节，按断点继续。',flush=True);time.sleep(2)
def check_public(m,f):
 base='https://aitrading1000.com'
 for url in ['/download','/api/public-release','/api/download']:
  headers={'Range':'bytes=0-4095'} if url=='/api/download' else {}
  with http.urlopen(http.Request(base+url,headers=headers),timeout=25) as r:
   require(r.geturl()==base+url,'公开地址有异常跳转')
   if url=='/download':require(b'MoneyAgent' in r.read(),'下载页异常')
   elif url=='/api/public-release':
    d=json.load(r);require(d['version']==m['version'] and d['hash']==m['sha'] and d['notes']==m['notes'],'公开信息不一致')
   else:
    with f.open('rb') as src:require(r.status==206 and r.read(4096)==src.read(4096),'公开下载内容不一致')
def wait_ready():
 for _ in range(48):
  st=remote('status')
  if not st['watch']:
   require(st['alive'],'官网未运行，暂不发布')
   return st
  print('官网正在切换并观察，保持签名等待发布。',flush=True)
  time.sleep(10)
 raise TimeoutError('请稍后检查官网部署状态')
def main():
 require(__debug__,'禁止忽略断言')
 os.chdir(root);os.umask(0o077)
 m=select_release(json.loads((root/'license/releases.json').read_bytes()))
 v=m['version'];f=root/f'dist/personal/MoneyAgent_{v}_aarch64.dmg'
 print('本次只发布',v,'，',round(m['size']/1048576,2),'MiB，',m['notes'],flush=True)
 scan(m,f)
 if sys.argv[1:]==['--check']:return
 require(not sys.argv[1:],'请直接运行，不附加参数')
 st=wait_ready();prev=st['release']
 if prev and versions(prev['version'])>=versions(v):
  require(prev['version']==v and prev['sha']==m['sha'],'不允许覆盖或退回已发布版本')
 else:
  require(st['alive'] and not st['watch'],'请等待网站切换完成')
  print('本机更新签名，检查销售状态。',flush=True)
  signed=sp.check_output([root/'.build/pinned-helpers/ma-release-v5','sign',v,f],input=json.dumps(m,ensure_ascii=False).encode())
  obj=json.loads(signed)
  require(all(obj[k]==m[k] for k in ('version','size','sha','notes')),'签发内容不符')
  require(obj['mode']=='confirmed' or st['preSale'] is True,'需要本人确认发布')
  print('签名完成，准备续传。',flush=True)
  require(obj['mode']=='confirmed' or wait_ready()['preSale'] is True,'需要本人确认发布')
  upload(f,m)
  wait_ready()
  result=remote('publish',signed)
  require(result['published']==v and result['sha']==m['sha'],'发布失败')
 check_public(m,f)
 print('已核对公开接口和下载起始内容',v,m['sha'])
if __name__=='__main__':main()
