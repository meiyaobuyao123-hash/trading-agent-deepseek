// Only random data in a never-used synthetic service. No interactive fallback.
import Security
import Foundation
let sample = Data(UUID().uuidString.utf8)
let service = "MoneyAgent.licensetest.probe." + UUID().uuidString
var selector: [String:Any] = [
 kSecClass as String:kSecClassGenericPassword, kSecAttrService as String:service,
 kSecAttrAccount as String:UUID().uuidString,kSecAttrSynchronizable as String:false
]
#if !PERSONAL
selector[kSecUseDataProtectionKeychain as String]=true
#endif
func check() -> OSStatus {
 var create=selector
 create[kSecAttrAccessible as String]=kSecAttrAccessibleWhenUnlockedThisDeviceOnly
 create[kSecValueData as String]=sample
 var result=SecItemAdd(create as CFDictionary,nil)
 guard result==errSecSuccess else {return result}
 var read=selector
 read[kSecUseAuthenticationUI as String]=kSecUseAuthenticationUIFail
 read[kSecReturnData as String]=true
 var data:CFTypeRef?
 result=SecItemCopyMatching(read as CFDictionary,&data)
 let removed=SecItemDelete(selector as CFDictionary)
 guard removed==errSecSuccess else {return removed}
 return result==errSecSuccess && (data as? Data) != sample ? errSecInternalError:result
}
let status=check()
print("test-only Keychain roundtrip OSStatus",status)
exit(status==errSecSuccess ? 0:1)
