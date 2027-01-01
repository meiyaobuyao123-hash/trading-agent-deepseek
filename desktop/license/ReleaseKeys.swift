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
func signUpdate(_ version:String,_ file:String)throws{
    let url=URL(fileURLWithPath:file)
    guard version.range(of:"^[0-9]+[.][0-9]+[.][0-9]+$",options:.regularExpression) != nil,url.pathExtension=="dmg" else{exit(4)}
    let data=try Data(contentsOf:url,options:.mappedIfSafe)
    guard !data.isEmpty,data.count<=1500000000 else{exit(4)}
    let sha=SHA256.hash(data:data).map{String(format:"%02x",$0)}.joined()
    let _=NSApplication.shared
    NSApp.setActivationPolicy(.accessory)
    NSApp.activate(ignoringOtherApps:true)
    let alert=NSAlert()
    alert.messageText="同意为 MoneyAgent \(version) 签名吗？"
    alert.informativeText="仅在发版时允许。\n\(url.lastPathComponent)\nSHA-256\n\(sha)"
    alert.addButton(withTitle:"取消");alert.addButton(withTitle:"允许")
    guard alert.runModal() == .alertSecondButtonReturn else {exit(5)}
    var q=item("update"),out:CFTypeRef?
    q[kSecReturnData as String]=true
    guard SecItemCopyMatching(q as CFDictionary,&out)==errSecSuccess,let raw=out as? Data else{exit(6)}
    let key=try Curve25519.Signing.PrivateKey(rawRepresentation:raw)
    let msg=["MoneyAgent/update/v2","com.wenruiwei.tradingagent.deepseek",version,String(data.count),sha].joined(separator:"\n")
    let sig=try key.signature(for:Data(msg.utf8))
    FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject:["signature":encode(sig),"size":data.count,"sha":sha,"version":version]))
}
umask(0o077)
let args=CommandLine.arguments
do{
 if args.count==2 && args[1]=="initialize"{try initialize()}
 else if args.count==4 && args[1]=="sign"{try signUpdate(args[2],args[3])}
 else{exit(1)}
}catch{exit(7)}
