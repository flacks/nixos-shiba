/* SPDX-License-Identifier: MIT */
/* The inserted functions are unchanged kernel C; transport/policy boundaries are modeled. */
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <limits.h>

typedef uint32_t u32;
#define BIT(n) (1U << (n))
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define READ_ONCE(x) (*(volatile __typeof__(x) *)&(x))
#define WRITE_ONCE(x, v) (READ_ONCE(x) = (v))
#define tcpm_log(...) ((void)0)
#define EXPORT_SYMBOL_GPL(x)
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
enum { TCPM_RESET_EVENT=BIT(0), TCPM_VBUS_EVENT=BIT(1), TCPM_CC_EVENT=BIT(2),
       TCPM_FRS_EVENT=BIT(3), TCPM_SOURCING_VBUS=BIT(4), TCPM_PORT_CLEAN=BIT(5),
       TCPM_PORT_ERROR=BIT(6) };
enum { SNK_READY, FR_SWAP_SEND, ERROR_RECOVERY, AMS_START, FR_SWAP_SEND_TIMEOUT,
       FR_SWAP_SNK_SRC_TRANSITION_TO_OFF, FR_SWAP_SNK_SRC_NEW_SINK_READY,
       FR_SWAP_SNK_SRC_SOURCE_VBUS_APPLIED, CHECK_CONTAMINANT, TOGGLING, PORT_RESET,
       FAST_ROLE_SWAP };
enum typec_cc_status { CC_OPEN };
enum power_supply_property { POWER_SUPPLY_PROP_USB_TYPE, POWER_SUPPLY_PROP_ONLINE,
       POWER_SUPPLY_PROP_PRESENT, POWER_SUPPLY_PROP_VOLTAGE_MIN,
       POWER_SUPPLY_PROP_VOLTAGE_MAX, POWER_SUPPLY_PROP_VOLTAGE_NOW,
       POWER_SUPPLY_PROP_CURRENT_MAX, POWER_SUPPLY_PROP_CURRENT_NOW,
       POWER_SUPPLY_PROP_INPUT_POWER_LIMIT };
union power_supply_propval { int intval; };
struct tcpm_port;
struct power_supply { struct tcpm_port *port; };
struct tcpc_dev {
    int (*get_vbus)(struct tcpc_dev *);
    int (*get_cc)(struct tcpc_dev *, enum typec_cc_status *, enum typec_cc_status *);
    bool (*is_vbus_vsafe0v)(struct tcpc_dev *);
};
struct kthread_work { int unused; };
struct tcpm_port {
    int lock, pd_event_lock, state, upcoming_state, usb_type;
    u32 pd_events;
    bool vbus_present, vbus_never_low, vbus_vsafe0v, vbus_source, vbus_charge;
    int vbus_status;
    struct tcpc_dev *tcpc;
    struct power_supply *psy;
    struct kthread_work event_work;
    bool registered;
    void *wq, *fixed_batt, *typec_port, *role_sw, *port_altmode[2];
    int fixed_batt_cnt;
    int vdm_discovery_timer, enable_frs_timer, vdm_state_machine_timer, state_machine_timer;
};
static int sample, safe_sample, reads, safe_reads, cc_calls, reset_calls;
static int on_calls, off_calls, zero_calls, changed, hard_resets, state_calls;
static int ams_calls, source_role, toggles, reset_mutates, queued_cc, observed_status;
static unsigned int cases;
static int teardown, worker_stopped, drain_event, unreg_steps;
static struct tcpm_port *active_port;
static void tcpm_pd_event_handler(struct kthread_work *work);
static void mutex_lock(int *l) { assert(!*l); *l=1; }
static void mutex_unlock(int *l) { assert(*l==1); *l=0; }
#define spin_lock mutex_lock
#define spin_unlock mutex_unlock
static int get_vbus(struct tcpc_dev *t) { reads++; return sample; }
static bool get_safe(struct tcpc_dev *t) { safe_reads++; return safe_sample; }
static int get_cc(struct tcpc_dev *t, enum typec_cc_status *a, enum typec_cc_status *b)
{ *a=*b=CC_OPEN; cc_calls++; return 0; }
static void power_supply_changed(struct power_supply *psy)
{ assert(psy && psy->port); changed++; observed_status=psy->port->vbus_status; }
static void _tcpm_pd_vbus_on(struct tcpm_port *p)
{ on_calls++; p->vbus_present=true; p->vbus_vsafe0v=false; }
static void _tcpm_pd_vbus_off(struct tcpm_port *p)
{ off_calls++; p->vbus_present=false; p->vbus_never_low=false; }
static void _tcpm_pd_vbus_vsafe0v(struct tcpm_port *p)
{ zero_calls++; p->vbus_vsafe0v=true; }
static void _tcpm_cc_change(struct tcpm_port *p, enum typec_cc_status a, enum typec_cc_status b)
{ if (queued_cc) { p->pd_events|=TCPM_CC_EVENT; queued_cc=0; } }
static void _tcpm_pd_hard_reset(struct tcpm_port *p) { hard_resets++; }
static int tcpm_ams_start(struct tcpm_port *p, int a) { ams_calls++; return 0; }
static bool tcpm_port_is_source(struct tcpm_port *p) { return source_role; }
static bool tcpm_port_is_debug_source(struct tcpm_port *p) { return false; }
static void tcpm_set_state(struct tcpm_port *p, int state, int delay)
{ p->state=state; state_calls++; }
static int tcpm_start_toggling(struct tcpm_port *p, int cc) { toggles++; return 1; }
static int tcpm_rp_cc(struct tcpm_port *p) { return 0; }
static int tcpm_default_state(struct tcpm_port *p) { return SNK_READY; }
static void tcpm_reset_port(struct tcpm_port *p)
{
    reset_calls++;
    if (teardown) assert(worker_stopped && p->vbus_status==-ENODATA && !p->registered);
    if (reset_mutates) p->vbus_charge=false;
}
static void kthread_destroy_worker(void *w)
{
    assert(!worker_stopped && !active_port->registered);
    if (drain_event) tcpm_pd_event_handler(&active_port->event_work);
    worker_stopped=1;
}
static void hrtimer_cancel(int *t) { assert(worker_stopped); }
static void power_supply_put_system_batteries(void *b, int n) { assert(worker_stopped); }
static void tcpm_port_unregister_pd(struct tcpm_port *p) { unreg_steps++; }
static void typec_unregister_altmode(void *a) { unreg_steps++; }
static void typec_unregister_port(void *p) { unreg_steps++; }
static void usb_role_switch_put(void *s) { unreg_steps++; }
static void tcpm_debugfs_exit(struct tcpm_port *p) { unreg_steps++; }
static struct tcpm_port *power_supply_get_drvdata(struct power_supply *p) { return p->port; }
static int tcpm_psy_get_online(struct tcpm_port *p, union power_supply_propval *v)
{ v->intval=p->vbus_charge; return 0; }
#define OTHER_PROP(name) static int name(struct tcpm_port *p, union power_supply_propval *v) { v->intval=123; return 0; }
OTHER_PROP(tcpm_psy_get_voltage_min)
OTHER_PROP(tcpm_psy_get_voltage_max)
OTHER_PROP(tcpm_psy_get_voltage_now)
OTHER_PROP(tcpm_psy_get_current_max)
OTHER_PROP(tcpm_psy_get_current_now)
OTHER_PROP(tcpm_psy_get_input_power_limit)

