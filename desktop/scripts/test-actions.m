// Linked only into the isolated macOS test harness. Never drives a different app.
#import <AppKit/AppKit.h>
static void later(void (^action)(void)) {
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 600*NSEC_PER_MSEC),
                   dispatch_get_main_queue(), action);
}
static void finish(NSWindow *shell, NSString *dir, BOOL quit, int ticks) {
    if (![[NSFileManager defaultManager] fileExistsAtPath:[dir stringByAppendingPathComponent:@"continue"]]) {
        if (ticks>0) later(^{finish(shell,dir,quit,ticks-1);});
        return;
    }
    // Headless Chrome or the user may have taken focus during the UI check.
    if (!NSApp.active || !shell.isKeyWindow || !shell.isVisible) {
        if(ticks>0) {
            [NSApp unhide:nil];
            [NSApp activateIgnoringOtherApps:YES];
            [shell makeKeyAndOrderFront:nil];
            later(^{finish(shell,dir,quit,ticks-1);});
        }
        return;
    }
    if (quit) {
        NSEvent *key = [NSEvent keyEventWithType:NSEventTypeKeyDown
              location:NSZeroPoint modifierFlags:NSEventModifierFlagCommand
              timestamp:NSProcessInfo.processInfo.systemUptime windowNumber:shell.windowNumber
              context:nil characters:@"q" charactersIgnoringModifiers:@"q"
              isARepeat:NO keyCode:12];
        if (![NSApp.mainMenu performKeyEquivalent:key]) return;
    } else {
        [shell performClose:nil];
    }
}
void test_window_cycle(void *win, const char *path, bool quit) {
    NSString *dir=[NSString stringWithUTF8String:path];
    NSWindow *shell=(__bridge NSWindow *)win;
    [NSApp activateIgnoringOtherApps:YES];
    [shell makeKeyAndOrderFront:nil];
    later(^{
        if (!NSApp.active || !shell.visible) return;
        [NSApp hide:nil];
        later(^{
            if (NSApp.active || !NSApp.hidden) return;
            [NSApp unhide:nil];
            [NSApp activateIgnoringOtherApps:YES];
            [shell makeKeyAndOrderFront:nil];
            later(^{
                if (!NSApp.active || !shell.visible) return;
                [@"ready" writeToFile:[dir stringByAppendingPathComponent:@"switched"]
                      atomically:YES encoding:NSUTF8StringEncoding error:nil];
                finish(shell,dir,quit,150);
            });
        });
    });
}
