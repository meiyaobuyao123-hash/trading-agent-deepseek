"""Run Update.download against a memory-only URLProtocol. No installation or Keychain access."""
from pathlib import Path
import subprocess
import tempfile
root=Path(__file__).resolve().parents[1]/'license'
src=(root/'License.swift').read_text()
def between(start,stop):
 return src[src.index(start):src.index(stop,src.index(start))]
head=between('typealias Object','func machine()')+between('final class NoRedirect','func request(')
test=r'''
func bytes(_ label:String)->Data{Data(label.utf8)}
let fixture=Signing.PrivateKey()
let publicKeys=["update":b64(fixture.publicKey.rawRepresentation)]
let chunk=8*1024*1024
let body=Data(repeating:42,count:chunk*2)
let sha256=sha(body)
final class MemoryFile:URLProtocol{
 static var starts=[Int]()
 override class func canInit(with request: URLRequest)->Bool{true}
 override class func canonicalRequest(for request:URLRequest)->URLRequest{request}
 override func stopLoading(){}
 override func startLoading(){
  let range=request.value(forHTTPHeaderField:"Range")!
  let start=Int(range.dropFirst(6).split(separator:"-")[0])!
  Self.starts.append(start)
  let expired=start==chunk && request.url!.lastPathComponent.first=="A"
  let response=HTTPURLResponse(url:request.url!,statusCode:expired ? 403:206,httpVersion:nil,headerFields:["Content-Range":"bytes \(start)-\(start+chunk-1)/\(body.count)"])!
  client!.urlProtocol(self,didReceive:response,cacheStoragePolicy:.notAllowed)
  if !expired {client!.urlProtocol(self,didLoad:body.subdata(in:start..<(start+chunk)))}
  client!.urlProtocolDidFinishLoading(self)
 }
}
func fixtureUpdate(_ letter:String)throws -> Update{
 let v="0.17.2",material=bytes(["MoneyAgent/update/v2","com.wenruiwei.tradingagent.deepseek",v,String(body.count),sha256].joined(separator:"\n"))
 return try Update(["version":v,"size":body.count,"sha":sha256,"url":"https://aitrading1000.com/api/file/"+String(repeating:letter,count:32),"signature":b64(try fixture.signature(for:material))],"0.17.1")
}
@main struct Case {
 static func main()async throws{
  let d=URL(fileURLWithPath:CommandLine.arguments[1])
  var renewals=0
  let first=try fixtureUpdate("A")
  var early=GrantWindow(url:first.url)
  early.issued-=530
  precondition(early.expiring)
  try await first.download(d,Signing.PrivateKey()){
   renewals+=1
   return try fixtureUpdate("B")
  }
  precondition(renewals==1 && MemoryFile.starts == [0,chunk,chunk])
  let received=try Data(contentsOf:d.appendingPathComponent(sha256+".dmg"))
  precondition(body==received)
  print("PASS 16 MiB, offsets 0/8388608/8388608, one renewal, same bytes")
 }
}
'''
source=(root/'UpdateV3.swift').read_text()
hook='let cfg=URLSessionConfiguration.ephemeral'
assert source.count(hook)==1
source=source.replace(hook,hook+';cfg.protocolClasses=[MemoryFile.self]')
with tempfile.TemporaryDirectory() as folder:
 p=Path(folder)
 (p/'test.swift').write_text(source+'\n'+head+'\n'+test)
 subprocess.run(['swiftc','-parse-as-library',p/'test.swift','-o',p/'probe'],check=True,timeout=90)
 subprocess.run([p/'probe',folder],check=True,timeout=30)
