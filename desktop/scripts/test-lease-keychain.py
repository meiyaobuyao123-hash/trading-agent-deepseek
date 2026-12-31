"""Test actual system storage using one throwaway service with a fresh random namespace."""
import json,subprocess,tempfile,uuid,shutil,hashlib
from pathlib import Path
desktop=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    base=Path(tmp)
    service='moneyagent.synthetic.'+uuid.uuid4().hex
    pins=base/'Probe.swift'
    pins.write_text("""import Foundation
import Security
let publicKeys:[String:String]=[:]
let testService="""+json.dumps(service)+"""
@main struct Probe {
 static func main()throws {
  let db=Storage(dir:URL(fileURLWithPath:"/"),device:"new-synthetic-device")
  let record=Data("non-secret-check".utf8)
  switch CommandLine.arguments[1] {
  case "0.14.1": try db.put("device",record)
  case "0.14.2": guard try db.record("device")==record else {exit(31)}
  case "cleanup":
   guard testService.hasPrefix("moneyagent.synthetic.") else {exit(33)}
   let status=SecItemDelete(db.query("device") as CFDictionary)
   guard status==errSecSuccess && (try? db.record("device"))==nil else {exit(32)}
  default:exit(34)
  }
 }
}
""")
    code=base/'Storage.swift'
    code.write_text((desktop/'license/License.swift').read_text().split('@main struct Application')[0])
    a=base/'old.app/Contents/MacOS/license-helper'
    b=base/'new.app/Contents/MacOS/license-helper'
    for exe in [a,b]:exe.parent.mkdir(parents=True)
    subprocess.run(['xcrun','swiftc','-O','-parse-as-library','-D','PERSONAL',code,pins,'-o',a],check=True)
    shutil.copy2(a,b)
    if a.read_bytes()!=b.read_bytes():raise ValueError('程序不一致')
    subprocess.run([a,'0.14.1'],check=True,timeout=20)
    try:subprocess.run([b,'0.14.2'],check=True,timeout=20)
    finally:subprocess.run([a,'cleanup'],check=True,timeout=20)
    print('新建、跨路径读取、移除本次随机记录成功')
