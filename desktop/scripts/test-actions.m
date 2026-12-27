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
        [@"menu" writeToFile:[dir stringByAppendingPathComponent:@"quit-active"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
        NSEvent *key = [NSEvent keyEventWithType:NSEventTypeKeyDown
              location:NSZeroPoint modifierFlags:NSEventModifierFlagCommand
              timestamp:NSProcessInfo.processInfo.systemUptime windowNumber:shell.windowNumber
              context:nil characters:@"q" charactersIgnoringModifiers:@"q"
              isARepeat:NO keyCode:12];
        if (![NSApp.mainMenu performKeyEquivalent:key]){
            [@"unhandled" writeToFile:[dir stringByAppendingPathComponent:@"quit-unhandled"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
            return;
        }
    } else {
        [shell performClose:nil];
        later(^{
            if(shell.visible)return;
            [@"hidden" writeToFile:[dir stringByAppendingPathComponent:@"hidden"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
            [shell makeKeyAndOrderFront:nil];
            later(^{finish(shell,dir,YES,ticks-1);});
        });
    }
}
static void captureBrand(NSWindow *shell, NSString *dir, int step);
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
                if ([NSProcessInfo.processInfo.environment[@"DSH_TEST_BRAND"] isEqual:@"--brand"])
                    later(^{ captureBrand(shell,dir,0); });
                finish(shell,dir,quit,150);
            });
        });
    });
}

#import <WebKit/WebKit.h>

// Use the standard AppKit content rectangle. Frame and display dimensions
// are diagnostic only, never a replacement for measuring the client area.
static void sizeWindow(NSWindow *window, int w, int h) {
    NSRect usable=window.screen.visibleFrame;
    NSRect rect=[window frameRectForContentRect:NSMakeRect(0,0,w,h)];
    rect.origin.x=round(NSMidX(usable)-rect.size.width/2);
    rect.origin.y=NSMaxY(usable)-rect.size.height;
    [window setFrame:rect display:YES animate:NO];
}
static NSArray *pixels(NSSize size) { return @[@(size.width),@(size.height)]; }
static void measure(NSWindow *window, WKWebView *local, WKWebView *chat, NSString *file) {
    // Never evaluate any script in the remote Harness child.
    if(![local.URL.scheme isEqual:@"tauri"] || ![local.URL.host isEqual:@"localhost"] ||
       local.window!=window) return;
    NSArray *content=pixels(window.contentView.bounds.size), *bounds=pixels(local.bounds.size);
    NSArray *frame=pixels(window.frame.size), *screen=pixels(window.screen.visibleFrame.size);
    // Convert both views to the same NSWindow base coordinate space (y increases upward).
    NSRect pageRect=[local convertRect:local.bounds toView:nil];
    NSRect chatRect=chat?[chat convertRect:chat.bounds toView:nil]:NSZeroRect;
    BOOL shown=chat && chat.window==window && !chat.hiddenOrHasHiddenAncestor;
    NSString *script=@"(()=>{const h=document.querySelector('.tc-heading'),r=h?.getBoundingClientRect();"
        "const visible=!!r&&r.width>0&&r.top>=0&&r.bottom<=innerHeight&&r.left>=0&&r.right<=innerWidth&&"
        "getComputedStyle(h).visibility==='visible'&&[r.left+1,r.right-1].every(x=>"
        "[r.top+1,r.bottom-1].every(y=>h.contains(document.elementFromPoint(x,y))));"
        "return [innerWidth,innerHeight,r?.top??0,r?.bottom??0,visible]})()";
    [local evaluateJavaScript:script completionHandler:^(NSArray *values,NSError *error){
        if(error || ![values isKindOfClass:NSArray.class] || values.count!=5)return;
        NSMutableDictionary *sizes=[@{@"content":content,@"bounds":bounds,@"inner":@[values[0],values[1]],
                                    @"frame":frame,@"screen":screen} mutableCopy];
        if(shown){
            sizes[@"headerTop"]=@(NSMaxY(pageRect)-[values[2] doubleValue]);
            sizes[@"headerBottom"]=@(NSMaxY(pageRect)-[values[3] doubleValue]);
            sizes[@"chatTop"]=@(NSMaxY(chatRect));
            sizes[@"headerVisible"]=values[4];
        }
        [[NSJSONSerialization dataWithJSONObject:sizes options:0 error:nil] writeToFile:file atomically:YES];
    }];
}

