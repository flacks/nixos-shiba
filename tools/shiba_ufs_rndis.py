"""One temporary host network lease for a frozen, approved UFS boot phase.

This module does nothing on import. The controller must bind approval, UART
capture offset/boot nonce, finite phase intent and the boot's absolute deadline
before entering it. A successful SSH response is not target worker retirement.
"""
from pathlib import Path
import hashlib
import ipaddress
import json
import math
import os
import stat
import time

from shiba_ufs_backup import run, save, sync_directory
from shiba_ufs_filesystem_host import _require, _sha, _integer, _write_all, sealed_asset
from shiba_ufs_observe import PROFILES
from shiba_watchdog_host import find_interface, uart_host_key, ssh_command

HOST = '172.16.88.1'
TARGET = '172.16.88.2'
CIDR = HOST+'/30'
NETWORK = ipaddress.ip_network('172.16.88.0/30')
INITIAL_DISCOVERY_SECONDS = 30


class RNDISLease:
    def __init__(self, artifacts, role, boot_nonce, uart, deadline, *, runner=run,
                 identify=find_interface, clock=time.monotonic, sleep=time.sleep):
        _require(type(role) is str and role in PROFILES and _sha(boot_nonce), 'Invalid network boot identity')
        _require(type(uart) is bytes and len(uart) <= 32*1024*1024, 'Invalid UART identity slice')
        profile = PROFILES[role]
        self.key = uart_host_key(uart,release=profile['release'],trial=profile['trial'],variant=profile['trial'])
        _require(self.key is not None, 'No complete UART-pinned SSH key')
        _require(type(deadline) in (int,float) and math.isfinite(deadline) and
                 0 < deadline-clock() <= 850, 'Invalid network deadline')
        self.artifacts = Path(artifacts)
        self.role = role
        self.nonce = boot_nonce
        self.alias = 'shiba-ufs-'+role+'-'+boot_nonce
        self.known = (self.alias+' '+self.key+'\n').encode('ascii')
        self.known_sha = hashlib.sha256(self.known).hexdigest()
        self.serial = profile['serial']
        self.deadline = deadline
        self.runner, self.identify, self.clock = runner, identify, clock
        self.sleep = sleep
        self.events, self.cleanup_errors = [], []
        self.responses = []  # Retain nonzero/late replies for private packet diagnostics.
        self.interface = self.identity = None
        self.added = self.raised = self.entered = self.closed = False

    def _bind(self, selected):
        _require(selected is not None, 'No identified Shiba RNDIS interface')
        identity = (
            int((selected / 'ifindex').read_text()),
            str((selected / 'device').resolve(strict=True)),
        )
        _integer(identity[0], 1, 2 ** 31 - 1)
        if self.identity is None:
            self.identity = identity
        _require(identity == self.identity, 'RNDIS index/device identity changed')
        self.interface = selected

    def _same(self):
        # Once pinned, absence or replacement is an immediate failure.
        self._bind(self.identify(serial=self.serial))

    def _wait_for_initial_interface(self):
        # A UART host key can precede USB enumeration on the host.
        deadline = min(self.deadline, self.clock() + INITIAL_DISCOVERY_SECONDS)
        while True:
            _require(self.clock() < deadline, 'Initial RNDIS discovery deadline expired')
            selected = self.identify(serial=self.serial)
            now = self.clock()
            _require(now < deadline, 'Initial RNDIS discovery deadline expired')
            if selected is not None:
                return selected
            self.sleep(min(0.1, deadline - now))

    def _call(self, argv, timeout=10, *, cleanup=False, stdin=None):
        remaining = timeout if cleanup else min(timeout,self.deadline-self.clock())
        _require(remaining > 0, 'Network traffic deadline expired')
        try:
            response = self.runner(argv,timeout=remaining,stdin=stdin)
        except BaseException as error:
            self.events.append({'argv':list(argv),'error':type(error).__name__,'cleanup':cleanup})
            raise
        self.responses.append(response)
        self.events.append({'argv':list(argv),'exit':response.returncode,'cleanup':cleanup,
                            'response_index':len(self.responses)-1})
        _require(cleanup or self.clock() < self.deadline, 'Network traffic deadline expired during command')
        _require(type(response.returncode) is int and response.returncode == 0, 'Network/SSH command failed')
        return response

    def _ip(self, arguments, *, mutate=False, cleanup=False):
        self._same()
        argv = ['sudo','-n','ip'] if mutate else ['ip']
        argv += [self.interface.name if argument == '@DEV@' else argument for argument in arguments]
        response = self._call(argv,cleanup=cleanup)
        self._same()
        return response

    def _json(self, arguments, *, cleanup=False):
        response = self._ip(arguments,cleanup=cleanup)
        _require(type(response.stdout) is bytes and len(response.stdout) <= 1024*1024, 'Oversized ip observation')
        value = json.loads(response.stdout)
        _require(type(value) is list, 'Malformed ip observation')
        return value

    def _state(self, *, cleanup=False):
        states = self._json(['-j','address','show','dev','@DEV@'],cleanup=cleanup)
        _require(len(states) == 1 and type(states[0]) is dict and
                 states[0].get('ifindex') == self.identity[0] and
                 type(states[0].get('flags')) is list and type(states[0].get('addr_info')) is list,
                 'Interface address identity changed')
        return states[0]

    def _route(self):
        state = self._state()
        addresses = [item for item in state['addr_info'] if item.get('family') == 'inet']
        _require(len(addresses) == 1 and addresses[0].get('local') == HOST and
                 addresses[0].get('prefixlen') == 30 and 'UP' in state['flags'],
                 'Temporary host address/link changed')
        routes = self._json(['-j','route','get',TARGET,'from',HOST])
        _require(len(routes) == 1 and type(routes[0]) is dict and
                 routes[0].get('dev') == self.interface.name and 'gateway' not in routes[0] and
                 routes[0].get('from',routes[0].get('prefsrc',routes[0].get('src'))) == HOST,
                 'SSH route does not select the identified direct USB interface')

    def _key_ok(self):
        # Check the private file OpenSSH will read; do not assume its startup
        # preserves inherited descriptors like the fastboot/Python boundary.
        with sealed_asset(self.artifacts/'ssh-known_hosts',len(self.known),self.known_sha):
            pass

    def __enter__(self):
        info = self.artifacts.lstat()
        _require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and
                 stat.S_IMODE(info.st_mode) == 0o700, 'Network artifact directory is not private')
        save(self.artifacts/'host-network-attempt.json',{'role':self.role,'boot_nonce':self.nonce,
             'host_key_sha256':hashlib.sha256(self.key.encode('ascii')).hexdigest()})
        try:
            fd = os.open(self.artifacts/'ssh-known_hosts',os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
            try:
                _write_all(fd,self.known)
                os.fchmod(fd,0o400)
                os.fsync(fd)
            finally:
                os.close(fd)
            sync_directory(self.artifacts)
            self._bind(self._wait_for_initial_interface())
            before = self._state()
            _require(not any(item.get('family') == 'inet' for item in before['addr_info']),
                     'Unexpected pre-existing IPv4 on USB interface')
            all_interfaces = self._json(['-j','address','show'])
            for interface in all_interfaces:
                for address in interface['addr_info']:
                    if address.get('family') == 'inet':
                        _require(ipaddress.ip_address(address['local']) not in NETWORK,
                                 'Host already owns an address in the Shiba subnet')
            if 'UP' not in before['flags']:
                self.raised = True  # An attempted command can apply before failure.
                self._ip(['link','set','dev','@DEV@','up'],mutate=True)
            self.added = True
            self._ip(['address','add',CIDR,'dev','@DEV@'],mutate=True)
            self._route()
            self._key_ok()
            self.entered = True
            return self
        except BaseException:
            self.close()
            raise

    def ssh(self, command, *, timeout=12, stdin=None, tty=False, before_submit=None):
        _require(self.entered and not self.closed, 'Network lease is not active')
        _require(type(command) is str and 0 < len(command) <= 65536 and '\0' not in command,
                 'Invalid fixed SSH command')
        _require(type(tty) is bool and not (tty and stdin is not None), 'PTY cannot carry upload input')
        _require(before_submit is None or callable(before_submit),'Invalid final SSH admission guard')
        self._route()
        self._key_ok()
        reader = writer = None
        try:
            if tty:
                reader,writer = os.pipe()
                stdin = reader
            # Route/key preflight can itself consume the caller's reserve.
            # Recheck immediately before the command runner receives stdin.
            if before_submit is not None:before_submit()
            response = self._call(ssh_command(self.artifacts,command,tty=tty,alias=self.alias),
                                  timeout=timeout,stdin=stdin)
            self._route()
            self._key_ok()
            return response
        finally:
            if reader is not None:
                os.close(reader)
                os.close(writer)

    def close(self):
        if self.closed:
            return
        self.closed = True
        # Cleanup has its own short command budgets, even after traffic expired.
        # It never selects a replacement interface after index/device change.
        if self.added:
            try:
                state = self._state(cleanup=True)
                if any(item.get('family') == 'inet' and item.get('local') == HOST and
                       item.get('prefixlen') == 30 for item in state['addr_info']):
                    self._ip(['address','del',CIDR,'dev','@DEV@'],mutate=True,cleanup=True)
                state = self._state(cleanup=True)
                _require(not any(item.get('family') == 'inet' and item.get('local') == HOST and
                                 item.get('prefixlen') == 30 for item in state['addr_info']),
                         'Temporary address remains after cleanup')
            except Exception as error:
                self.cleanup_errors.append('address:'+type(error).__name__)
        if self.raised:
            try:
                if 'UP' in self._state(cleanup=True)['flags']:
                    self._ip(['link','set','dev','@DEV@','down'],mutate=True,cleanup=True)
                _require('UP' not in self._state(cleanup=True)['flags'], 'Raised interface remains up')
            except Exception as error:
                self.cleanup_errors.append('link:'+type(error).__name__)

    def __exit__(self, kind, value, trace):
        self.close()
        if kind is None:
            _require(not self.cleanup_errors, 'Temporary network cleanup was not verified')
