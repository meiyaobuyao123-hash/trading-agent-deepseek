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
