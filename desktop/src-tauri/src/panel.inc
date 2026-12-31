// Included from browser.m; the desktop owns all UI and never delegates clicks to a URL.
extern void ma_notice_open(const char *ref);
@interface MANotice : NSPanel
@property(copy) NSString *ref;
@property(strong) NSTextField *count;
@property(nonatomic) NSInteger remaining;
@property(nonatomic) NSInteger extraCount;
@end
static NSMutableArray<MANotice *> *ma_cards;
static void ma_layout(void) {
    NSRect f=(NSScreen.mainScreen ?: NSScreen.screens.firstObject).visibleFrame;
    CGFloat y=NSMaxY(f)-12;
    for (MANotice *p in ma_cards) {
        [p setFrameTopLeftPoint:NSMakePoint(NSMaxX(f)-376,y)];
        y-=p.frame.size.height+8;
    }
}
@implementation MANotice
- (BOOL)canBecomeKeyWindow {return NO;}
- (BOOL)canBecomeMainWindow {return NO;}
- (void)dismiss {
    [self orderOut:nil];[ma_cards removeObjectIdenticalTo:self];ma_layout();
}
- (void)mouseDown:(NSEvent *)event {
    ma_notice_open(self.ref.UTF8String);
    [self dismiss];
}
@end
@interface MAHit : NSView
@end
@implementation MAHit
- (NSView*)hitTest:(NSPoint)p {return self;}
- (BOOL)acceptsFirstMouse:(NSEvent*)event {return YES;}
- (void)mouseDown:(NSEvent*)event {[(MANotice*)self.window mouseDown:event];}
@end
static NSTextField* ma_label(NSView *parent,NSRect frame,NSString *str,CGFloat size,BOOL bold) {
    NSTextField* t=[NSTextField labelWithString:str];t.frame=frame;
    t.font=[NSFont systemFontOfSize:size weight:bold?NSFontWeightSemibold:NSFontWeightRegular];
    t.textColor=[NSColor colorWithWhite:bold?0.12:0.28 alpha:1];t.lineBreakMode=NSLineBreakByTruncatingTail;
    [parent addSubview:t];return t;
}
void ma_panel(const char* text,const char* key,int level,int sound) {
    @autoreleasepool {
    NSString *message=[NSString stringWithUTF8String:text],*ref=[NSString stringWithUTF8String:key];
    dispatch_async(dispatch_get_main_queue(), ^{
        if(!ma_cards)ma_cards=[NSMutableArray new];
        if(ma_cards.count==3){
            MANotice *card=ma_cards.lastObject;
            card.extraCount+=1;
            card.count.stringValue=[NSString stringWithFormat:@"另有 %ld 条",(long)card.extraCount];
            if(level==2){card.remaining=-1;card.ref=@"";if(sound)NSBeep();}
            else if(card.remaining>0)card.remaining=MAX(card.remaining,level?20:8);
            return;
        }
        MANotice *p=[[MANotice alloc] initWithContentRect:NSMakeRect(0,0,360,104)
            styleMask:NSWindowStyleMaskBorderless|NSWindowStyleMaskNonactivatingPanel
            backing:NSBackingStoreBuffered defer:NO];
        p.ref=ref;p.releasedWhenClosed=NO;p.backgroundColor=NSColor.clearColor;p.opaque=NO;
        p.hasShadow=YES;p.hidesOnDeactivate=NO;p.level=NSStatusWindowLevel;
        p.collectionBehavior=NSWindowCollectionBehaviorCanJoinAllSpaces|NSWindowCollectionBehaviorFullScreenAuxiliary|NSWindowCollectionBehaviorTransient;
        MAHit *v=[[MAHit alloc]initWithFrame:NSMakeRect(0,0,360,104)];
        v.wantsLayer=YES;v.layer.backgroundColor=NSColor.whiteColor.CGColor;v.layer.cornerRadius=18;
        p.contentView=v;
        NSImageView *icon=[[NSImageView alloc]initWithFrame:NSMakeRect(14,51,36,36)];
        icon.image=NSApp.applicationIconImage;[v addSubview:icon];
        NSTextField* title=ma_label(v,NSMakeRect(60,67,220,21),level==2?@"紧急 · 请立即核对":level?@"平台模拟 · 订单更新":@"MoneyAgent · 提醒",14,YES);
        if(level==2)title.textColor=NSColor.systemRedColor;
        NSDateFormatter *df=[NSDateFormatter new];df.dateFormat=@"HH:mm";
        ma_label(v,NSMakeRect(296,68,54,18),[df stringFromDate:NSDate.date],12,NO);
        NSTextField *body=ma_label(v,NSMakeRect(60,25,285,39),message,13,NO);
        body.maximumNumberOfLines=2;body.cell.wraps=YES;body.cell.truncatesLastVisibleLine=YES;
        p.count=ma_label(v,NSMakeRect(254,6,98,18),@"",11,NO);
        p.remaining=level==2?-1:level?20:8;
        [ma_cards addObject:p];ma_layout();[p orderFrontRegardless];
        if(level==2&&sound)NSBeep();
#ifdef MA_QA
        NSString *r=NSProcessInfo.processInfo.environment[@"MA_ISOLATED_TRIAL"];
        if([r hasPrefix:@"/private/tmp/ma12."]&&[NSBundle.mainBundle.bundleIdentifier hasSuffix:@".licensetest"]&&p.isVisible){
            [[NSString stringWithFormat:@"%d",level] writeToFile:[r stringByAppendingPathComponent:@"runtime/panel-level"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
        }
#endif
        __weak MANotice *weak=p;
        [NSTimer scheduledTimerWithTimeInterval:1 repeats:YES block:^(NSTimer *timer){
            MANotice *m=weak;
            if(!m||m.remaining<0||!m.isVisible){[timer invalidate];return;}
            if(!NSPointInRect(NSEvent.mouseLocation,m.frame)&&--m.remaining==0){[m dismiss];[timer invalidate];}
        }];
    });
    }
}
