import Foundation
import CryptoKit
import IOKit
import Darwin

func hardwareName()->String {
 let node = IORegistryEntryFromPath(kIOMainPortDefault,"IODeviceTree:/product")
 guard node != 0 else {return "Mac"}
 defer { IOObjectRelease(node) }
 guard let data=IORegistryEntryCreateCFProperty(node,"product-name" as CFString,kCFAllocatorDefault,0)?.takeRetainedValue() as? Data,let name=String(data:data,encoding:.utf8) else{return "Mac"}
 return ["MacBook Pro","MacBook Air","Mac mini","iMac","Mac Studio","Mac Pro"].first(where:{name.hasPrefix($0)}) ?? "Mac"
}

struct Update {
 let version:String,size:Int,digest:String,url:URL,summary:Object
 init(_ row:Object,_ current:String) throws {
  guard let v=row["version"] as? String,v.range(of:"^(0|[1-9][0-9]{0,4})([.](0|[1-9][0-9]{0,4})){2}$",options:.regularExpression) != nil,
        v.compare(current,options:.numeric) == .orderedDescending,
        let length=row["size"] as? Int,(1...1500000000).contains(length),
        let hash=row["sha"] as? String,hash.range(of:"^[a-f0-9]{64}$",options:.regularExpression) != nil,
        let link=row["url"] as? String,link.range(of:"^https://aitrading1000[.]com/api/file/[a-zA-Z0-9_-]{32}$",options:.regularExpression) != nil,
        let address=URL(string:link),let sig=row["signature"] as? String,let pin=publicKeys["update"] else {throw Failure.invalid}
  let material=bytes(["MoneyAgent/update/v2","com.wenruiwei.tradingagent.deepseek",v,String(length),hash].joined(separator:"\n"))
  let signing=try Signing.PublicKey(rawRepresentation:decode(pin))
  try require(signing.isValidSignature(try decode(sig),for:material))
  version=v;digest=hash;size=length;url=address
  summary=row.filter{["version","security","notes","minOS","issued","size","sha"].contains($0.key)}
 }
 // 网址、设备签名、通行证不离开助手。URL 每轮重新获取，续下载按内容摘要定位。
 func download(_ dir:URL,_ key:Signing.PrivateKey,renew:() async throws -> Update) async throws {
  let file=dir.appendingPathComponent(digest+".part")
  let fd=open(file.path,O_RDWR|O_CREAT|O_NOFOLLOW|O_CLOEXEC,0o600)
  guard fd>=0 else{throw Failure.storage}
  let destination=FileHandle(fileDescriptor:fd,closeOnDealloc:true)
  defer {try? destination.close()}
  var st=stat()
  try require(fstat(fd,&st)==0 && st.st_mode&S_IFMT==S_IFREG && st.st_uid==getuid() && st.st_nlink==1 && st.st_size<=size)
  var offset=Int(try destination.seekToEnd())
  let cfg=URLSessionConfiguration.ephemeral
  cfg.timeoutIntervalForRequest=20;cfg.timeoutIntervalForResource=100;cfg.urlCache=nil;cfg.httpShouldSetCookies=false
  let session=URLSession(configuration:cfg,delegate:NoRedirect(),delegateQueue:nil)
  defer {session.invalidateAndCancel()}
  var grant=GrantWindow(url:url)
  while offset<size {
   if grant.expiring {
    let fresh=try await renew()
    try require(fresh.version==version && fresh.digest==digest && fresh.size==size)
    grant.replace(fresh.url)
   }
   let url=grant.url
   let end=min(size,offset+8*1024*1024)-1
   let nonce=UUID().uuidString,now=String(wallClock()),range="bytes=\(offset)-\(end)"
   let hash=sha(try json(["range":range]))
   let message=bytes(["moneyagent-request-v1",url.path,now,nonce,hash].joined(separator:"\n"))
   var req=URLRequest(url:url)
   req.setValue(range,forHTTPHeaderField:"Range")
   req.setValue(now,forHTTPHeaderField:"X-Device-Time")
   req.setValue(nonce,forHTTPHeaderField:"X-Device-Nonce")
   req.setValue(b64(try key.signature(for:message)),forHTTPHeaderField:"X-Device-Signature")
   let (data,res)=try await session.data(for:req)
   if let response=res as? HTTPURLResponse,grant.retry(status:response.statusCode,offset:offset){continue}
   guard let h=res as? HTTPURLResponse,h.statusCode==206,h.value(forHTTPHeaderField:"Content-Range")=="bytes \(offset)-\(end)/\(size)",data.count==end-offset+1 else {throw Failure.offline}
   try destination.write(contentsOf:data);offset+=data.count
  }
  try destination.synchronize();try destination.seek(toOffset:0)
  var hasher=SHA256()
  while let part=try destination.read(upToCount:1048576),!part.isEmpty{hasher.update(data:part)}
  guard hasher.finalize().map({String(format:"%02x",$0)}).joined()==digest else{
   try FileManager.default.removeItem(at:file);throw Failure.invalid
  }
  let complete=dir.appendingPathComponent(digest+".dmg")
  try require(rename(file.path,complete.path)==0)
 }
}

struct GrantWindow {
 var url:URL
 var issued=ProcessInfo.processInfo.systemUptime
 private var retryAt:Int?
 private var expired=false
 init(url:URL){self.url=url}
 var expiring:Bool{expired || ProcessInfo.processInfo.systemUptime-issued>=525}
 mutating func replace(_ next:URL){
  url=next
  expired=false
  issued=ProcessInfo.processInfo.systemUptime
 }
 mutating func retry(status:Int,offset:Int)->Bool{
  guard status==403 && retryAt != offset else{return false}
  retryAt=offset
  expired=true
  return true
 }
}