// These functions are linked only into the isolated test executable. No screen
// capture, clipboard, global events, accessibility permissions or chat scripts.
static void views(NSView *root, NSMutableArray<WKWebView *> *list) {
    if ([root isKindOfClass:WKWebView.class]) { [list addObject:(WKWebView *)root]; return; }
    for (NSView *v in root.subviews) views(v,list);
}
static void press(NSWindow *window, NSString *key, unsigned short code, NSUInteger flags) {
    for(int i=0;i<2;i++){
        NSEvent *event=[NSEvent keyEventWithType:i?NSEventTypeKeyUp:NSEventTypeKeyDown
            location:NSZeroPoint modifierFlags:flags timestamp:NSProcessInfo.processInfo.systemUptime
            windowNumber:window.windowNumber context:nil characters:key charactersIgnoringModifiers:key
            isARepeat:NO keyCode:code];
        // Dispatch through AppKit so WebKit sees the modifier flags in NSApp.currentEvent.
        [NSApp postEvent:event atStart:NO];
    }
}
// Focus the composer in this test's 960×640 synthetic empty chat using only
// window-local events. The input lies below the model/workspace toolbar.
static void clickInChat(NSWindow *shell, WKWebView *chat, double x, double y) {
    NSRect rect=[chat convertRect:chat.bounds toView:nil];
    NSPoint at=NSMakePoint(NSMinX(rect)+NSWidth(rect)*x, NSMinY(rect)+NSHeight(rect)*y);
    for (int i=0;i<2;i++) {
        NSEvent *click=[NSEvent mouseEventWithType:i?NSEventTypeLeftMouseUp:NSEventTypeLeftMouseDown
              location:at modifierFlags:0 timestamp:NSProcessInfo.processInfo.systemUptime
              windowNumber:shell.windowNumber context:nil eventNumber:1 clickCount:1 pressure:i?0:1];
        [NSApp postEvent:click atStart:NO];
    }
}
static void snapshot(WKWebView *page, WKWebView *child, NSRect frame, NSString *path){
    NSSize size=page.bounds.size;
    [page takeSnapshotWithConfiguration:nil completionHandler:^(NSImage *base,NSError *error){
        if(!base || error) return;
        void (^save)(NSImage *)=^(NSImage *chat){
            NSBitmapImageRep *bitmap=[[NSBitmapImageRep alloc] initWithBitmapDataPlanes:NULL
              pixelsWide:size.width pixelsHigh:size.height bitsPerSample:8 samplesPerPixel:4 hasAlpha:YES
              isPlanar:NO colorSpaceName:NSCalibratedRGBColorSpace bytesPerRow:0 bitsPerPixel:0];
            [NSGraphicsContext saveGraphicsState];
            NSGraphicsContext.currentContext=[NSGraphicsContext graphicsContextWithBitmapImageRep:bitmap];
            [base drawInRect:NSMakeRect(0,0,size.width,size.height)];
            if(chat)[chat drawInRect:frame];
            [NSGraphicsContext restoreGraphicsState];
            [[bitmap representationUsingType:NSBitmapImageFileTypePNG properties:@{}]
                writeToFile:path options:NSDataWritingAtomic error:nil];
        };
        if(!child)save(nil);
        else [child takeSnapshotWithConfiguration:nil completionHandler:^(NSImage *image,NSError *err){
            if(image && !err)save(image);
        }];
    }];
}
static BOOL inside(WKWebView *view, NSResponder *responder) {
    return responder==view || ([responder isKindOfClass:NSView.class] && [(NSView *)responder isDescendantOf:view]);
}
static void saveResult(NSString *root,NSString *name,NSDictionary *data) {
    NSData *json=[NSJSONSerialization dataWithJSONObject:data options:0 error:nil];
    [json writeToFile:[root stringByAppendingPathComponent:name] atomically:YES];
}
// A/B/C use the native backing pixels, with neither masks nor fuzz. Never inspect the chat DOM.
static void stableChat(WKWebView *chat, WKWebView *base, NSString *root, NSString *phase,
                       NSTimeInterval deadline, NSData *previous) {
    NSString *stem=[@"draft-" stringByAppendingString:phase];
    void (^fail)(NSString *)=^(NSString *why){saveResult(root,[stem stringByAppendingString:@".json"],@{@"failure":why});};
    BOOL (^visible)(void)=^BOOL{
        return chat && base && chat.window && chat.window==base.window && chat.window.visible &&
            !chat.hiddenOrHasHiddenAncestor && !chat.loading && inside(base,chat.window.firstResponder) &&
            NSEqualSizes(chat.bounds.size, NSMakeSize(888,584));
    };
    if(!visible()){fail(@"visibility, size or focus");return;}
    [chat takeSnapshotWithConfiguration:nil completionHandler:^(NSImage *image,NSError *error){
        if(error || !image || !visible() || !NSEqualSizes(chat.bounds.size,image.size)){fail(@"snapshot");return;}
        CGImageRef src=[image CGImageForProposedRect:NULL context:nil hints:nil];
        if(!src){fail(@"snapshot pixels");return;}
        size_t w=CGImageGetWidth(src),h=CGImageGetHeight(src);
        if(!w||!h||w>4096||h>4096){fail(@"pixel dimensions");return;}
        NSMutableData *rgba=[NSMutableData dataWithLength:w*h*4];
        CGColorSpaceRef color=CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
        CGContextRef ctx=CGBitmapContextCreate(rgba.mutableBytes,w,h,8,w*4,color,kCGImageAlphaPremultipliedLast | kCGBitmapByteOrder32Big);
        CGColorSpaceRelease(color);
        if(!ctx){fail(@"bitmap");return;}
        CGContextDrawImage(ctx,CGRectMake(0,0,w,h),src);
        CGContextRelease(ctx);
        if(NSProcessInfo.processInfo.systemUptime>deadline){fail(@"unstable after 3 seconds");return;}
        if(![rgba isEqualToData:previous]){
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW,160*NSEC_PER_MSEC),dispatch_get_main_queue(),^{
                stableChat(chat,base,root,phase,deadline,rgba);
            });
            return;
        }
        NSString *path=[root stringByAppendingPathComponent:stem];
        NSBitmapImageRep *bitmap=[[NSBitmapImageRep alloc] initWithCGImage:src];
        if(![rgba writeToFile:[path stringByAppendingString:@".rgba"] atomically:YES] ||
           ![[bitmap representationUsingType:NSBitmapImageFileTypePNG properties:@{}]
             writeToFile:[path stringByAppendingString:@".png"] atomically:YES]){fail(@"save");return;}
        saveResult(root,[stem stringByAppendingString:@".json"],@{@"w":@(w),@"h":@(h)});
    }];
}
// Optional screenshot path for the isolated branding comparison. Uses only our two
// WKWebViews and fixed UI controls. No evaluation in the chat page.
static void captureBrand(NSWindow *shell, NSString *dir, int step) {
    NSString *progress=[dir stringByAppendingPathComponent:@"brand-step.json"];
    saveResult(dir,progress.lastPathComponent,@{@"step":@(step),@"active":@(NSApp.active),@"key":@(shell.isKeyWindow)});
    if (!shell.isKeyWindow || !NSApp.active) return;
    NSMutableArray *list=[NSMutableArray array];
    views(shell.contentView,list);
    WKWebView *base=nil,*chat=nil;
    for(WKWebView *page in list){
        if ([page.URL.scheme isEqual:@"tauri"])base=page;
        if ([page.URL.scheme isEqual:@"http"] && [page.URL.host isEqual:@"127.0.0.1"])chat=page;
    }
    if(!base || !chat || chat.hiddenOrHasHiddenAncestor || chat.loading){
        saveResult(dir,progress.lastPathComponent,@{@"step":@(step),@"ready":@NO});
        return;
    }
    void (^next)(void)=^{later(^{captureBrand(shell,dir,step+1);});};
    void (^photo)(NSString *)=^(NSString *name){
        NSRect frame=[chat convertRect:chat.bounds toView:base];
        if(base.flipped)frame.origin.y=base.bounds.size.height-NSMaxY(frame);
        snapshot(base,chat,frame,[dir stringByAppendingPathComponent:[@"mac-" stringByAppendingString:name]]);
    };
    const double w=chat.bounds.size.width,h=chat.bounds.size.height;
    switch(step) {
        case 0:sizeWindow(shell,1440,820);break;
        case 1:later(next);return;
        case 2:photo(@"welcome.png");break;
        case 3:[shell makeFirstResponder:chat];clickInChat(shell,chat,0.5+212/w,0.5-60/h);break;
        case 4: {
            [chat findString:@"开始使用" withConfiguration:nil completionHandler:^(WKFindResult *r){
                if(r.matchFound)clickInChat(shell,chat,0.5+152/w,0.5+57/h);
                later(next);
            }];
            return;
        }
        case 5:[shell makeFirstResponder:base];break;
        case 6:photo(@"expanded.png");break;
        case 7:clickInChat(shell,chat,140/w,1-85/h);break;
        case 8:[shell makeFirstResponder:base];break;
        case 9:photo(@"home.png");break;
        case 10:clickInChat(shell,chat,258/w,1-36/h);break;
        case 11:photo(@"collapsed.png");break;
        case 12:sizeWindow(shell,960,640);break;
        case 13:photo(@"narrow.png");break;
        case 14:
            [@"done" writeToFile:[dir stringByAppendingPathComponent:@"brand-complete"]
                     atomically:YES encoding:NSUTF8StringEncoding error:nil];
            return;
    }
    next();
}

