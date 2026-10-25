#!/usr/bin/env python3
"""Run actual USB-role class functions against a pthread lifetime fixture.

Only set_role/get_role/unregister are extracted. Device/component/uevent
boundaries are modeled; role-switch mutexes and blocked callbacks use real
pthreads. The registered field is atomic in the fixture to avoid host C data
races while reproducing the kernel's old check-before-lock interleaving.
No kernel build, device access, or production source rewriting occurs.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import resource
import subprocess
import tempfile


PREFIX = r'''
#include <assert.h>
#include <errno.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdatomic.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define EXPORT_SYMBOL_GPL(name)
#define IS_ERR_OR_NULL(p) (!(p) || (uintptr_t)(p) >= (uintptr_t)-4095)
#define ERR_PTR(n) ((struct usb_role_switch *)(intptr_t)(n))
#define KOBJ_CHANGE 1
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define container_of(p, t, member) ((t *)((char *)(p) - offsetof(t, member)))
enum usb_role { USB_ROLE_NONE, USB_ROLE_HOST, USB_ROLE_DEVICE };
struct mutex { pthread_mutex_t native; };
struct device { int kobj; void *fwnode; };
struct usb_role_switch {
    struct device dev;
    struct mutex lock;
    enum usb_role role;
    atomic_bool registered;
    int (*set)(struct usb_role_switch *, enum usb_role);
    enum usb_role (*get)(struct usb_role_switch *);
};
static struct usb_role_switch sw;
static const int connector_ops;
static pthread_mutex_t control = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed = PTHREAD_COND_INITIALIZER;
enum caller_kind { MAIN, SETTER, GETTER, UNREGISTER };
static _Thread_local enum caller_kind caller;
static _Thread_local bool owns_switch_lock;
static bool pause_before_lock, queued_paused, release_queued;
static bool block_callback, callback_entered, release_callback;
static bool unregister_at_lock, unregister_at_cleanup;
static int set_error, set_calls, get_calls, uevents, components, removals;
static int active_callbacks, cleanup_while_active, late_callbacks;
static int sequence, callback_return_order, removal_order;
static enum usb_role callback_get_result = USB_ROLE_HOST;

static void signal_change(void) { assert(!pthread_cond_broadcast(&changed)); }
static void mutex_lock(struct mutex *m)
{
    assert(m == &sw.lock && !owns_switch_lock);
    assert(!pthread_mutex_lock(&control));
    if (pause_before_lock && (caller == SETTER || caller == GETTER)) {
        queued_paused = true;
        signal_change();
        while (!release_queued)
            assert(!pthread_cond_wait(&changed, &control));
    }
    if (caller == UNREGISTER) {
        unregister_at_lock = true;
        signal_change();
    }
    assert(!pthread_mutex_unlock(&control));
    assert(!pthread_mutex_lock(&m->native));
    owns_switch_lock = true;
}
static void mutex_unlock(struct mutex *m)
{
    assert(m == &sw.lock && owns_switch_lock);
    owns_switch_lock = false;
    assert(!pthread_mutex_unlock(&m->native));
}
static void *dev_fwnode(struct device *d) { return d->fwnode; }
static void cleanup_boundary(struct device *d)
{
    assert(d == &sw.dev && !atomic_load(&sw.registered));
    /* Component/device teardown may invoke arbitrary callbacks: no sw lock. */
    assert(!owns_switch_lock);
    assert(!pthread_mutex_lock(&control));
    cleanup_while_active += active_callbacks;
    unregister_at_cleanup = true;
    signal_change();
    assert(!pthread_mutex_unlock(&control));
}
static void component_del(struct device *d, const int *ops)
{
    assert(ops == &connector_ops);
    cleanup_boundary(d);
    components++;
}
static void device_unregister(struct device *d)
{
    cleanup_boundary(d);
    assert(!pthread_mutex_lock(&control));
    removals++;
    removal_order = ++sequence;
    signal_change();
    assert(!pthread_mutex_unlock(&control));
}
static int kobject_uevent(int *kobj, int event)
{
    assert(kobj == &sw.dev.kobj && event == KOBJ_CHANGE);
    assert(owns_switch_lock);
    uevents++;
    return 0;
}
static void enter_callback(void)
{
    assert(owns_switch_lock);
    assert(!pthread_mutex_lock(&control));
    if (removals)
        late_callbacks++;
    active_callbacks++;
    callback_entered = true;
    signal_change();
    while (block_callback && !release_callback)
        assert(!pthread_cond_wait(&changed, &control));
    active_callbacks--;
    callback_return_order = ++sequence;
    assert(!pthread_mutex_unlock(&control));
}
static int set_callback(struct usb_role_switch *s, enum usb_role role)
{
    assert(s == &sw && role == USB_ROLE_DEVICE);
    set_calls++;
    enter_callback();
    return set_error;
}
static enum usb_role get_callback(struct usb_role_switch *s)
{
    assert(s == &sw);
    get_calls++;
    enter_callback();
    return callback_get_result;
}
'''

SUFFIX = r'''
static void setup(void)
{
    memset(&sw, 0, sizeof(sw));
    assert(!pthread_mutex_init(&sw.lock.native, NULL));
    atomic_init(&sw.registered, true);
    sw.role = USB_ROLE_NONE;
    sw.set = set_callback;
    sw.get = get_callback;
}
struct call_result { bool getter; int value; };
static void *call_role(void *arg)
{
    struct call_result *r = arg;
    caller = r->getter ? GETTER : SETTER;
    r->value = r->getter ? (int)usb_role_switch_get_role(&sw) :
        usb_role_switch_set_role(&sw, USB_ROLE_DEVICE);
    return NULL;
}
static void *call_unregister(void *arg)
{
    (void)arg;
    caller = UNREGISTER;
    usb_role_switch_unregister(&sw);
    return NULL;
}
static void queued_caller(bool getter, bool cached)
{
    pthread_t thread;
    struct call_result result = { .getter = getter, .value = 9191 };
    pause_before_lock = true;
    sw.dev.fwnode = &sw;
    sw.role = USB_ROLE_DEVICE;
    if (cached)
        sw.get = NULL;
    assert(!pthread_create(&thread, NULL, call_role, &result));
    assert(!pthread_mutex_lock(&control));
    while (!queued_paused)
        assert(!pthread_cond_wait(&changed, &control));
    assert(!pthread_mutex_unlock(&control));
    /* Old source has passed registered=true; it is paused before locking. */
    usb_role_switch_unregister(&sw);
    assert(!pthread_mutex_lock(&control));
    release_queued = true;
    signal_change();
    assert(!pthread_mutex_unlock(&control));
    assert(!pthread_join(thread, NULL));
    if (late_callbacks || result.value != (getter ? USB_ROLE_NONE : -EOPNOTSUPP))
        fprintf(stderr, "queued %s entered after unregister: callbacks=%d result=%d\n",
                getter ? "getter" : "setter", late_callbacks, result.value);
    assert(!late_callbacks && !set_calls && !get_calls && !uevents);
    assert(result.value == (getter ? USB_ROLE_NONE : -EOPNOTSUPP));
    assert(components == 1 && removals == 1);
}
static void active_callback(bool getter, bool failure)
{
    pthread_t callback_thread, unregister_thread;
    struct call_result result = { .getter = getter, .value = 9191 };
    block_callback = true;
    sw.dev.fwnode = &sw;
    set_error = failure ? -EIO : 0;
    assert(!pthread_create(&callback_thread, NULL, call_role, &result));
    assert(!pthread_mutex_lock(&control));
    while (!callback_entered)
        assert(!pthread_cond_wait(&changed, &control));
    assert(!pthread_mutex_unlock(&control));
    assert(!pthread_create(&unregister_thread, NULL, call_unregister, NULL));
    assert(!pthread_mutex_lock(&control));
    /* No timing sleep: fixed source reaches lock; old source reaches cleanup. */
    while (!unregister_at_lock && !unregister_at_cleanup)
        assert(!pthread_cond_wait(&changed, &control));
    release_callback = true;
    signal_change();
    assert(!pthread_mutex_unlock(&control));
    assert(!pthread_join(callback_thread, NULL));
    assert(!pthread_join(unregister_thread, NULL));
    if (cleanup_while_active)
        fprintf(stderr, "unregister reached teardown with %d active callback observations\n",
                cleanup_while_active);
    assert(!cleanup_while_active && !active_callbacks && !late_callbacks);
    assert(callback_return_order < removal_order);
    assert(result.value == (getter ? USB_ROLE_HOST : set_error));
    assert(components == 1 && removals == 1 && !atomic_load(&sw.registered));
}
int main(int argc, char **argv)
{
    assert(argc == 2);
    setup();
    const char *name = argv[1];
    if (!strcmp(name, "null")) {
        assert(!usb_role_switch_set_role(NULL, USB_ROLE_DEVICE));
        assert(usb_role_switch_get_role(NULL) == USB_ROLE_NONE);
        usb_role_switch_unregister(NULL);
        assert(!set_calls && !get_calls && !removals);
    } else if (!strcmp(name, "error-pointer")) {
        assert(!usb_role_switch_set_role(ERR_PTR(-ENODEV), USB_ROLE_DEVICE));
        assert(usb_role_switch_get_role(ERR_PTR(-ENODEV)) == USB_ROLE_NONE);
        usb_role_switch_unregister(ERR_PTR(-ENODEV));
        assert(!set_calls && !get_calls && !removals);
    } else if (!strcmp(name, "set-success")) {
        assert(!usb_role_switch_set_role(&sw, USB_ROLE_DEVICE));
        assert(sw.role == USB_ROLE_DEVICE && set_calls == 1 && uevents == 1);
    } else if (!strcmp(name, "set-failure")) {
        set_error = -EIO;
        assert(usb_role_switch_set_role(&sw, USB_ROLE_DEVICE) == -EIO);
        assert(sw.role == USB_ROLE_NONE && set_calls == 1 && !uevents);
    } else if (!strcmp(name, "get-callback")) {
        assert(usb_role_switch_get_role(&sw) == USB_ROLE_HOST);
        assert(get_calls == 1 && !set_calls && !uevents);
    } else if (!strcmp(name, "get-cached")) {
        sw.get = NULL; sw.role = USB_ROLE_DEVICE;
        assert(usb_role_switch_get_role(&sw) == USB_ROLE_DEVICE);
        assert(!get_calls && !set_calls && !uevents);
    } else if (!strcmp(name, "unregister-no-fwnode") ||
               !strcmp(name, "unregister-fwnode")) {
        sw.dev.fwnode = !strcmp(name, "unregister-fwnode") ? &sw : NULL;
        usb_role_switch_unregister(&sw);
        assert(components == !!sw.dev.fwnode && removals == 1);
        assert(usb_role_switch_set_role(&sw, USB_ROLE_DEVICE) == -EOPNOTSUPP);
        assert(usb_role_switch_get_role(&sw) == USB_ROLE_NONE);
        assert(!get_calls && !set_calls && !uevents);
    } else if (!strcmp(name, "queued-set")) {
        queued_caller(false, false);
    } else if (!strcmp(name, "queued-get")) {
        queued_caller(true, false);
    } else if (!strcmp(name, "queued-get-cached")) {
        queued_caller(true, true);
    } else if (!strcmp(name, "active-set")) {
        active_callback(false, false);
    } else if (!strcmp(name, "active-set-failure")) {
        active_callback(false, true);
    } else if (!strcmp(name, "active-get")) {
        active_callback(true, false);
    } else {
        assert(!"unknown case");
    }
    assert(!owns_switch_lock);
    assert(!pthread_mutex_destroy(&sw.lock.native));
    printf("PASS %s\n", name);
    return 0;
}
'''

CASES = [
    'null', 'error-pointer', 'set-success', 'set-failure', 'get-callback',
    'get-cached', 'unregister-no-fwnode', 'unregister-fwnode', 'queued-set',
    'queued-get', 'queued-get-cached', 'active-set', 'active-set-failure',
    'active-get',
]
FUNCTIONS = ['usb_role_switch_set_role', 'usb_role_switch_get_role',
             'usb_role_switch_unregister']


def function(source, name):
    match = re.search(r'^(?:static )?[^;\n]*\b' + name +
                      r'\([^;]*?\)\n\{', source, re.M)
    if not match:
        raise SystemExit(f'missing actual function: {name}')
    end = source.index('{', match.start()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[match.start():end]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(root, output):
    source_path = root / 'drivers/usb/roles/class.c'
    source = source_path.read_text()
    functions = {name: function(source, name) for name in FUNCTIONS}
    generated = PREFIX + '\n\n'.join(functions.values()) + SUFFIX
    c = output / 'actual.c'
    binary = output / 'actual'
    c.write_text(generated)
    command = [os.environ.get('CC', 'cc'), '-std=gnu11', '-Wall', '-Wextra',
               '-Werror', '-pthread', '-fsanitize=undefined',
               '-fno-sanitize-recover=all', str(c), '-o', str(binary)]
    built = subprocess.run(command, text=True, capture_output=True, timeout=60)
    (output / 'compile.log').write_text(built.stdout + built.stderr)
    if built.returncode:
        raise SystemExit(built.stdout + built.stderr)
    rows = []
    for name in CASES:
        try:
            result = subprocess.run([str(binary), name], text=True,
                                    capture_output=True, timeout=10)
            text = result.stdout + result.stderr
            code = result.returncode
        except subprocess.TimeoutExpired as error:
            text = 'TIMEOUT: callback/drain failed to complete\n'
            text += (error.stdout or b'').decode() if isinstance(error.stdout, bytes) else (error.stdout or '')
            text += (error.stderr or b'').decode() if isinstance(error.stderr, bytes) else (error.stderr or '')
            code = 124
        log = output / (name + '.log')
        log.write_text(text)
        rows.append({'case': name, 'exit': code, 'passed': code == 0,
                     'log_sha256': digest(log.read_bytes())})
        print(('PASS' if code == 0 else 'FAIL') + ' ' + name, flush=True)
        if code:
            print(text.rstrip(), flush=True)
    passed = sum(row['passed'] for row in rows)
    report = {
        'source_path': str(source_path),
        'class_sha256': digest(source_path.read_bytes()),
        'test_sha256': digest(Path(__file__).read_bytes()),
        'actual_c_sha256': digest(c.read_bytes()),
        'binary_sha256': digest(binary.read_bytes()),
        'function_sha256': {n: digest(f.encode()) for n, f in functions.items()},
        'compile_command': command, 'compile_exit': built.returncode,
        'compiler': subprocess.check_output([command[0], '--version'], text=True).splitlines()[0],
        'passed': passed, 'total': len(rows), 'cases': rows,
        'device_actions': False, 'native_kernel_build': False,
        'limits': ['Actual three class.c functions; modeled device/component/uevent boundaries.',
                   'Real pthread mutex and callbacks; deterministic scheduling hooks at mutex entry.',
                   'Fixture registered is atomic to avoid host data-race UB; no KCSAN or full kernel scheduler/refcount proof.',
                   'Device memory stays allocated after modeled unregister, as callers still own a role-switch reference.'],
    }
    (output / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    print(f'USB role lifetime: {passed}/{len(rows)} passed')
    return 0 if passed == len(rows) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kernel', type=Path)
    parser.add_argument('--output-dir', type=Path,
                        help='Preserve generated C, binary and logs in a NEW directory')
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=False)
        return run(args.kernel.resolve(), args.output_dir.resolve())
    with tempfile.TemporaryDirectory(prefix='shiba-usb-role-lifetime-') as tmp:
        return run(args.kernel.resolve(), Path(tmp))


if __name__ == '__main__':
    raise SystemExit(main())
