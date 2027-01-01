#import <AppKit/AppKit.h>
#import <QuartzCore/QuartzCore.h>
#include "panel.inc"
#include <stdbool.h>

// Keep the one-use fragment out of process arguments and child environments.
// The host supplies the fixed loopback URL. There is no browser-provided URL.
bool moneyagent_open(const char *link, bool safari) {
    @autoreleasepool {
        NSURL *url = [NSURL URLWithString:[NSString stringWithUTF8String:link]];
        if (!url) return false;
        NSWorkspace *workspace = NSWorkspace.sharedWorkspace;
        NSURL *browser = safari
            ? [workspace URLForApplicationWithBundleIdentifier:@"com.apple.Safari"]
            : [workspace URLForApplicationToOpenURL:url];
        if (!browser) return false;
        [workspace openURLs:@[url] withApplicationAtURL:browser
              configuration:NSWorkspaceOpenConfiguration.configuration completionHandler:nil];
        return true;
    }
}

// Only called on the external-link worker. Waiting here keeps the WebView
// responsive and lets the host report an actual Launch Services failure.
bool moneyagent_external(const char *link) {
    @autoreleasepool {
        NSURL *url = [NSURL URLWithString:[NSString stringWithUTF8String:link]];
        if (!url || NSThread.isMainThread) return false;
        dispatch_semaphore_t done = dispatch_semaphore_create(0);
        __block bool opened = false;
        dispatch_async(dispatch_get_main_queue(), ^{
            NSWorkspace *workspace = NSWorkspace.sharedWorkspace;
            NSURL *browser = [workspace URLForApplicationToOpenURL:url];
            if (!browser) { dispatch_semaphore_signal(done); return; }
            [workspace openURLs:@[url] withApplicationAtURL:browser
                  configuration:NSWorkspaceOpenConfiguration.configuration
                  completionHandler:^(NSRunningApplication *app, NSError *error) {
                      opened = app != nil && error == nil;
                      dispatch_semaphore_signal(done);
                  }];
        });
        return dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 10 * NSEC_PER_SEC)) == 0 && opened;
    }
}

#import <UserNotifications/UserNotifications.h>
@interface MoneyAgentAlerts : NSObject <UNUserNotificationCenterDelegate>
@end
@implementation MoneyAgentAlerts
- (void)userNotificationCenter:(UNUserNotificationCenter *)center willPresentNotification:(UNNotification *)notification withCompletionHandler:(void (^)(UNNotificationPresentationOptions))done {
    done(UNNotificationPresentationOptionBanner | UNNotificationPresentationOptionList);
}
- (void)userNotificationCenter:(UNUserNotificationCenter *)center didReceiveNotificationResponse:(UNNotificationResponse *)response withCompletionHandler:(void (^)(void))done {
    dispatch_async(dispatch_get_main_queue(), ^{
        [NSApp activateIgnoringOtherApps:YES];
        for (NSWindow *window in NSApp.windows) {
            if ([window.title hasPrefix:@"MoneyAgent"]) {
                [window deminiaturize:nil];
                [window makeKeyAndOrderFront:nil];
                break;
            }
        }
        done();
    });
}
@end
// A user's explicit refusal must never be routed through another application.
int ma_notify(const char *message) {
    @autoreleasepool {
        @try {
            if (NSThread.isMainThread || !NSBundle.mainBundle.bundleIdentifier) return -1;
            UNUserNotificationCenter *center=UNUserNotificationCenter.currentNotificationCenter;
            static MoneyAgentAlerts *delegate;
            static dispatch_once_t once;
            dispatch_once(&once, ^{delegate=[MoneyAgentAlerts new];center.delegate=delegate;});
            NSString *body=[NSString stringWithUTF8String:message];
            dispatch_semaphore_t sem=dispatch_semaphore_create(0);
            __block int status=0;
            void (^ready)(BOOL,NSError *)=^(BOOL yes,NSError *error){
                NSLog(@"MoneyAgent notification allowed=%d domain=%@ code=%ld",yes,error.domain,(long)error.code);
                if(!yes){status=error?-1:0;dispatch_semaphore_signal(sem);return;}
                if(!body.length){status=1;dispatch_semaphore_signal(sem);return;}
                UNMutableNotificationContent *note=[UNMutableNotificationContent new];
                note.title=@"MoneyAgent";note.body=body;
                UNNotificationRequest *request=[UNNotificationRequest requestWithIdentifier:NSUUID.UUID.UUIDString content:note trigger:nil];
                [center addNotificationRequest:request withCompletionHandler:^(NSError *failure){
                    NSLog(@"MoneyAgent notification sent=%d domain=%@ code=%ld",!failure,failure.domain,(long)failure.code);
                    status=failure ? 0:1;dispatch_semaphore_signal(sem);
                }];
            };
            if (!body.length) [center requestAuthorizationWithOptions:UNAuthorizationOptionAlert|UNAuthorizationOptionBadge completionHandler:ready];
            else [center getNotificationSettingsWithCompletionHandler:^(UNNotificationSettings *cfg){
                ready(cfg.authorizationStatus==UNAuthorizationStatusAuthorized||cfg.authorizationStatus==UNAuthorizationStatusProvisional,nil);
            }];
            if(dispatch_semaphore_wait(sem,dispatch_time(DISPATCH_TIME_NOW,8*NSEC_PER_SEC)))return 0;
            return status;
        } @catch(NSException *e) { return -1; }
    }
}