int ui_probe(void *s, void *a, const char *dir, const char *cmd, double *edges) {
    if(!NSThread.isMainThread) return -1;
    NSWindow *shell=(__bridge NSWindow *)s, *automation=(__bridge NSWindow *)a;
    NSString *root=[NSString stringWithUTF8String:dir],*action=[NSString stringWithUTF8String:cmd];
    NSMutableArray *main=[NSMutableArray array], *other=[NSMutableArray array];
    views(shell.contentView,main); views(automation.contentView,other);
    WKWebView *base=nil,*chat=nil,*control=other.firstObject;
    for(WKWebView *v in main){
        if([v.URL.scheme isEqualToString:@"tauri"])base=v;
        else if([v.URL.scheme isEqualToString:@"http"])chat=v;
    }
    NSRect frame=NSZeroRect;
    if(base && chat){
        frame=[chat convertRect:chat.bounds toView:base];
        if(base.flipped) frame.origin.y=base.bounds.size.height-NSMaxY(frame);
        edges[0]=NSMinX(frame); edges[1]=base.bounds.size.height-NSMaxY(frame);
        edges[2]=NSMaxX(frame); edges[3]=base.bounds.size.height-NSMinY(frame);
    }
    NSArray<NSString *> *args=[action componentsSeparatedByString:@"-"];
    if(args.count==3 && ([args[0] isEqual:@"view"] || [args[0] isEqual:@"shell"])){
        NSWindow *window=[args[0] isEqual:@"view"]?automation:shell;
        int w=args[1].intValue,h=args[2].intValue;
        if(w<960||h<640||w>1440||h>820)return -1;
        [window makeKeyAndOrderFront:nil];
        sizeWindow(window,w,h);
    } else if(args.count==2 && ([args[0] isEqual:@"measureView"] || [args[0] isEqual:@"measureShell"])){
        int idx=args[1].intValue;
        if(idx<1||idx>128)return -1;
        BOOL mainView=[args[0] isEqual:@"measureShell"];
        NSString *file=[root stringByAppendingPathComponent:[NSString stringWithFormat:@"viewport-%d.json",idx]];
        measure(mainView?shell:automation,mainView?base:control,mainView?chat:nil,file);
    } else if(args.count==2 && ([args[0] isEqual:@"shot"]||[args[0] isEqual:@"chat"])){
        int index=args[1].intValue;
        BOOL combined=[args[0] isEqual:@"chat"];
        if(index<1||index>32||!control||(combined&&(!base||!chat||chat.hidden)))return -1;
        NSString *name=[NSString stringWithFormat:@"picture-%d.png",index];
        snapshot(combined?base:control,combined?chat:nil,frame,[root stringByAppendingPathComponent:name]);
    } else if(args.count==3 && [args[0] isEqual:@"pointer"]){
        int x=args[1].intValue,y=args[2].intValue;
        if(x<=0||x>=control.bounds.size.width||y<=0||y>=control.bounds.size.height)return -1;
        NSPoint location=[control convertPoint:NSMakePoint(x,control.flipped?y:control.bounds.size.height-y) toView:nil];
        NSEvent *move=[NSEvent mouseEventWithType:NSEventTypeMouseMoved location:location
             modifierFlags:0 timestamp:NSProcessInfo.processInfo.systemUptime
             windowNumber:automation.windowNumber context:nil eventNumber:0 clickCount:0 pressure:0];
        [NSApp activateIgnoringOtherApps:YES];
        [automation makeKeyAndOrderFront:nil];
        automation.acceptsMouseMovedEvents=YES;
        [NSApp postEvent:move atStart:NO];
    } else if([action isEqual:@"keyboard"]){
        [NSApp activateIgnoringOtherApps:YES];
        [automation makeKeyAndOrderFront:nil];
        [automation makeFirstResponder:control];
        later(^{
            NSResponder *responder=automation.firstResponder;
            saveResult(root,@"keyboard.json",@{@"active":@(NSApp.active),@"keyWindow":@(automation.isKeyWindow),
                @"responder":responder?NSStringFromClass(responder.class):@"none",@"inside":@(inside(control,responder))});
        });
    } else if([@[@"tab",@"space",@"escape"] containsObject:action]){
        if(!automation.isKeyWindow || !inside(control,automation.firstResponder))return -1;
        if([action isEqual:@"tab"])press(automation,@"\t",48,0);
        if([action isEqual:@"space"])press(automation,@" ",49,0);
        if([action isEqual:@"escape"])press(automation,@"\033",53,0);
    } else if([action isEqual:@"draft"]){
        if(!chat || chat.hidden)return -1;
        [NSApp activateIgnoringOtherApps:YES];[shell makeKeyAndOrderFront:nil];[shell makeFirstResponder:chat];
        [chat findString:@"预览版说明" withConfiguration:nil completionHandler:^(WKFindResult *r){
          // The shorter MoneyAgent notice keeps the centred dialog and its bottom action.
          if(r.matchFound)clickInChat(shell,chat,0.74,0.397);
          later(^{
           [chat findString:@"开始使用" withConfiguration:nil completionHandler:^(WKFindResult *prompt){
            if(prompt.matchFound)clickInChat(shell,chat,0.671,0.598);
            later(^{
                // Match the empty composer's pointer and focus history to draft-input.
                [shell makeFirstResponder:chat];
                clickInChat(shell,chat,0.65,0.46);
                later(^{
                    if(!inside(chat,shell.firstResponder))return;
                    [shell makeFirstResponder:base];
                    later(^{stableChat(chat,base,root,@"A",NSProcessInfo.processInfo.systemUptime+3,nil);});
                });
            });
           }];
          });
        }];
    } else if([action isEqual:@"draft-input"]){
        if(!chat || chat.hidden || !shell.isKeyWindow)return -1;
        [shell makeFirstResponder:chat];
        clickInChat(shell,chat,0.65,0.46);
        later(^{
            if(!inside(chat,shell.firstResponder))return;
            NSString *draft=@"uicanary";
            const unsigned short codes[]={32,34,8,0,45,0,15,16};
            for(int i=0;i<draft.length;i++)press(shell,[draft substringWithRange:NSMakeRange(i,1)],codes[i],0);
            later(^{
                [shell makeFirstResponder:base];
                later(^{stableChat(chat,base,root,@"B",NSProcessInfo.processInfo.systemUptime+3,nil);});
            });
        });
    } else if([action isEqual:@"check-draft"]){
        [shell makeFirstResponder:base];
        later(^{stableChat(chat,base,root,@"C",NSProcessInfo.processInfo.systemUptime+3,nil);});
    }
    NSArray *styles=@[NSAppearanceNameAqua,NSAppearanceNameDarkAqua];
    int result=0;
    if([[shell.effectiveAppearance bestMatchFromAppearancesWithNames:styles] isEqual:NSAppearanceNameAqua] &&
       [[automation.effectiveAppearance bestMatchFromAppearancesWithNames:styles] isEqual:NSAppearanceNameAqua])result|=1;
    if([[[NSUserDefaults standardUserDefaults] stringForKey:@"AppleInterfaceStyle"] isEqual:@"Dark"])result|=2;
    if(!chat||chat.hiddenOrHasHiddenAncestor)result|=4;
    return result;
}

