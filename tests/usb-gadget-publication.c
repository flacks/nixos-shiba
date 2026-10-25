/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#define EXPORT_SYMBOL_GPL(x)
#define GFP_KERNEL 0
#define dev_err(...) ((void)0)
#define __must_hold(x)
#define USB_STATE_NOTATTACHED 0
struct device {void (*release)(struct device *);void *class,*groups;struct device *parent;int kobj;};
struct usb_gadget;
struct ops {void (*udc_stop)(struct usb_gadget *);};
struct usb_udc {
    struct device dev;
    struct usb_gadget *gadget;
    int connect_lock,list,vbus_work;
    bool started,vbus;
    void (*gadget_release)(struct device *);
};
struct usb_gadget {struct device dev;struct usb_udc *udc;struct ops *ops;bool initial_vbus_absent;int id_number,work;};
static int udc_lock,udc_list,udc_class,gadget_id_numbers;
static void *usb_udc_attr_groups;
static int phase,published,adds,stops,put_count,get_count;
static struct usb_udc allocated;
static struct usb_gadget gadget;
static void mutex_init(int *l){*l=0;}
static void mutex_lock(int *l){assert(!*l);*l=1;}
static void mutex_unlock(int *l){assert(*l);*l=0;}
#define kzalloc_obj(x) ((phase==1)?NULL:(memset(&allocated,0,sizeof(allocated)),&allocated))
static void device_initialize(struct device *d){}
static void usb_udc_release(struct device *d){}
static void usb_gadget_release(struct device *d){}
static const char *kobject_name(int *k){return "controller";}
static int dev_set_name(struct device *d,const char *f,...){return phase==2 && d==&allocated.dev ? -EIO : 0;}
static void get_device(struct device *d){get_count++;}
static void put_device(struct device *d){put_count++;}
static void check_publication(void){
    assert(allocated.gadget==&gadget && gadget.udc==&allocated);
    if(allocated.vbus!=!gadget.initial_vbus_absent)
        fputs("UDC VBUS was not initialized before publication\n",stderr);
    assert(allocated.vbus==!gadget.initial_vbus_absent);
    published++;
}
static void list_add_tail(int *a,int *b){assert(udc_lock);check_publication();}
static void list_del(int *a){assert(udc_lock);}
#define INIT_WORK(w,f) (*(w)=1)
static int device_add(struct device *d){check_publication();adds++;return (phase==3 && adds==1)||(phase==5 && adds==2)?-EIO:0;}
static void device_del(struct device *d){}
static void usb_gadget_set_state(struct usb_gadget *g,int s){}
static int ida_alloc(int *i,int f){return phase==4?-EIO:7;}
static void ida_free(int *i,int n){}
static int sysfs_create_link(int *a,int *b,const char *s){return phase==6?-EIO:0;}
static void flush_work(int *w){}
static void stop(struct usb_gadget *g){stops++;}
/* ACTUAL */
int main(void){
    unsigned int cases=0;
    struct device parent={0};struct ops ops={.udc_stop=stop};
    for(int absent=0;absent<=1;absent++)
    for(phase=0;phase<=6;phase++){
        memset(&gadget,0,sizeof(gadget));gadget.dev.parent=&parent;
        gadget.initial_vbus_absent=absent;gadget.ops=&ops;
        published=adds=stops=put_count=get_count=0;
        int ret=usb_add_gadget(&gadget);
        assert(ret==(phase==1?-ENOMEM:phase?-EIO:0));
        assert((published!=0)==(phase!=1 && phase!=2));
        if(!phase){
            /* UDC stop must preserve the most recent physical sample. */
            for(int vbus=0;vbus<=1;vbus++){
                allocated.vbus=vbus;allocated.started=true;
                usb_gadget_udc_stop_locked(&allocated);
                assert(!allocated.started && allocated.vbus==!!vbus);
            }
            assert(stops==2);
        }
        cases++;
    }
    printf("UDC actual-C publication/error/stop cases: %u passed (UBSan)\n",cases);
}