#ifdef MA_QA
// Called on our own main queue, only by the isolated notification exercise.
// This reads the synthetic panel's view, not any screen or other application.
int ma_qa_card(int step) {
    NSString *root=NSProcessInfo.processInfo.environment[@"MA_ISOLATED_TRIAL"];
    if(![NSBundle.mainBundle.bundleIdentifier hasSuffix:@".licensetest"] || ![root hasPrefix:@"/private/tmp/ma12."])return -1;
    if(![NSFileManager.defaultManager fileExistsAtPath:[root stringByAppendingPathComponent:@"gate-notice"]])return -1;
    NSInteger n=[NSApp.dockTile.badgeLabel integerValue];
    if(step!=46)return ma_cards.count==0?(int)n:-1;
    if(ma_cards.count!=1||n!=1)return -1;
    MANotice *p=ma_cards.firstObject;
    if(!p.isVisible||p.isKeyWindow||![p.ref isEqual:@"qa-watch"])return -1;
    NSView *v=p.contentView;
    BOOL has=NO;
    for (NSView *sub in v.subviews) {
        if([sub isKindOfClass:NSTextField.class]&&[[(NSTextField *)sub stringValue] isEqual:@"ETH 条件已满足，仅发出提醒"]) has=YES;
    }
    if(!has)return -1;
    NSBitmapImageRep *rep=[v bitmapImageRepForCachingDisplayInRect:v.bounds];
    [v cacheDisplayInRect:v.bounds toBitmapImageRep:rep];
    if(![[rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}]
        writeToFile:[root stringByAppendingPathComponent:@"runtime/test-panel.png"] atomically:YES])return -1;
    NSPoint pt=NSMakePoint(155,54);
    NSEvent *e=[NSEvent mouseEventWithType:NSEventTypeLeftMouseDown location:pt modifierFlags:0
               timestamp:0 windowNumber:p.windowNumber context:nil eventNumber:1 clickCount:1 pressure:1];
    [[v hitTest:pt] mouseDown:e];
    return 1;
}
// Count only notifications submitted by this isolated app during this run.
void ma_observe_alerts(void) {
    @autoreleasepool {
        NSString *root=NSProcessInfo.processInfo.environment[@"MA_ISOLATED_TRIAL"];
        if(![NSBundle.mainBundle.bundleIdentifier hasSuffix:@".licensetest"]||![root hasPrefix:@"/private/tmp/ma12."]) return;
        NSDate *from=[NSDate date];
        dispatch_async(dispatch_get_main_queue(), ^{
            [NSApp hide:nil];
            [NSTimer scheduledTimerWithTimeInterval:1 repeats:YES block:^(NSTimer *timer){
                BOOL hidden=NSApp.hidden;
                NSInteger badge=[NSApp.dockTile.badgeLabel integerValue];
                @try {
                    [UNUserNotificationCenter.currentNotificationCenter getDeliveredNotificationsWithCompletionHandler:^(NSArray<UNNotification *> *notes){
                        int count=0;
                        for (UNNotification *n in notes) if([n.date compare:from]!=NSOrderedAscending) ++count;
                        NSString *s=[NSString stringWithFormat:@"%d %ld %d",hidden,(long)badge,count];
                        [s writeToFile:[root stringByAppendingPathComponent:@"runtime/observed"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
                    }];
                } @catch(NSException *e) { [timer invalidate]; }
            }];
        });
    }
}
#endif

#import <objc/runtime.h>
static bool (*review_quit)(void);
static NSApplicationTerminateReply ma_should_quit(id object,SEL cmd,NSApplication *app) {
    NSAppleEventDescriptor *event=NSAppleEventManager.sharedAppleEventManager.currentAppleEvent;
    DescType reason=[[event paramDescriptorForKeyword:kAEQuitReason] enumCodeValue];
    if(reason==kAERestart||reason==kAEShutDown||reason==kAELogOut||reason==kAEReallyLogOut)
        return NSTerminateNow;
    return review_quit && review_quit()?NSTerminateCancel:NSTerminateNow;
}
void moneyagent_dock_review(bool (*callback)(void)) {
    review_quit=callback;
    // Add only the optional delegate method missing from tao. Never override one.
    SEL sel=@selector(applicationShouldTerminate:);
    if(NSApp.delegate && ![NSApp.delegate respondsToSelector:sel])
        class_addMethod([NSApp.delegate class],sel,(IMP)ma_should_quit,"Q@:@");
}
