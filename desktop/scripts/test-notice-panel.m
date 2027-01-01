// Native view test. Capture just the synthetic panel, never the user's desktop.
#import <Cocoa/Cocoa.h>
#import <QuartzCore/QuartzCore.h>
#include "../src-tauri/src/panel.inc"

static NSWindow *owner;
static NSString *opened;
void ma_notice_open(const char *ref) {
    opened = [NSString stringWithUTF8String:ref];
    [owner orderFrontRegardless];
}
static void settle(void) {
    [[NSRunLoop mainRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.12]];
}
int main(int argc, const char **argv) {
    @autoreleasepool {
        if (argc!=3) return 2;
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:NSApplicationActivationPolicyAccessory];
        [NSApp finishLaunching];
        NSImage *icon=[[NSImage alloc] initWithContentsOfFile:[NSString stringWithUTF8String:argv[2]]];
        assert(icon!=nil);
        [NSApp setApplicationIconImage:icon];
        owner=[[NSWindow alloc] initWithContentRect:NSMakeRect(24,24,200,80)
            styleMask:NSWindowStyleMaskBorderless backing:NSBackingStoreBuffered defer:NO];
        [owner orderOut:nil];
        ma_panel("ETH 到达测试提醒价，点按查看详情。","test-alert",0,0);
        settle();
        assert(ma_cards.count==1 && !owner.isVisible);
        MANotice *p=ma_cards.firstObject;
        assert(p.isVisible && !p.canBecomeKeyWindow && !p.isKeyWindow && p.remaining==8);
        assert((p.styleMask & NSWindowStyleMaskNonactivatingPanel)!=0);
        assert((p.collectionBehavior & NSWindowCollectionBehaviorCanJoinAllSpaces)!=0);
        assert((p.collectionBehavior & NSWindowCollectionBehaviorFullScreenAuxiliary)!=0);
        NSView *view=p.contentView;
        int matches=0;
        for (NSView *v in view.subviews) {
            if ([v isKindOfClass:NSTextField.class] &&
                [[(NSTextField *)v stringValue] isEqual:@"ETH 到达测试提醒价，点按查看详情。"]) matches++;
        }
        assert(matches==1);
        NSBitmapImageRep *rep=[view bitmapImageRepForCachingDisplayInRect:view.bounds];
        [view cacheDisplayInRect:view.bounds toBitmapImageRep:rep];
        NSData *data=[rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}];
        assert([data writeToFile:[NSString stringWithUTF8String:argv[1]] atomically:YES]);
        NSView *hit=[view hitTest:NSMakePoint(160,52)];
        assert(hit==view);
        NSEvent *click=[NSEvent mouseEventWithType:NSEventTypeLeftMouseDown location:NSMakePoint(160,52)
            modifierFlags:0 timestamp:0 windowNumber:p.windowNumber context:nil eventNumber:1 clickCount:1 pressure:1];
        assert(click!=nil);
        [hit mouseDown:click];
        settle();
        assert([opened isEqual:@"test-alert"] && owner.isVisible && ma_cards.count==0);
        [owner orderOut:nil];
        ma_panel("测试订单","order-test",1,0);
        ma_panel("测试提醒","test-alert",0,0);
        ma_panel("测试提醒二","test-alert2",0,0);
        ma_panel("测试紧急","test-alert3",2,0);
        settle();
        assert(ma_cards.count==3 && ma_cards.firstObject.remaining==20);
        assert(ma_cards.lastObject.remaining==-1 && [ma_cards.lastObject.count.stringValue isEqual:@"另有 1 条"]);
        for (MANotice *card in ma_cards.copy) [card dismiss];
        puts("PASS native synthetic panel, visibility, non-activation, text, screenshot, hit target, window callback, group and urgency");
    }
}