/* ACTUAL_FUNCTIONS */
/* ACTUAL_PROPERTIES */

static struct tcpc_dev tcpc={ .get_vbus=get_vbus, .get_cc=get_cc };
static struct power_supply psy;
static void setup(struct tcpm_port *p, unsigned int bits, int value, int safe)
{
    memset(p, 0, sizeof(*p));
    p->tcpc=&tcpc; p->psy=&psy; psy.port=p;
    p->vbus_present=bits&1; p->vbus_never_low=bits&2; p->vbus_vsafe0v=bits&4;
    p->vbus_status=-ENODATA; p->state=SNK_READY;
    sample=value; safe_sample=safe; tcpc.is_vbus_vsafe0v=safe<0 ? NULL : get_safe;
    reads=safe_reads=cc_calls=reset_calls=on_calls=off_calls=zero_calls=changed=0;
    hard_resets=state_calls=ams_calls=source_role=toggles=reset_mutates=queued_cc=0;
    observed_status=INT_MIN;
    teardown=worker_stopped=drain_event=unreg_steps=0; active_port=p;
}
static void verify_present(struct tcpm_port *p, int status)
{
#ifndef POLICY_ONLY
    union power_supply_propval v={.intval=9191};
    int ret=tcpm_psy_get_prop(p->psy, POWER_SUPPLY_PROP_PRESENT, &v);
    assert(ret==(status<0 ? status : 0));
    assert(v.intval==(status<0 ? 9191 : status));
    assert(!p->lock && !p->pd_event_lock);
#else
    (void)p; (void)status;
#endif
}
int main(void)
{
    struct tcpm_port p;
    int samples[]={-EIO,-ENXIO,-ETIMEDOUT,-EAGAIN,-ENODATA,INT_MIN,0,1,2,INT_MAX};
    /* Exercise the real event function, including shared/pending event processing. */
    for (unsigned int b=0;b<8;b++)
    for (unsigned int s=0;s<sizeof(samples)/sizeof(samples[0]);s++)
    for (int safe=-1;safe<=1;safe++) {
        setup(&p,b,samples[s],safe);
        p.pd_events=TCPM_VBUS_EVENT|TCPM_CC_EVENT|TCPM_RESET_EVENT;
        tcpm_pd_event_handler(&p.event_work);
        assert(reads==1 && cc_calls==1 && hard_resets==1 && !p.pd_events);
        assert(!p.lock && !p.pd_event_lock);
        if (sample<0) {
            if (on_calls || off_calls || zero_calls)
                fprintf(stderr,"read errno %d dispatched a fabricated VBUS transition\n",sample);
            assert(!on_calls && !off_calls && !zero_calls && !safe_reads);
            assert(p.vbus_present==!!(b&1) && p.vbus_never_low==!!(b&2) && p.vbus_vsafe0v==!!(b&4));
        } else if (sample) {
            assert(on_calls==1 && !off_calls && !zero_calls && !safe_reads);
            assert(p.vbus_present && !p.vbus_vsafe0v);
        } else {
            assert(!on_calls && off_calls==1 && zero_calls==(safe!=0));
            assert(safe_reads==(safe>=0) && !p.vbus_present && !p.vbus_never_low);
        }
#ifndef POLICY_ONLY
        int status=sample<0 ? sample : !!sample;
        assert(p.vbus_status==status && changed==(status!=-ENODATA));
        if (changed) assert(observed_status==status);
        verify_present(&p,status);
#endif
        cases++;
        /* Reset must preserve last-good voltage flags if this new sample fails. */
        setup(&p,b,samples[s],safe);
        tcpm_init(&p);
        assert(reads==1 && reset_calls==1 && cc_calls==1 && p.state==PORT_RESET);
        if (sample<0) {
            assert(!safe_reads && p.vbus_present==!!(b&1));
            assert(p.vbus_never_low==!!(b&2) && p.vbus_vsafe0v==!!(b&4));
        } else {
            assert(p.vbus_present==!!sample);
            assert(p.vbus_never_low==(sample ? true : !!(b&2)));
            assert(p.vbus_vsafe0v==(sample ? false : safe!=0));
            assert(safe_reads==(!sample && safe>=0));
        }
#ifndef POLICY_ONLY
        verify_present(&p,sample<0 ? sample : !!sample);
#endif
        cases++;
    }
#ifndef POLICY_ONLY
    setup(&p,7,1,-1);
    verify_present(&p,-ENODATA);
    bool advertised=false;
    for (unsigned int i=0;i<ARRAY_SIZE(tcpm_psy_props);i++)
        advertised|=tcpm_psy_props[i]==POWER_SUPPLY_PROP_PRESENT;
    assert(advertised); cases++;
    int sequence[]={1,1,-EIO,-EIO,0,0,-ETIMEDOUT,2};
    int last=-ENODATA, expected_changes=0;
    for (unsigned int i=0;i<sizeof(sequence)/sizeof(sequence[0]);i++) {
        sample=sequence[i]; p.pd_events=TCPM_VBUS_EVENT;
        int status=sample<0 ? sample : !!sample;
        expected_changes+=status!=last; last=status;
        tcpm_pd_event_handler(&p.event_work);
        assert(changed==expected_changes && p.vbus_status==status);
        verify_present(&p,status); cases++;
    }
    /* Reading PRESENT must not lock TCPM or perform more controller I/O. */
    int old_reads=reads; p.lock=1;
    union power_supply_propval v;
    assert(tcpm_psy_get_prop(&psy,POWER_SUPPLY_PROP_PRESENT,&v)==0 && v.intval==1);
    assert(p.lock==1 && reads==old_reads); p.lock=0; cases++;
    /* ONLINE remains charging policy; it must not become physical presence. */
    for (int charge=0;charge<=1;charge++) {
        p.vbus_charge=charge;
        assert(tcpm_psy_get_prop(&psy,POWER_SUPPLY_PROP_ONLINE,&v)==0 && v.intval==charge);
        verify_present(&p,1); cases++;
    }
    /* Synthetic FRS sourcing does not publish a successful physical sample. */
    setup(&p,0,-EIO,-1); source_role=1;
    p.pd_events=TCPM_VBUS_EVENT|TCPM_SOURCING_VBUS|TCPM_FRS_EVENT|TCPM_PORT_ERROR;
    tcpm_pd_event_handler(&p.event_work);
    assert(on_calls==1 && ams_calls==1 && p.vbus_source && p.state==ERROR_RECOVERY);
    assert(p.vbus_status==-EIO); verify_present(&p,-EIO); cases++;
    /* A concurrent CC event may queue another event; read failure cannot drop it. */
    setup(&p,3,-EIO,-1); queued_cc=1;
    p.pd_events=TCPM_VBUS_EVENT|TCPM_CC_EVENT;
    tcpm_pd_event_handler(&p.event_work);
    assert(reads==1 && cc_calls==2 && !p.pd_events); cases++;
    setup(&p,0,-EIO,-1); p.state=CHECK_CONTAMINANT;
    p.pd_events=TCPM_VBUS_EVENT|TCPM_PORT_CLEAN;
    tcpm_pd_event_handler(&p.event_work);
    assert(toggles==1 && p.state==TOGGLING && !on_calls && !off_calls); cases++;
    /* Pending worker samples cannot restore PRESENT after unregister invalidates it. */
    for (int drain=0;drain<=1;drain++) {
        setup(&p,7,1,-1); p.vbus_status=1; p.registered=true;
        p.pd_events=TCPM_VBUS_EVENT; drain_event=drain; teardown=1;
        tcpm_unregister_port(&p);
        assert(worker_stopped && !p.registered && !p.wq && unreg_steps==6);
        assert(changed==1 && observed_status==-ENODATA);
        verify_present(&p,-ENODATA); cases++;
    }
#endif
    printf("TCPM actual-C VBUS cases: %u passed (UBSan)\n",cases);
}
