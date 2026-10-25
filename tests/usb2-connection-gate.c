/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#define EXPORT_SYMBOL_GPL(x)
#define __must_hold(x)
#define trace_usb_gadget_connect(...)
#define trace_usb_gadget_disconnect(...)
#define trace_usb_gadget_deactivate(...)
#define trace_usb_gadget_activate(...)
#define dev_err(...) logs++
#define dev_warn(...) logs++
#define EP0_SETUP_PHASE 0
#define USB_STATE_NOTATTACHED 0
#define DWC3_PULL_UP_TIMEOUT 500
#define spin_lock_irqsave(l,f) ((f)=0,mutex_lock(l))
#define spin_unlock_irqrestore(l,f) ((void)(f),mutex_unlock(l))
struct usb_gadget;
struct usb_gadget_driver { void (*disconnect)(struct usb_gadget *); };
struct usb_gadget_ops { int (*pullup)(struct usb_gadget *, int); };
struct usb_udc {
    bool vbus, allow_connect, started;
    int connect_lock;
    struct usb_gadget *gadget;
    struct usb_gadget_driver *driver;
};
struct usb_gadget {
    bool connected, deactivated;
    struct usb_udc *udc;
    const struct usb_gadget_ops *ops;
};
struct dwc3 {
    bool softconnect, pullups_connected, gadget_fail_closed, gadget_connect_failed;
    bool connected, delayed_status;
    int ep0state, ep0_in_setup;
    struct usb_gadget *gadget;
    int lock;
    void *dev;
};
static int udc_lock, reset_error, start_error, run_error, cleanup_error;
static int resets, starts, runs, cleanups, logs, on_calls, off_calls, disconnects;
static int stopped, delayed, ep0_resets, wait_result=1;
static struct dwc3 dwc;
static void mutex_lock(int *l) { assert(!*l); *l=1; }
static void mutex_unlock(int *l) { assert(*l); *l=0; }
static int dwc3_core_soft_reset(struct dwc3 *d) { resets++; return reset_error; }
static void dwc3_event_buffers_setup(struct dwc3 *d) {}
static int __dwc3_gadget_start(struct dwc3 *d) { starts++; return start_error; }
static int dwc3_gadget_run_stop(struct dwc3 *d, int on)
{ assert(!d->lock); if (on) { runs++; d->pullups_connected=true; return run_error; }
  cleanups++; d->pullups_connected=false; return cleanup_error; }
static void dwc3_ep0_send_delayed_status(struct dwc3 *d) { assert(d->lock); delayed++; }
static void dwc3_stop_active_transfers(struct dwc3 *d) { assert(d->lock); }
static void __dwc3_gadget_stop(struct dwc3 *d) { assert(d->lock); stopped++; }
static void dwc3_ep0_reset_state(struct dwc3 *d) { assert(d->lock); ep0_resets++; d->ep0state=EP0_SETUP_PHASE; }
static void reinit_completion(int *c) {}
static int wait_for_completion_timeout(int *c, int t) { assert(!dwc.lock); return wait_result; }
static int msecs_to_jiffies(int t) { return t; }
static void usb_gadget_set_state(struct usb_gadget *g, int state) {}

/* ACTUAL_DWC3 */

