// Input: the two exported, synthetic 1440×820 first-run views. Top-left pixel coordinates.
import Foundation
import CoreGraphics
import ImageIO

func pixels(_ file: String) -> [UInt8] {
    let data = CGImageSourceCreateWithURL(URL(fileURLWithPath:file) as CFURL, nil)!
    let image = CGImageSourceCreateImageAtIndex(data, 0, nil)!
    precondition(image.width == 1440 && image.height == 820)
    var bytes = [UInt8](repeating:0, count:1440*820*4)
    bytes.withUnsafeMutableBytes { dst in
        let canvas = CGContext(data:dst.baseAddress,width:1440,height:820,bitsPerComponent:8,
            bytesPerRow:1440*4,space:CGColorSpaceCreateDeviceRGB(),
            bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue)!
        canvas.draw(image,in:CGRect(x:0,y:0,width:1440,height:820))
    }
    return bytes
}
precondition(CommandLine.arguments.count==3)
let before = pixels(CommandLine.arguments[1])
let after = pixels(CommandLine.arguments[2])
var total=0
for (name,x,y,w,h) in [("新会话",199,129,48,23), ("插件",112,181,48,24),
                          ("自动化任务",112,215,82,24), ("工作区",90,295,48,22)] {
    var delta=0, values=Set<UInt8>()
    for row in y..<(y+h) {
        for col in x..<(x+w) {
            let i=(row*1440+col)*4
            values.insert(before[i])
            if before[i..<(i+4)] != after[i..<(i+4)] {delta+=1}
        }
    }
    precondition(values.count>8)
    print(name,x,y,w,h,"delta",delta)
    total+=delta
}
if total != 0 {exit(1)}
