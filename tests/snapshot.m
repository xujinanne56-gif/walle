// In-process layout test. Use the project page without external automation or a browser profile.
#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>
static WebView *view;
static NSWindow *window;
static NSString *output;
static int attempts;
static void checkPage(void) {
    NSString *ready = [view stringByEvaluatingJavaScriptFromString:@"document.querySelectorAll('#links .row').length === 9 && document.querySelector('#refresh').getAttribute('aria-busy')==='false' && document.querySelector('.avatar').naturalWidth>0"];
    if (![ready isEqualToString:@"true"]) {
        if (++attempts>50) {
            NSString *count=[view stringByEvaluatingJavaScriptFromString:@"document.querySelectorAll('#links .row').length"];
            printf("Not ready. Rows: %d\n",count.intValue);
            exit(3);
        }
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW,300*NSEC_PER_MSEC),dispatch_get_main_queue(),^{checkPage();});
        return;
    }
    NSView *doc=view.mainFrame.frameView.documentView;
    [doc layoutSubtreeIfNeeded];
    NSBitmapImageRep *bitmap=[doc bitmapImageRepForCachingDisplayInRect:doc.bounds];
    [doc cacheDisplayInRect:doc.bounds toBitmapImageRep:bitmap];
    NSData *png=[bitmap representationUsingType:NSBitmapImageFileTypePNG properties:@{}];
    if (![png writeToFile:output atomically:YES]) exit(4);
    printf("Captured %ld x %ld\n",(long)bitmap.pixelsWide,(long)bitmap.pixelsHigh);
    exit(0);
}
int main(int argc,char **argv){
    @autoreleasepool {
        if(argc!=3) return 2;
        int port=atoi(argv[1]);
        if(port<1||port>65535) return 2;
        BOOL mobile=strcmp(argv[2],"mobile")==0;
        output=mobile?@"screenshots/fc03-mobile.png":@"screenshots/fc03-desktop.png";
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];
        NSRect frame=NSMakeRect(0,0,mobile?390:1440,mobile?1400:960);
        window=[[NSWindow alloc] initWithContentRect:frame styleMask:NSWindowStyleMaskBorderless backing:NSBackingStoreBuffered defer:NO];
        view=[[WebView alloc] initWithFrame:frame frameName:@"local-check" groupName:nil];
        WebPreferences *prefs=[[WebPreferences alloc] initWithIdentifier:nil];
        prefs.privateBrowsingEnabled=YES;
        prefs.javaScriptEnabled=YES;
        view.preferences=prefs;
        window.contentView=view;
        NSURL *url=[NSURL URLWithString:[NSString stringWithFormat:@"http://127.0.0.1:%d/",port]];
        [view.mainFrame loadRequest:[NSURLRequest requestWithURL:url]];
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW,NSEC_PER_SEC),dispatch_get_main_queue(),^{checkPage();});
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW,25*NSEC_PER_SEC),dispatch_get_main_queue(),^{exit(6);});
        [NSApp run];
    }
    return 0;
}
