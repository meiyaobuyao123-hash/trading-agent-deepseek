#import <AppKit/AppKit.h>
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
