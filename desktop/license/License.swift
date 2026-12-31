import Foundation
import CryptoKit
import Security
import IOKit
import Darwin

// 本机体验专用。只有宿主可调用，通行证和设备私钥不经过网页或 Agent。
typealias Object = [String:Any]
typealias Signing = Curve25519.Signing
enum Failure: Error { case invalid, storage, offline, other, limited, denied }
func require(_ ok:Bool) throws { if !ok {throw Failure.invalid} }
func json(_ value:Any) throws -> Data {try JSONSerialization.data(withJSONObject:value, options:[.sortedKeys,.withoutEscapingSlashes])}
func parse(_ data:Data) throws -> Object {
 guard let value=try JSONSerialization.jsonObject(with:data) as? Object else {throw Failure.invalid};return value
}
func b64(_ d:Data)->String{d.base64EncodedString().replacingOccurrences(of:"+",with:"-").replacingOccurrences(of:"/",with:"_").replacingOccurrences(of:"=",with:"")}
func decode(_ s:String)throws->Data{
 let text=s.replacingOccurrences(of:"-",with:"+").replacingOccurrences(of:"_",with:"/")
 guard let d=Data(base64Encoded:text+String(repeating:"=",count:(4-s.count%4)%4)),b64(d)==s else{throw Failure.invalid};return d
}
func sha(_ data:Data)->String{SHA256.hash(data:data).map{String(format:"%02x",$0)}.joined()}
func machine()throws->String{
 #if FIXTURE
 let uuid=ProcessInfo.processInfo.environment["FIXTURE_UUID"] ?? "00000000-0000-1000-8000-0123456789AB"
 #else
 let object=IOServiceGetMatchingService(kIOMainPortDefault,IOServiceMatching("IOPlatformExpertDevice"))
 guard object != 0 else {throw Failure.storage}
 defer {IOObjectRelease(object)}
 guard let uuid=IORegistryEntryCreateCFProperty(object,"IOPlatformUUID" as CFString,kCFAllocatorDefault,0)?.takeRetainedValue() as? String, UUID(uuidString:uuid) != nil else{throw Failure.storage}
 #endif
 return String(sha(Data(("moneyagent-device-v1\n"+uuid.uppercased()).utf8)).prefix(32))
}
func bytes(_ label:String)->Data{Data(label.utf8)}
func atomic(_ data:Data,_ target:URL)throws{
 let tmp=target.deletingLastPathComponent().appendingPathComponent(UUID().uuidString)
 try data.write(to:tmp,options:.withoutOverwriting)
 guard chmod(tmp.path,0o600)==0,rename(tmp.path,target.path)==0 else {throw Failure.storage}
}
struct Storage {
 let dir:URL,device:String
 func record(_ account:String)throws->Data?{
  #if FIXTURE
  return try? Data(contentsOf:dir.appendingPathComponent(device+"-"+account))
  #else
  var q=query(account); q[kSecReturnData as String]=true;q[kSecUseAuthenticationUI as String]=kSecUseAuthenticationUIFail
  var v:CFTypeRef?
  let s=SecItemCopyMatching(q as CFDictionary,&v)
  if s==errSecItemNotFound{return nil}
  guard s==errSecSuccess,let d=v as? Data else{throw Failure.storage};return d
  #endif
 }
 func query(_ account:String)->Object{
  // Locally signed personal builds keep only their device lease in the
  // local login keychain. No fallback on failure, no iCloud synchronisation.
  #if PERSONAL
  return [kSecClass as String:kSecClassGenericPassword,kSecAttrService as String:testService,
          kSecAttrAccount as String:device+"."+account,kSecAttrSynchronizable as String:false]
  #else
  return [kSecClass as String:kSecClassGenericPassword,kSecAttrService as String:testService,
   kSecAttrAccount as String:device+"."+account,kSecAttrSynchronizable as String:false,kSecUseDataProtectionKeychain as String:true]
  #endif
 }
 func put(_ account:String,_ value:Data)throws{
  #if FIXTURE
  try atomic(value,dir.appendingPathComponent(device+"-"+account))
  #else
  var q=query(account)
  q[kSecAttrAccessible as String]=kSecAttrAccessibleWhenUnlockedThisDeviceOnly
  q[kSecValueData as String]=value
  var s=SecItemAdd(q as CFDictionary,nil)
  if s==errSecDuplicateItem && account != "device"{
   var selector=query(account);selector[kSecUseAuthenticationUI as String]=kSecUseAuthenticationUIFail
   s=SecItemUpdate(selector as CFDictionary,[kSecValueData as String:value] as CFDictionary)
  }
  guard s==errSecSuccess else{throw Failure.storage}
  #endif
 }
}
struct Envelope: Codable {let kid:String,data:String,sig:String}
struct Lease: Decodable {
 let v:Int, lic:String,dev:String,pk:String,seq:Int,iat:Int,exp:Int?,activated_at:Int?,status:String,expires_at:Int?,features:[String],min_safe_version:String,kid:String,nonce:String
}
struct Cached: Codable {
 let envelope:Envelope, high:Int
}
func verified(_ envelope:Envelope)throws ->Lease{
 guard ["main","next"].contains(envelope.kid),let pin=publicKeys[envelope.kid] else{throw Failure.invalid}
 let data=try decode(envelope.data)
 let key=try Signing.PublicKey(rawRepresentation:decode(pin))
 let sig=try decode(envelope.sig)
 try require(data.count<=4096 && key.isValidSignature(sig,for:bytes("moneyagent-lease-v1\n")+data))
 let l=try JSONDecoder().decode(Lease.self,from:data)
 let raw=try parse(data)
 try require(raw["exp"] != nil && raw["expires_at"] != nil && l.v==2 && l.kid==envelope.kid && l.seq>0 && UUID(uuidString:l.lic) != nil)
 try require(l.iat>0 && l.iat<4102444800 && (l.exp==nil || l.exp==l.iat+2592000) && (l.expires_at ?? 0)>=0 && (l.expires_at ?? 0)<10000000000)
 try require(["active","refunded","disabled"].contains(l.status) && Set(l.features).isSubset(of:["binance","cn_stock","futu"]))
 try require(l.min_safe_version.range(of:"^[0-9]+[.][0-9]+[.][0-9]+$",options:.regularExpression) != nil)
 return l
}
final class NoRedirect:NSObject,URLSessionTaskDelegate{
 func urlSession(_ session:URLSession,task:URLSessionTask,willPerformHTTPRedirection response:HTTPURLResponse,newRequest request:URLRequest,completionHandler:@escaping (URLRequest?) -> Void){completionHandler(nil)}
}
func wallClock()->Int{
 #if FIXTURE
 if let ms=Int(ProcessInfo.processInfo.environment["SIMULATE_WALL_MS"] ?? ""){return ms}
 #endif
 return Int(Date().timeIntervalSince1970*1000)
}
func request(_ route:String,_ body:Object,_ key:Signing.PrivateKey,_ correction:Int?=nil)async throws->(Data,String){
 let nonce=UUID().uuidString, ms=correction ?? wallClock()
 let raw=try json(body)
 let signed=bytes(["moneyagent-request-v1",route,String(ms),nonce,sha(raw)].joined(separator:"\n"))
 let field=route=="/api/updates" ? "lease":"body"
 let payload:Object=[field:body,"nonce":nonce,"time":ms,"sig":b64(try key.signature(for:signed))]
 var r=URLRequest(url:URL(string:"http://127.0.0.1:41871"+route)!)
 r.httpMethod="POST";r.httpBody=try json(payload);r.setValue("application/json",forHTTPHeaderField:"Content-Type")
 let c=URLSessionConfiguration.ephemeral;c.timeoutIntervalForRequest=10;c.timeoutIntervalForResource=10;c.httpShouldSetCookies=false;c.connectionProxyDictionary=[:]
 let session=URLSession(configuration:c,delegate:NoRedirect(),delegateQueue:nil)
 defer {session.invalidateAndCancel()}
 let (data,res)=try await session.data(for:r)
 guard let h=res as? HTTPURLResponse, data.count<=65536 else {throw Failure.offline}
 // The response time can only help create one new signed request. Only the
 // independently verified ticket with this new nonce can reset the clock.
 if correction==nil && h.statusCode==400 && route=="/api/check",let stamp=h.value(forHTTPHeaderField:"Date"){
  let df=DateFormatter();df.locale=Locale(identifier:"en_US_POSIX")
  df.timeZone=TimeZone(secondsFromGMT:0);df.dateFormat="EEE, dd MMM yyyy HH:mm:ss zzz"
  if let date=df.date(from:stamp){
   let hint=Int(date.timeIntervalSince1970*1000)
   if abs(hint-ms)>300000{return try await request(route,body,key,hint)}
  }
 }
 if route=="/api/activate"{
  if h.statusCode==409{throw Failure.other}
  if h.statusCode==429{throw Failure.limited}
  if [400,403].contains(h.statusCode){throw Failure.denied}
 }
 guard h.statusCode==200 else{throw Failure.offline}
 return (data,nonce)
}
func run()async throws -> Object{
 let action=try parse(FileHandle.standardInput.readDataToEndOfFile())
 guard let clientVersion=action["version"] as? String,
       clientVersion.range(of:"^[0-9]{1,6}[.][0-9]{1,6}[.][0-9]{1,6}$",options:.regularExpression) != nil else {throw Failure.invalid}
 let dir=URL(fileURLWithPath:CommandLine.arguments[1],isDirectory:true)
 let dev=try machine(), db=Storage(dir:dir,device:dev)
 let local=dir.appendingPathComponent("pass.json")
 var result:Object=["device":dev,"state":"UNACTIVATED","features":[],"deadline":NSNull(),"offlineUntil":0,"floor":0,"online":false]
 let op=action["op"] as? String ?? "status"
 let file=try? Data(contentsOf:local)
 var records=[Data]()
 if let f=file{records.append(f)}
 if let saved=try db.record("pass"){records.append(saved)}
 let candidates=records.compactMap{data->(Lease,Cached)? in
  guard data.count<=16384,let record=try? JSONDecoder().decode(Cached.self,from:data),let l=try? verified(record.envelope),record.high>=l.iat,record.high<10000000000 else{return nil}
  return (l,record)
 }
 if op != "activate" && candidates.contains(where:{$0.0.dev != dev}) && !candidates.contains(where:{$0.0.dev==dev}){result["state"]="OTHER_MAC";return result}
 let key:Signing.PrivateKey
 if let raw=try db.record("device"){key=try Signing.PrivateKey(rawRepresentation:raw)}
 else if !candidates.isEmpty {throw Failure.storage}
 else if op=="activate"{key=Signing.PrivateKey();try db.put("device",key.rawRepresentation)}
 else{return result}
 let pub=key.publicKey.rawRepresentation
 var cached=candidates.filter{$0.0.dev==dev && $0.0.pk==sha(pub)}.max{($0.0.seq,$0.1.high)<($1.0.seq,$1.1.high)}
 let now=wallClock()/1000
 let uptime=Int(ProcessInfo.processInfo.systemUptime)
 var trusted=cached?.1.high ?? 0
 var high=max(now,trusted)
 if let anchor=try db.record("anchor"),let a=try? parse(anchor),let t=a["trusted"] as? Int,let u=a["uptime"] as? Int,u<=uptime,t<10000000000{
  trusted=max(trusted,t+uptime-u);high=max(high,trusted)
 }
 if op=="activate" || op=="check" {
  do {
   let os=ProcessInfo.processInfo.operatingSystemVersion
   let body:Object,route:String
   if op=="activate"{
    guard let code=action["code"] as? String,code.utf8.count<100 else {throw Failure.denied}
    route="/api/activate";body=["code":code,"dev":dev,"pub":b64(pub),"model":"Mac","version":clientVersion,"os":"\(os.majorVersion).\(os.minorVersion)"]
   }else{
    guard let lic=cached?.0.lic ?? (try? db.record("identity")).flatMap({String(data:$0,encoding:.utf8)}) else{return result}
    route="/api/check";body=["dev":dev,"lic":lic]
   }
   let (data,nonce)=try await request(route,body,key)
   let env=try JSONDecoder().decode(Envelope.self,from:data),l=try verified(env)
   try require(l.nonce==nonce && l.dev==dev && l.pk==sha(pub))
   if route=="/api/check"{try require(body["lic"] as? String==l.lic)}
   if cached?.0.lic==l.lic{try require(l.seq>=(cached?.0.seq ?? 0))}
   high=l.iat;cached=(l,Cached(envelope:env,high:high))
   try db.put("identity",bytes(l.lic));result["online"]=true
  }catch{
   if op=="activate"{throw error}
   result["notice"]="暂时无法联网核对，沿用已验证的本机通行证。"
  }
 }
 guard let (l,record)=cached else{
  result["recoverable"]=(try db.record("identity")) != nil
  return result
 }
 if result["online"] as? Bool == true {result["verifiedWall"]=now*1000}
 // 观察到的到期时间要跨进程保存。只有校验过的新通行证才能校正快钟。
 // 版本查询不改变凭据或时间锚点。
 if op != "updates" {
  let saved=try JSONEncoder().encode(Cached(envelope:record.envelope,high:high))
  try db.put("pass",saved);try atomic(saved,local)
  try db.put("anchor",json(["trusted":high,"uptime":uptime]))
 }
 result["state"]=l.status != "active" ? "WINDDOWN" : (l.expires_at.map{$0<=high}==true ? "EXPIRED_WINDDOWN" : (now<high-600 ? "CLOCK" : (l.exp.map{$0<=high}==true ? "STALE" : (clientVersion.compare(l.min_safe_version,options:.numeric) == .orderedAscending ? "UNSAFE":"ACTIVE"))))
 result["activatedAt"]=l.activated_at.map{$0*1000} as Any? ?? NSNull();result["deadline"]=l.expires_at.map{$0*1000} as Any? ?? NSNull()
 result["floor"]=high*1000;result["features"]=l.features;result["offlineUntil"]=(l.exp ?? 9999999999)*1000
 if op=="updates"{
  let (raw,_)=try await request("/api/updates",parse(JSONEncoder().encode(record.envelope)),key,trusted>0 ? trusted*1000 : nil)
  if let releases=try JSONSerialization.jsonObject(with:raw) as? [Object]{
   result["versions"]=releases.compactMap{$0["version"] as? String}.filter{$0.range(of:"^[0-9]+[.][0-9]+[.][0-9]+$",options:.regularExpression) != nil}
  }
 }
 return result
}
@main struct Application {
 static func main()async{
  umask(0o077)
  do{FileHandle.standardOutput.write(try json(await run()))}
  catch{
   let text:String
   switch error{
    case Failure.storage:text="无法安全保存设备凭据，请检查系统钥匙串和存储权限。"
    case Failure.other:text="此授权码已绑定其他设备，请在原设备使用。"
    case Failure.limited:text="尝试过多，请稍后再试。"
    case Failure.denied:text="授权码无效或已过期，请检查输入。"
    default:text="未能验证服务答复，请检查网络、时间或体验服务。"
   }
   if let out=try? json(["error":text]){FileHandle.standardOutput.write(out)}
   exit(1)
  }
 }
}