static int pullup(struct usb_gadget *g, int on)
{
    assert(g->udc->connect_lock);
    dwc.softconnect=on;
    if (on) { on_calls++; return dwc3_gadget_soft_connect(&dwc); }
    off_calls++; return dwc3_gadget_soft_disconnect(&dwc);
}
static void disconnect(struct usb_gadget *g) { disconnects++; }
/* ACTUAL_UDC */
static struct usb_gadget_ops ops={.pullup=pullup};
static struct usb_gadget_driver driver={.disconnect=disconnect};
static struct usb_gadget g;
static struct usb_udc u;
static unsigned int cases;
static void setup(void)
{
    memset(&dwc,0,sizeof(dwc)); memset(&g,0,sizeof(g)); memset(&u,0,sizeof(u));
    dwc.gadget=&g;
    g.udc=&u; g.ops=&ops; u.gadget=&g; u.driver=&driver;
    u.started=u.allow_connect=true;
    reset_error=start_error=run_error=cleanup_error=0;
    resets=starts=runs=cleanups=logs=on_calls=off_calls=disconnects=0;
    stopped=delayed=ep0_resets=0; wait_result=1;
}
int main(void)
{
    setup(); mutex_lock(&u.connect_lock);
    assert(!usb_gadget_connect_locked(&g));
    if (on_calls) fputs("VBUS-absent explicit connect reached hardware\n",stderr);
    assert(!on_calls && !g.connected);
    mutex_unlock(&u.connect_lock); cases++;
#ifndef RED
    assert(!usb_udc_vbus_handler_sync(&g,true));
    assert(on_calls==1 && g.connected && dwc.pullups_connected); cases++;
    assert(!usb_udc_vbus_handler_sync(&g,false));
    assert(!g.connected && !dwc.pullups_connected && !u.vbus); cases++;
    for (int deactivated=0;deactivated<=1;deactivated++)
    for (int started=0;started<=1;started++)
    for (int allowed=0;allowed<=1;allowed++) {
        setup(); g.deactivated=deactivated; u.started=started; u.allow_connect=allowed;
        assert(!usb_udc_vbus_handler_sync(&g,true));
        assert(on_calls==(!deactivated && started && allowed));
        if (deactivated) {
            assert(!usb_gadget_activate(&g));
            assert(on_calls==(started && allowed));
        }
        assert(!usb_udc_vbus_handler_sync(&g,false)); cases++;
    }
    setup(); u.vbus=true;
    mutex_lock(&u.connect_lock); assert(!usb_gadget_connect_locked(&g)); mutex_unlock(&u.connect_lock);
    assert(!usb_gadget_deactivate(&g) && g.deactivated && !dwc.pullups_connected);
    assert(!usb_udc_vbus_handler_sync(&g,false));
    assert(!usb_udc_vbus_handler_sync(&g,true) && g.deactivated && on_calls==1);
    assert(!usb_gadget_activate(&g) && on_calls==2); cases++;
    for (int closed=0;closed<=1;closed++)
    for (int phase=0;phase<3;phase++)
    for (int cleanup=0;cleanup<=1;cleanup++) {
        setup(); dwc.gadget_fail_closed=closed;
        if (phase==0) reset_error=-EIO;
        if (phase==1) start_error=-ENXIO;
        if (phase==2) run_error=-ETIMEDOUT;
        cleanup_error=cleanup ? -EREMOTEIO : 0;
        int expected=phase==0 ? -EIO : phase==1 ? -ENXIO : -ETIMEDOUT;
        assert(usb_udc_vbus_handler_sync(&g,true)==expected);
        assert(!g.connected && runs==(phase==2));
        assert(cleanups==(phase==2));
        assert(!closed || !dwc.softconnect);
        reset_error=start_error=run_error=cleanup_error=0;
        int before=runs;
        assert(usb_udc_vbus_handler_sync(&g,true)==(closed ? -EUCLEAN : 0));
        assert(runs==before+!closed); cases++;
    }
    /* A failure first reached through later binding must latch too. */
    setup(); dwc.gadget_fail_closed=true; u.started=false;
    assert(!usb_udc_vbus_handler_sync(&g,true) && !runs);
    u.started=true; g.connected=false; run_error=-ETIMEDOUT;
    mutex_lock(&u.connect_lock);
    assert(usb_gadget_connect_locked(&g)==-ETIMEDOUT);
    run_error=0; assert(usb_gadget_connect_locked(&g)==-EUCLEAN && runs==1);
    mutex_unlock(&u.connect_lock); cases++;
    /* Stop failure outside reconciliation must also close later connect. */
    for (int closed=0;closed<=1;closed++)
    for (int wait=0;wait<=1;wait++) {
        setup(); dwc.gadget_fail_closed=closed;
        assert(!usb_udc_vbus_handler_sync(&g,true));
        dwc.ep0state=1; dwc.delayed_status=true; wait_result=wait;
        cleanup_error=-EREMOTEIO;
        assert(usb_gadget_deactivate(&g)==-EREMOTEIO);
        assert(cleanups==1 && stopped==1 && delayed==1 && ep0_resets==!wait);
        assert(dwc.gadget_connect_failed==!!closed);
        /* UDC preserves connected on failed stop; explicitly recover its state. */
        cleanup_error=0; g.connected=false; g.deactivated=false;
        mutex_lock(&u.connect_lock);
        assert(usb_gadget_connect_locked(&g)==(closed ? -EUCLEAN : 0));
        mutex_unlock(&u.connect_lock); cases++;
    }
    setup(); g.udc=NULL;
    assert(usb_udc_vbus_handler_sync(&g,true)==-ENODEV); cases++;
#endif
    printf("UDC/DWC3 actual-C connection cases: %u passed (UBSan)\n",cases);
}
