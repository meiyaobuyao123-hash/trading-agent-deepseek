import Foundation
import CryptoKit
import Security
import AppKit

// Developer machine only. This executable is never copied into the app.
// initialize creates a fresh pair in the login keychain; duplicates fail closed.
let service = "com.wenruiwei.tradingagent.deepseek.distribution.v3"
func item(_ role:String)->[String:Any] {
    [kSecClass as String:kSecClassGenericPassword, kSecAttrService as String:service,
     kSecAttrAccount as String:role, kSecAttrSynchronizable as String:false]
}
func encode(_ d:Data)->String{d.base64EncodedString().replacingOccurrences(of:"+",with:"-").replacingOccurrences(of:"/",with:"_").replacingOccurrences(of:"=",with:"")}
func initialize()throws{
    var keys = [String:String]()
    for role in ["next","update"] {
        var me:SecTrustedApplication?,acl:SecAccess?
        guard SecTrustedApplicationCreateFromPath(nil,&me)==errSecSuccess,let me,
          SecAccessCreate("MoneyAgent 软件签发" as CFString,[me] as CFArray,&acl)==errSecSuccess,let acl else{exit(2)}
        let key=Curve25519.Signing.PrivateKey()
        var query=item(role)
        query[kSecAttrAccess as String]=acl
        query[kSecValueData as String]=key.rawRepresentation
        let result=SecItemAdd(query as CFDictionary,nil)
        guard result==errSecSuccess else{fputs("写入失败 \(result)\n",stderr);exit(3)}
        keys[role]=encode(key.publicKey.rawRepresentation)
    }
    FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject:keys,options:.sortedKeys))
}
// Read only the deployment service's public status. Failing closed also covers a paused sale.
func beforeSale() throws -> Bool {
    let task=Process(), out=Pipe()
    task.executableURL=URL(fileURLWithPath:"/usr/bin/ssh")
    let identity=FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".moneyagent-deploy-v5/id_ed25519")
    task.arguments=["-F","/dev/null","-i",identity.path,"-oBatchMode=yes","-oIdentitiesOnly=yes","-oIdentityAgent=none","-oStrictHostKeyChecking=yes","-oUpdateHostKeys=no","-oClearAllForwardings=yes","-oConnectTimeout=12","-oServerAliveInterval=10","-oServerAliveCountMax=2","-T","moneyagent-deploy@43.156.207.26","status"]
    task.standardOutput=out
    task.standardInput=FileHandle.nullDevice
    try task.run()
    let data=out.fileHandleForReading.readDataToEndOfFile()
    task.waitUntilExit()
    guard task.terminationStatus==0, let x=try JSONSerialization.jsonObject(with:data) as? [String:Any],
          x["alive"] as? Bool==true, x["watch"] as? Bool==false,let value=x["preSale"] as? Bool else{exit(12)}
    return value
}
func signUpdate(_ version:String,_ file:String)throws{
    let url=URL(fileURLWithPath:file)
    guard let m=try JSONSerialization.jsonObject(with:FileHandle.standardInput.readDataToEndOfFile()) as? [String:Any],
          m["version"] as? String==version,m["accepted"] as? Bool==true,let notes=m["notes"] as? String,
          url.lastPathComponent=="MoneyAgent_"+version+"_aarch64.dmg",!notes.isEmpty,notes.count<=1500,
          version.range(of:"^0[.](17|18)[.][0-9]+$",options:.regularExpression) != nil else{exit(4)}
    let data=try Data(contentsOf:url)
    let sha=SHA256.hash(data:data).map{String(format:"%02x",$0)}.joined()
    guard !data.isEmpty,data.count<=1500000000,m["sha"] as? String==sha,m["size"] as? Int==data.count else{exit(4)}
    let auto=try beforeSale()
    let mode=auto ? "presale":"confirmed"
    if !auto {
        let _=NSApplication.shared
        NSApp.setActivationPolicy(.accessory)
        NSApp.activate(ignoringOtherApps:true)
        let alert=NSAlert()
        alert.messageText="同意为 MoneyAgent "+version+" 签名吗？"
        alert.informativeText=notes+"\\n"+url.lastPathComponent+"\\nSHA-256\\n"+sha
        alert.addButton(withTitle:"取消");alert.addButton(withTitle:"允许")
        guard alert.runModal() == .alertSecondButtonReturn else {exit(5)}
    }
    var q=item("update"),out:CFTypeRef?
    q[kSecReturnData as String]=true
    guard SecItemCopyMatching(q as CFDictionary,&out)==errSecSuccess,let raw=out as? Data else{exit(6)}
    let key=try Curve25519.Signing.PrivateKey(rawRepresentation:raw)
    let msg=["MoneyAgent/update/v2","com.wenruiwei.tradingagent.deepseek",version,String(data.count),sha].joined(separator:"\n")
    let sig=try key.signature(for:Data(msg.utf8))
    let extra=try key.signature(for:Data((msg+"\\n"+mode+"\\n"+notes).utf8))
    FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject:["mode":mode,"notes":notes,"manifestSignature":encode(extra),"signature":encode(sig),"size":data.count,"sha":sha,"version":version]))
}
umask(0o077)
let args=CommandLine.arguments
do{
 if args.count==2 && args[1]=="initialize"{try initialize()}
 else if args.count==4 && args[1]=="sign"{try signUpdate(args[2],args[3])}
 else{exit(1)}
}catch{exit(7)}
