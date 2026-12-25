// Separate stand-in, never linked into the Broker, GUI or input helper.
// No arbitrary account/service lookup. The parent passes a new random UUID on stdin.
import Foundation
import Security
import LocalAuthentication

guard let id = Bundle.main.bundleIdentifier, id == "com.wenruiwei.tradingagent.deepseek.test",
      let text = readLine(), let account = UUID(uuidString:text),
      CommandLine.arguments.count == 2 else { exit(64) }
let operation = CommandLine.arguments[1]
let query: [String:Any] = [
    kSecClass as String: kSecClassGenericPassword,
    kSecAttrService as String: id + ".brand.selftest",
    kSecAttrSynchronizable as String: false,
    kSecAttrAccount as String: account.uuidString,
]
let marker = Data(("synthetic-only-" + account.uuidString).utf8)
var status = errSecParam
switch operation {
case "create":
    var create = query
    create[kSecValueData as String] = marker
    create[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
    status = SecItemAdd(create as CFDictionary, nil)
case "verify":
    // Also fail closed for the file-based Keychain. Never seek or grant access.
    guard SecKeychainSetUserInteractionAllowed(false) == errSecSuccess else { exit(65) }
    var read = query
    read[kSecReturnData as String] = true
    read[kSecMatchLimit as String] = kSecMatchLimitOne
    let context = LAContext()
    context.interactionNotAllowed = true
    read[kSecUseAuthenticationContext as String] = context
    var result: CFTypeRef?
    status = SecItemCopyMatching(read as CFDictionary, &result)
    if status == errSecSuccess && (result as? Data) != marker { status = errSecDecode }
case "cleanup":
    status = SecItemDelete(query as CFDictionary)
default:
    exit(64)
}
print(status)
exit(status == errSecSuccess ? 0 : 1)