// A2.6. Only the test shell receives scripted controls; interrogate the
// separate Harness view with public findString and native window coordinates.
void portal_probe(void *s, const char *dir, const char *cmd) {
    NSWindow *shell=(__bridge NSWindow *)s;
    NSString *root=[NSString stringWithUTF8String:dir],*action=[NSString stringWithUTF8String:cmd];
    static id activity=nil,keys=nil;
    if([action isEqual:@"clock"]){
        if(!activity) activity=[NSProcessInfo.processInfo beginActivityWithOptions:
            NSActivityIdleDisplaySleepDisabled|NSActivityIdleSystemSleepDisabled|NSActivityUserInitiated
            reason:@"MoneyAgent isolated foreground measurements"];
        if(!keys) keys=[NSEvent addLocalMonitorForEventsMatchingMask:NSEventMaskKeyDown|NSEventMaskKeyUp|NSEventMaskFlagsChanged
             handler:^NSEvent *(NSEvent *event){return event.window==shell?nil:event;}];
        shell.ignoresMouseEvents=YES;
        shell.collectionBehavior=(shell.collectionBehavior & ~NSWindowCollectionBehaviorMoveToActiveSpace)
            |NSWindowCollectionBehaviorCanJoinAllSpaces|NSWindowCollectionBehaviorFullScreenAuxiliary;
        [shell setContentSize:NSMakeSize(960,640)];
        shell.level=NSFloatingWindowLevel;
        NSRect screen=(shell.screen?:NSScreen.mainScreen).visibleFrame;
        [shell setFrameOrigin:NSMakePoint(NSMaxX(screen)-120,NSMinY(screen)+96-shell.frame.size.height)];
        [shell orderFrontRegardless];
        return;
    }
    if([action isEqual:@"close"]||[action isEqual:@"quit"]){
        if(activity){[NSProcessInfo.processInfo endActivity:activity];activity=nil;}
        if(keys){[NSEvent removeMonitor:keys];keys=nil;}
        shell.ignoresMouseEvents=NO;
    }
    if([action isEqual:@"close"]){[shell performClose:nil];return;}
    if([action isEqual:@"quit"]){
        [@"ok" writeToFile:[root stringByAppendingPathComponent:@"continue"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
        [NSApp unhide:nil];
        [NSApp activateIgnoringOtherApps:YES];
        [shell makeKeyAndOrderFront:nil];
        // The dual-window driver does not run the legacy activate/hide/restore cycle.
        later(^{finish(shell,root,YES,12);});return;
    }
    NSMutableArray *list=[NSMutableArray array];views(shell.contentView,list);
    WKWebView *base=nil,*chat=nil;
    for(WKWebView *v in list){
        if([v.URL.scheme isEqual:@"tauri"]&&[v.URL.host isEqual:@"localhost"])base=v;
        if([v.URL.scheme isEqual:@"http"]&&[v.URL.host isEqual:@"127.0.0.1"])chat=v;
    }
    if(!base||!chat)return;
    if(!strcmp(cmd,"macquote")){
        [shell makeKeyAndOrderFront:nil];[shell makeFirstResponder:chat];
        [chat evaluateJavaScript:@"(()=>{document.getElementById('m1-test-synthetic-anchor')?.remove();const e=Array.from(document.querySelectorAll('[contenteditable=true],textarea')).find(x=>x.getClientRects().length);if(!e)return false;e.focus();document.execCommand('insertText',false,'客户端行情验收');return true})()"
           completionHandler:^(id ok,NSError *err){if(!err && [ok boolValue])later(^{press(shell,@"\r",36,0);});}];
        return;
    }
    if([action isEqual:@"link-notice"]){
        [chat evaluateJavaScript:@"(()=>{const s=[...document.querySelectorAll('[role=status]')].filter(v=>v.getClientRects().length).map(v=>v.textContent);return {blocked:s.includes('链接地址未通过安全检查，已拒绝打开。'),failed:s.includes('无法打开链接，请检查默认浏览器后重试。')}})()"
             completionHandler:^(NSDictionary *flags,NSError *err){if(!err)saveResult(root,@"link-notice.json",flags);}];
        return;
    }
    if([action isEqual:@"link"] || [action isEqual:@"link-denied"] || [action isEqual:@"link-failure"]){
        // 固定合成 URL，m1-test 的窗口回调只记目标，不启动系统浏览器。
        [shell makeKeyAndOrderFront:nil];
        NSString *target=[action isEqual:@"link-denied"]?@"https://198.19.0.1/blocked":[action isEqual:@"link-failure"]?@"https://1.1.1.1/not-opened":@"https://1.1.1.1/portal-link-test";
        NSString *script=@"(()=>{const a=document.createElement('a');a.id='m1-test-synthetic-anchor';a.href='https://1.1.1.1/portal-link-test';a.target='_blank';a.rel='noopener';a.style='position:fixed;inset:40%;display:block;z-index:2147483647';a.textContent='合成链接';a.onclick=()=>setTimeout(()=>a.remove(),100);document.body.appendChild(a)})()";
        [chat evaluateJavaScript:[script stringByReplacingOccurrencesOfString:@"https://1.1.1.1/portal-link-test" withString:target]
              completionHandler:^(id value,NSError *err){
                 if(!err)later(^{clickInChat(shell,chat,.5,.5);});
              }];
        return;
    }
    if([action isEqual:@"welcome"]){
        [shell makeFirstResponder:chat];clickInChat(shell,chat,0.5+212/chat.bounds.size.width,0.5-60/chat.bounds.size.height);
        later(^{[chat findString:@"开始使用" withConfiguration:nil completionHandler:^(WKFindResult *r){
             if(r.matchFound)clickInChat(shell,chat,0.5+152/chat.bounds.size.width,0.5+57/chat.bounds.size.height);
        }];});return;
    }
    if([action isEqual:@"find"]){
        [chat findString:@"双端同步验收" withConfiguration:nil completionHandler:^(WKFindResult *r){
            saveResult(root,@"find.json",@{@"found":@(r.matchFound)});
        }];return;
    }
    NSRect frame=[chat convertRect:chat.bounds toView:base];
    if(base.flipped)frame.origin.y=base.bounds.size.height-NSMaxY(frame);
    if([action isEqual:@"inspect"]){
        NSArray *rect=@[@(NSMinX(frame)),@(base.bounds.size.height-NSMaxY(frame)),@(NSMaxX(frame)),@(base.bounds.size.height-NSMinY(frame))];
        [base evaluateJavaScript:@"[innerWidth,innerHeight,document.querySelector('.tc-shell').innerText,document.querySelector('.tc-dialog')?.innerText??'',document.visibilityState]"
          completionHandler:^(NSArray *values,NSError *error){
            if(!error)saveResult(root,@"inspect.json",@{@"bounds":rect,@"shell":values,@"shown":@(!chat.hiddenOrHasHiddenAncestor),@"active":@(shell.visible&&NSApp.active),
                @"onSpace":@(shell.onActiveSpace),@"ordered":@(shell.visible),
                @"uncovered":@((shell.occlusionState&NSWindowOcclusionStateVisible)!=0)});
        }];return;
    }
    for(NSString *page in @[@"agent",@"exchanges",@"assets",@"settings"]){
        if([action isEqual:[@"snap-" stringByAppendingString:page]]){
            snapshot(base,chat.hiddenOrHasHiddenAncestor?nil:chat,frame,[root stringByAppendingPathComponent:[action stringByAppendingString:@".png"]]);return;
        }
        if([action isEqual:page]){
            [base evaluateJavaScript:[NSString stringWithFormat:@"window.dispatchEvent(new CustomEvent('trading:navigate',{detail:'%@'}))",page] completionHandler:nil];return;
        }
    }
    NSDictionary *actions=@{@"next":@".tc-dialog footer .tc-primary",@"cancel":@".tc-dialog-heading button",@"cancelReplace":@".tc-dialog footer button:first-child",@"manual":@".tc-tools button",@"connect":@".tc-empty .tc-primary"};
    if(actions[action])[base evaluateJavaScript:[NSString stringWithFormat:@"document.querySelector('%@')?.click()",actions[action]] completionHandler:nil];
}
