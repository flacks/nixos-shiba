#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Read the five WLAN pins on the inherited Shiba device tree. Never claim a GPIO.
set -eu

fail() {
    printf 'WLAN PCIe check failed at %s\n' "$1" >&2
    exit 1
}

expected=
case "$#:$*" in
    0:) baseline=no ;;
    1:--baseline) baseline=yes ;;
    '2:--expect powered-source'|'2:--expect powered-reset'|'2:--expect powered-cal'|\
    '2:--expect powered-sequence'|'2:--expect retain'|'2:--expect release'|'2:--expect mode'|\
    '2:--expect linkdown'|'2:--expect pending'|'2:--expect qch'|'2:--expect mnak'|\
    '2:--expect root-port'|'2:--expect port-cal'|'2:--expect port-timing'|'2:--expect link-state'|'2:--expect bridge'|'2:--expect atu-stage'|'2:--expect atu-toggle'|'2:--expect bridge-mem'|'2:--expect bridge-size'|'2:--expect bridge-serr'|'2:--expect bridge-rrs'|'2:--expect bridge-intx'|'2:--expect root-setup'|'2:--expect root-scan'|\
    '2:--expect train'|'2:--expect train-timeout'|'2:--expect route'|'2:--expect windows'|'2:--expect id'|'2:--expect header'|'2:--expect inventory'|'2:--expect caps'|'2:--expect rom'|'2:--expect rom-size'|'2:--expect extcfg'|'2:--expect pcie-ctl'|'2:--expect rcb'|'2:--expect ep-intx'|'2:--expect retrain'|'2:--expect common-clock'|'2:--expect pci-ext'|'2:--expect pci-vc'|'2:--expect pci-read'|'2:--expect ep-scan'|'2:--expect live-scan'|'2:--expect claim'|'2:--expect match'|'2:--expect owned-layout'|'2:--expect owned-decode'|'2:--expect owned-chipid'|'2:--expect live-config'|'2:--expect pme'|'2:--expect l1ss'|'2:--expect extcaps'|'2:--expect selector'|'2:--expect page'|'2:--expect chipid'|'2:--expect erom'|'2:--expect oobr'|'2:--expect oobr-cores'|'2:--expect coreinfo'|'2:--expect erom1'|'2:--expect erom2'|'2:--expect erom2-cores'|'2:--expect bars'|'2:--expect assign'|'2:--expect layout'|'2:--expect decode')
        baseline=no
        expected=$2 ;;
    *) fail 'usage: shiba-wlan-pcie.sh [--baseline | --expect {powered-source,powered-reset,powered-cal,powered-sequence,retain,release,mode,linkdown,pending,qch,mnak,root-port,port-cal,port-timing,link-state,bridge,atu-stage,atu-toggle,bridge-mem,bridge-size,bridge-serr,bridge-rrs,bridge-intx,root-setup,root-scan,train,train-timeout,route,windows,id,header,inventory,caps,rom,rom-size,extcfg,pcie-ctl,rcb,ep-intx,retrain,common-clock,pci-ext,pci-vc,pci-read,ep-scan,live-scan,claim,match,owned-layout,owned-decode,owned-chipid,live-config,pme,l1ss,extcaps,selector,page,chipid,erom,oobr,oobr-cores,coreinfo,erom1,erom2,erom2-cores,bars,assign,layout,decode}]' ;;
esac

# Verify the packed path independently of the final status. A timeout
# remains distinguishable from a successful link even after clean rollback.
training_records() {
    awk '
        # Low address bits must be a run of ones from bit 31 down,
        # with the original flags. Upper words can implement fewer bits.
        function sized(    words,i,low,high) {
            if (chain != "/fe035801/008a6805/0038ac09/00020010" ||
                $0 !~ /^CFG0 masks=[0-9a-f\/]+ reads=37 writes=12 restored=6$/ ||
                split(substr($2,7),words,"/") != 6) return 0
            for (i = 1; i < 6; i += 2) {
                low = substr(words[i],1,7)
                high = words[i+1]
                if (length(words[i]) != 8 || substr(words[i],8) != (i == 5 ? "c" : "4") ||
                    low == "0000000" || low !~ /^f*[8ce]?0*$/ ||
                    length(high) != 8 || high == "00000000" || high !~ /^0*[137]?f*$/) return 0
            }
            return 1
        }
        function offset_value(s,    i,v) {
            for (i = 1; i <= 3; i++)
                v = 16 * v + index("0123456789abcdef",substr(s,i,1)) - 1
            return v
        }
        function result(    polls,last,n,path,stop,i,state,prev) {
            if (NF != 8 || $2 !~ /^result=(L0|timeout)$/ || $3 !~ /^polls=[1-9][0-9]*$/ ||
                $4 !~ /^last=[0-3][0-9a-f]$/ || $5 !~ /^changes=[1-9][0-9]*$/ ||
                $6 !~ /^path=[0-9a-f]+$/ || $7 !~ /^stop=[1-9][0-9]*$/ ||
                $8 !~ /^parked=0[05]$/) return "invalid"
            polls = substr($3,7) + 0
            last = substr($4,6)
            n = substr($5,9) + 0
            path = substr($6,6)
            stop = substr($7,6) + 0
            parked = substr($8,8)
            if (parked == "05" && (last != "11" || stop != 100)) return "invalid"
            if (polls > 4800 || n > polls || length(path) != 32 || stop < 2 || stop > 100 ||
                (last == "11") != ($2 == "result=L0")) return "invalid"
            for (i = 1; i <= 16; i++) {
                state = substr(path,2*i-1,2)
                if (i > n && state != "00") return "invalid"
                if (i <= n && (state !~ /^[0-3]/ || state == prev ||
                    (state == "11" && i != n) || (i == n && state != last))) return "invalid"
                prev = state
            }
            return last == "11" ? "train-l0" : "train-timeout"
        }
        function l1_word(w) {
            return length(w) == 8 && w ~ /^[0-9a-f]+$/ && w != "ffffffff"
        }
        /^cfg-(l1ss|extcaps)$/ {print "invalid"; next}
        dbi_left {
            word = substr($4,6)
            id = substr(word,5)
            version = substr(word,4,1)
            if ($0 != "DBI ext offset=" dbi_pos " word=" word ||
                !l1_word(word) || word == "a5a5144d" || id == "0000" || id == "ffff" ||
                version == "0" || (dbi_pos == "100" && word != "14820001")) {
                print "invalid"; exit
            }
            gap = (id == "0003" ? 12 : 4)
            if (id == "001e") {
                if (root_l1 || version !~ /^[12]$/ || offset_value(dbi_pos) > 1776) {
                    print "invalid"; exit
                }
                root_l1 = dbi_pos
                gap = 16
            }
            link = substr(word,1,3)
            if (--dbi_left) {
                if (link !~ /^[1-6][0-9a-f][048c]$/ ||
                    offset_value(link) < offset_value(dbi_pos) + gap) {
                    print "invalid"; exit
                }
                dbi_pos = link
            } else if (link == "000") l1_stage = 1
            else {print "invalid"; exit}
            next
        }
        l1_stage {
            target = (l1_stage == 1 ? "root offset=" root_l1 : "ep offset=240")
            cap = substr($4,5)
            ctl1 = substr($5,6)
            ctl2 = substr($6,6)
            exact = ($0 == "L1SS " target " cap=" cap " ctl1=" ctl1 " ctl2=" ctl2 " passes=2" &&
                     l1_word(cap) && l1_word(ctl1) && l1_word(ctl2))
            if (l1_stage == 1 && !root_l1) exact = ($0 == "L1SS root absent")
            if (!exact) {print "invalid"; exit}
            if (l1_stage == 2) {
                print "cfg-l1ss"
                l1_stage = 0
            } else l1_stage++
            next
        }
        /^DBI extcaps / {
            dbi_left = substr($3,7) + 0
            if (ep_list != "/13c10001/15010003/16010004/1b010002/22010018/24010015/3001001e/00010019" ||
                $3 !~ /^count=([2-9]|1[0-6])$/ ||
                $0 != "DBI extcaps count=" dbi_left " passes=2 reads=" (2*dbi_left) " writes=0 cmd=0") {
                print "invalid"; exit
            }
            dbi_pos = "100"
            root_l1 = ""
            next
        }
        ext_left {
            word = substr($4,6)
            if ($0 != "CFG0 ext offset=" ext_pos " word=" word ||
                length(word) != 8 || word !~ /^[0-9a-f]+$/ ||
                (ext_pos == "100" && word != "13c10001") ||
                word == "00000000" || word == "444414e4" || substr(word,5) == "ffff") {
                print "invalid"; exit
            }
            link = substr(word,1,3)
            ep_list = ep_list "/" word
            gap = (substr(word,5) == "0003" ? 12 : 4)
            if (--ext_left) {
                if (link !~ /[048c]$/ || offset_value(link) < offset_value(ext_pos) + gap) {
                    print "invalid"; exit
                }
                ext_pos = link
            } else print (link == "000" ? "cfg-extcaps" : "invalid")
            next
        }
        /^PERST levels=0\/1\/1\/0 ltssm=0\/1\/0 checks=36 delay_us=15000-17000$/ {
            training = 1
            print "train-pulse"
            next
        }
        training && /^ELBI / {
            state = ++pairs <= 7 ? "00" : parked
            if ($0 !~ (" samples=2 02e8=0 02c8=" state "$")) {print "invalid"; next}
        }
        /^Route link=/ { matched_link = ($0 == "Route link=30110000 buses=00000000 samples=2 wait_ms=100") }
        /^Route ATU0 / {
            matched_atu = ($0 == "Route ATU0 ctrl=00000000/00000000 base=00000000/00000000 limit=00000fff target=00000000/00000000")
        }
        /^CFG0 / && !(matched_link && matched_atu) {print "invalid"; next}
        # A capability report contains two passes of the reset inventory
        # followed by one record per matching pair of capability reads.
        need_bars {
            if ($0 != "CFG0 bars=00000004/00000000/00000004/00000000/0000000c/00000000 subsys=439814e4 cap=00000048") {
                print "invalid"; exit
            }
            need_bars = 0
            pos = "48"
            next
        }
        remaining {
            if (pos !~ /^[4-9a-f][048c]$/ || seen[pos]++ ||
                $0 !~ /^CFG0 cap offset=[0-9a-f][0-9a-f] word=[0-9a-f]+$/ ||
                $3 != "offset=" pos || length($4) != 13 || $4 ~ /(ff|00)$/) {
                print "invalid"; exit
            }
            chain = chain "/" substr($4, 6)
            pos = substr($4, 10, 2)
            if (!--remaining) print (pos == "00" ? "cfg-caps" : "invalid")
            next
        }
        /^CFG0 01:00\.0 id=444414e4 cmdstat=00100000 classrev=02800003 misc=00000000 passes=2 reads=(2[68]|3[02468]|4[02468]) restored=1$/ {
            remaining = (substr($8, 7) - 24) / 2
            need_bars = 1
            next
        }
        /^CFG0 rom / {
            known = (chain == "/fe035801/008a6805/0038ac09/00020010")
            exact = ($0 == "CFG0 rom " $3 " " $4 " passes=2 reads=7 writes=0 cmd=0" &&
                     length($3) == 11 && length($4) == 11 &&
                     $3 ~ /^30=[0-9a-f]+[08]00$/ && $4 ~ /^3c=[0-9a-f]+0[0-4][0-9a-f][0-9a-f]$/)
            rom_ready = ($0 == "CFG0 rom 30=00000000 3c=00000100 passes=2 reads=7 writes=0 cmd=0")
            print (known && exact ? "cfg-rom" : "invalid")
            next
        }
        /^CFG0 rom-size / {
            mask = substr($4, 6)
            exact = ($0 == "CFG0 rom-size 30=00000000 mask=" mask " restored=00000000 reads=8 writes=2 cmd=0" &&
                     length(mask) == 8 && mask ~ /^f*[8ce]?0*$/ && mask ~ /[08]00$/)
            print (rom_ready && exact ? "cfg-rom-size" : "invalid")
            next
        }
        /^CFG0 pcie-ctl / {
            known = (chain == "/fe035801/008a6805/0038ac09/00020010")
            exact = ($0 == "CFG0 pcie-ctl 06=0010 3d=01 3c=00 passes=2 reads=27 writes=0 cmd=0")
            print (known && exact ? "cfg-width" : "invalid")
            next
        }
        /^CFG0 pcie / {
            exact = ($0 ~ /^CFG0 pcie b0=[0-9a-f]+ b4=[0-9a-f]+ b8=[0-9a-f]+ bc=[0-9a-f]+ d0=[0-9a-f]+ d4=[0-9a-f]+$/)
            for (i=3; i<=8; i++) {
                value = substr($i, 4)
                if (length(value) != (i%2 ? 8 : 4) || value ~ /^f+$/) exact = 0
            }
            profile_ready = ($0 == "CFG0 pcie b0=10008f82 b4=2c10 b8=0046f813 bc=0000 d0=0009081f d4=0000")
            print (exact ? "cfg-pcie-ctl" : "invalid")
            next
        }
        /^cfg-retrain$/ {print "invalid"; next}
        /^CFG0 retrain / {
            exact = ($0 ~ /^CFG0 retrain request=0060 polls=[1-9][0-9]* lt=[01] lbms=[01] link=(3011|7011|7013)0000 width=16 writes=5 restored=1 cmd=0$/)
            count = substr($4, 7) + 0
            trained = ($5 == "lt=1")
            changed = ($6 == "lbms=1")
            exact = (exact && count <= 4800 && (trained || changed) && (!trained || count >= 2) &&
                     (changed ? ($7 == "link=70110000" || $7 == "link=70130000") : $7 == "link=30110000"))
            print (profile_ready && exact ? "cfg-retrain" : "invalid")
            next
        }
        /^cfg-common-clock$/ {print "invalid"; next}
        /^CFG0 clock / {
            exact = ($0 == "CFG0 clock bc=0000/0040/0040/0000/0000 80=0000/0000/0040/0040/0000 width=16 writes=4 retrain=0 cmd=0")
            print (profile_ready && exact ? "cfg-common-clock" : "invalid")
            next
        }
        /^cfg-ep-intx$/ {print "invalid"; next}
        /^CFG0 INTx / {
            exact = ($0 == "CFG0 INTx 04=0000/0400/0000 06=0010 width=16 reads=13 writes=2 root=0 restored=1")
            print (profile_ready && exact ? "cfg-ep-intx" : "invalid")
            next
        }
        /^cfg-rcb$/ {print "invalid"; next}
        /^CFG0 RCB / {
            link = substr($3, 4, 8)
            exact = ($0 == "CFG0 RCB bc=" link "/" link " width=16 writes=1 repeat=59 cmd=0" &&
                     link ~ /^[0-9a-f][04]110000$/)
            print (profile_ready && exact ? "cfg-rcb" : "invalid")
            next
        }
        /^DBI size / {
            exact = ($0 ~ /^DBI size 10=[0-9a-f]+ 14=[0-9a-f]+ 38=[0-9a-f]+ 1c=(0000|e0f0) 28=[0-9a-f]+ pairs=5 restored=5 cmd=0$/)
            lo = substr($3,4)
            hi = substr($4,4)
            rom = substr($5,4)
            pref = substr($7,4)
            if (length(lo) != 8 || lo !~ /^f*[8ce]?0*4$/ ||
                length(hi) != 8 || hi !~ /^0*[137]?f*$/ ||
                length(rom) != 8 || rom !~ /^f*[8ce]?0*$/ || rom !~ /[08]00$/ ||
                length(pref) != 8 || pref !~ /^0*[137]?f*$/) exact = 0
            print (exact ? "bridge-size" : "invalid")
            next
        }
        /^bridge-size$/ {print "invalid"; next}
        /^DBI SERR / {
            exact = ($0 == "DBI SERR 3e=0000/0002/0000 3c=000201ff width=16 writes=2 cmd=0")
            print (exact ? "bridge-serr" : "invalid")
            next
        }
        /^bridge-serr$/ {print "invalid"; next}
        /^DBI RRS / {
            exact = ($0 == "DBI RRS 8c=0000/0010/0000 8e=0001 width=16 writes=2 cmd=0")
            print (exact ? "bridge-rrs" : "invalid")
            next
        }
        /^bridge-rrs$/ {print "invalid"; next}
        /^DBI INTx / {
            exact = ($0 == "DBI INTx 04=0000/0400/0000 06=0010 width=16 writes=2 cmd=0")
            print (exact ? "bridge-intx" : "invalid")
            next
        }
        /^bridge-intx$/ {print "invalid"; next}
        /^DBI root setup / {
            exact = ($0 == "DBI root setup rrs=0010 intx=0400 sizes=5 serr=0002 pmcsr=0008 pm_writes=0 writes=14 undo=2 cmd=0")
            print (exact ? "root-setup" : "invalid")
            next
        }
        /^root-setup$/ {print "invalid"; next}
        /^Root scan / {
            exact = ($0 == "Root scan id=a5a5144d class=06040001 cfg=256 reads=103 setup=15 stop=1 hw_writes=0 removed=1")
            print (exact ? "root-scan" : "invalid")
            next
        }
        /^root-scan$/ {print "invalid"; next}
        /^Live scan .*hw_writes=32 / {
            exact = ($0 == "Live scan id=444414e4 class=02800003 cfg=256 reads=125/102 setup=15/18 stop=ep/root buses=1/0 hw_writes=32 removed=1")
            print (exact ? "config-scan" : "invalid")
            next
        }
        /^PCI live config / {
            exact = ($0 == "PCI live config root=14 ep=18 pmcsr=0008/4108/4008/4108 w1c=0 undo=3 restored=1")
            print (exact ? "live-config" : "invalid")
            next
        }
        /^(config-scan|live-config)$/ {print "invalid"; next}
        /^(EP|Live) scan / {
            exact = ($0 == $1 " scan id=444414e4 class=02800003 cfg=256 reads=125/102 setup=15/18 stop=ep/root buses=1/0 hw_writes=0 removed=1")
            print (exact ? ($1 == "Live" ? "live-scan" : "ep-scan") : "invalid")
            next
        }
        /^(ep|live)-scan$/ {print "invalid"; next}
        /^PCI claim / {
            exact = ($0 == "PCI claim window=60000000-605fffff bars=60400000/60000000/60500000 sizes=00010000/00400000/00100000 decode=0 mmap=0 released=3/1/1")
            cycle = ($0 == "PCI claim window=60000000-605fffff bars=60400000/60000000/60500000 sizes=00010000/00400000/00100000 decode=cycle mmap=0 released=3/1/1")
            print (cycle ? "cycle-claim" : exact ? "claim" : "invalid")
            next
        }
        /^claim$/ {print "invalid"; next}
        /^PCI match / {
            exact = ($0 == "PCI match bars=60400004/60000004/6050000c writes=3/3 decode=0 restored=1")
            cycle = ($0 == "PCI match bars=60400004/60000004/6050000c writes=3/3 decode=cycle restored=1")
            print (cycle ? "cycle-match" : exact ? "match" : "invalid")
            next
        }
        /^match$/ {print "invalid"; next}
        /^PCI owned chipid=/ {
            exact = ($0 == "PCI owned chipid=60034398 selector=18001000/18000000/18001000 addr=60400000 reads=1 writes=0 unmapped=1")
            print (exact ? "owned-chipid" : "invalid")
            next
        }
        /^PCI owned decode / {
            exact = ($0 == "PCI owned decode ep=0/2/2/2/0 bridge=0/0/2/0/0 width=16 writes=4 restored=1")
            print (exact ? "owned-decode" : "invalid")
            next
        }
        /^PCI owned / {
            exact = ($0 == "PCI owned layout=60506000 atu1=60000000/605fffff/60000000 enable=0/1/0 cmd=0/0 reads=88 restored=1")
            cycle = ($0 == "PCI owned layout=60506000 atu1=60000000/605fffff/60000000 enable=0/1/0 cmd=cycle reads=120 restored=1")
            print (cycle ? "cycle-owned" : exact ? "owned-layout" : "invalid")
            next
        }
        /^(owned-layout|owned-decode|owned-chipid|cycle-claim|cycle-match|cycle-owned)$/ {print "invalid"; next}
        /^PCI read / {
            exact = ($0 == "PCI read 00:00.0 id=a5a5144d classrev=00000001 type=01 cap=40 70=00420010 root=53 ep=69 writes=0 cmd=0")
            print (exact ? "pci-buses" : "invalid")
            next
        }
        /^PCI root / {
            exact = ($0 ~ /^PCI root 74=[0-9a-f]+ 78=[0-9a-f]+ 7c=[0-9a-f]+ 80=0000 94=[0-9a-f]+ 98=[0-9a-f]+$/)
            for (i=3; i<=8; i++) {
                value = substr($i, 4)
                if (length(value) != (i%2 ? 8 : 4) || value ~ /^f+$/) exact = 0
            }
            print (exact ? "pci-root" : "invalid")
            next
        }
        /^PCI class / {
            exact = ($0 == "PCI class view=06040001 lanes=7 passes=2 3e=0000 raw-after=00000001")
            print (exact ? "pci-class" : "invalid")
            next
        }
        /^pci-class$/ {print "invalid"; next}
        /^PCI PMCSR / {
            upstream = substr($3, 4, 4)
            downstream = substr($4, 4, 4)
            exact = ($0 == "PCI PMCSR 44=" upstream "/" upstream " 4c=" downstream "/" downstream " width=16 passes=2 writes=0 cmd=0" &&
                     upstream ~ /^[0-9a-f]+$/ && downstream ~ /^[0-9a-f]+$/ &&
                     upstream != "ffff" && downstream != "ffff")
            pme_ready = ($0 == "PCI PMCSR 44=0008/0008 4c=4108/4108 width=16 passes=2 writes=0 cmd=0")
            print (exact ? "pci-pmcsr" : "invalid")
            next
        }
        /^pci-pmcsr$/ {print "invalid"; next}
        /^pci-irq-(root|ep)$/ {print "invalid"; next}
        /^PCI IRQ root / {
            control = substr($6, 4)
            header = substr($5, 8)
            exact = ($0 == "PCI IRQ root 40=5001 50=" control header " 52=" control " 70=0010 reads=18 passes=2 writes=0 cmd=0" &&
                     length(control) == 4 && control ~ /^[0-9a-f]+$/ && control != "ffff" &&
                     (header == "7005" || header == "7011"))
            print (exact ? "pci-irq-root" : "invalid")
            next
        }
        /^PCI IRQ ep / {
            print ($0 == "PCI IRQ ep 48=5801 58=008a6805 5a=008a 68=ac09 ac=0010 reads=20 passes=2 writes=0 cmd=0" ? "pci-irq-ep" : "invalid")
            next
        }
        /^pci-core$/ {print "invalid"; next}
        /^PCI core / {
            msi = header == "7005" ? "50" : "00"
            msix = header == "7011" ? "50" : "00"
            exact = ($0 == "PCI core present=1/1 pm=40/48 msi=" msi "/58 pcie=70/ac msix=" msix "/00 reads=22/24 writes=0")
            print (exact ? "pci-core" : "invalid")
            next
        }
        /^pci-size$/ {print "invalid"; next}
        /^PCI size / {
            ext = substr($3, 9)
            ptr = substr(ext, 1, 3)
            valid = (ext == "00000000" ||
                     (ext != "a5a5144d" && substr(ext, 4, 1) != "0" &&
                      substr(ext, 5) != "0000" && substr(ext, 5) != "ffff" &&
                      (ptr == "000" || (ptr ~ /^[1-9a-f][0-9a-f][048c]$/ && ptr != "100"))))
            exact = ($0 == "PCI size root100=" ext " ep100=13c10001 bytes=4096/4096 reads=4/3 writes=0" &&
                     length(ext) == 8 && ext ~ /^[0-9a-f]+$/)
            print (valid && exact ? "pci-size" : "invalid")
            next
        }
        /^pci-extended$/ {print "invalid"; next}
        /^PCI ext / {
            exact = ($0 == "PCI ext aspm=off l1ss=160/240 rebar=000/220 dlf=170/000 reads=11/21 writes=0")
            print (ext == "14820001" && exact ? "pci-extended" : "invalid")
            next
        }
        /^pci-virtual$/ {print "invalid"; next}
        /^PCI VC / {
            port1 = substr($3,5)
            port2 = substr($4,5)
            resources = substr($6,6)
            extra = offset_value(substr(port1,6)) % 8
            low = int(offset_value(substr(port1,6)) / 16) % 8
            exact = ($0 == "PCI VC 164=" port1 " 168=" port2 " count=" (extra + 1) " caps=" resources " passes=2 writes=0" &&
                     l1_word(port1) && l1_word(port2) && low <= extra && extra < 5 &&
                     (low || port2 == "00000000") && split(resources,vc,"/") == 5)
            for (i = 1; exact && i <= 5; i++)
                exact = l1_word(vc[i]) && (i <= extra + 1 || vc[i] == "00000000")
            print (exact ? "pci-virtual" : "invalid")
            next
        }
        /^pci-retry$/ {print "invalid"; next}
        /^PCI retry / {
            ctl = substr($3, 4, 4)
            cap = substr($4, 4, 4)
            exact = ($0 == "PCI retry 8c=" ctl "/" ctl " 8e=" cap "/" cap " cmd=0/0 width=16 reads=8/4 passes=2 writes=0" &&
                     ctl ~ /^[0-9a-f]+$/ && cap ~ /^[0-9a-f]+$/ &&
                     ctl != "ffff" && cap != "ffff")
            print (exact ? "pci-retry" : "invalid")
            next
        }
        /^cfg-pme$/ {print "invalid"; next}
        /^CFG0 PME / {
            exact = ($0 == "CFG0 PME 44=0008/0008 4c=4008/4108 width=16 reads=20 writes=2 cmd=0 restored=1")
            print (pme_ready && exact ? "cfg-pme" : "invalid")
            next
        }
        /^CFG0 extcfg / {
            known = (chain == "/fe035801/008a6805/0038ac09/00020010")
            exact = ($0 ~ /^CFG0 extcfg 00=444414e4 100=[0-9a-f]+ passes=2 reads=7 writes=0 cmd=0$/ &&
                     length($4) == 12 && $4 != "100=ffffffff" && $4 != "100=444414e4")
            print (known && exact ? "cfg-extcfg" : "invalid")
            next
        }
        /^CFG0 extcaps / {
            ext_left = substr($4,7) + 0
            if (chain != "/fe035801/008a6805/0038ac09/00020010" ||
                $4 !~ /^count=([2-9]|1[0-6])$/ ||
                $0 != "CFG0 extcaps 00=444414e4 count=" ext_left " passes=2 reads=" (5 + 2*ext_left) " writes=0 cmd=0") {
                print "invalid"; exit
            }
            ep_list = ""
            ext_pos = "100"
            next
        }
        /^CFG0 selector / {
            known = (chain == "/fe035801/008a6805/0038ac09/00020010")
            exact = ($0 ~ /^CFG0 selector 80=[0-9a-f]+ 88=[0-9a-f]+ passes=2 reads=7 writes=0 cmd=0$/ &&
                     length($3) == 11 && length($4) == 11 &&
                     $3 != "80=ffffffff" && $4 != "88=ffffffff")
            measured = ($0 == "CFG0 selector 80=18001000 88=00080080 passes=2 reads=7 writes=0 cmd=0")
            print (known && exact ? "cfg-selector" : "invalid")
            next
        }
        /^CFG0 page / {
            exact = ($0 == "CFG0 page 80=18001000/18000000/18001000 88=00080080 reads=14 writes=2 cmd=0 restored=1")
            print (measured && exact ? "cfg-page" : "invalid")
            next
        }
        /^BAR0 chipid=/ {
            exact = ($0 ~ /^BAR0 chipid=[0-9a-f][0-9a-f][0-9a-f]34398 addr=60400000 reads=1 writes=0 cfg_checks=14$/)
            nci = (exact && $2 == "chipid=60034398")
            print (exact ? "chip-id" : "invalid")
            next
        }
        /^BAR0 erom2=/ {
            ptr = substr($2,7)
            exact = ($0 ~ /^BAR0 erom2=18[0-9a-f]+[08] addr=604000fc reads=2 writes=0 cfg_checks=6 stable=1$/ &&
                     length(ptr) == 8 && ptr !~ /^1800[01]/ && substr(ptr,6) != "000")
            router = (nci && exact && ptr == "18007118")
            print (nci && exact ? "erom2" : "invalid")
            next
        }
        /^CFG0 router / {
            exact = ($0 == "CFG0 router 80=18001000/18006000/18001000 reads=30 writes=2 layout=2 restored=1")
            print (router && exact ? "router-page" : "invalid")
            next
        }
        /^BAR0 oobr=/ {
            # Compute the low five bits without relying on awk hex conversion.
            hex = "0123456789abcdef"
            cap = substr($2,6)
            count = (index(hex,substr(cap,7,1)) - 1) % 2 * 16 + index(hex,substr(cap,8,1)) - 1
            exact = (length(cap) == 8 && cap ~ /^[0-9a-f]+$/ && cap != "ffffffff" && count > 0 &&
                     $0 == "BAR0 oobr=" cap " cores=" count " total=" (35 + count) " reads=2 writes=0 cfg_checks=9 stable=1")
            first_pair = (router && exact && cap == "17b5214b")
            print (router && exact ? "oobr-count" : "invalid")
            next
        }
        /^CFG0 erom1 / {
            exact = ($0 == "CFG0 erom1 80=18001000/18007000/18001000 reads=30 writes=2 layout=3 restored=1")
            print (first_pair && exact ? "erom1-page" : "invalid")
            next
        }
        /^BAR0 coreinfo=/ {
            core = substr($2,10)
            iface = substr($3,7)
            # Fields are hexadecimal strings, including the three-digit ID.
            id = 0
            for (digit = 6; digit <= 8; digit++)
                id = id * 16 + index(hex,substr(core,digit,1)) - 1
            if (id < 255) id += 2048
            rev = (index(hex,substr(core,4,1)) - 1) * 16 + index(hex,substr(core,5,1)) - 1
            interfaces = index(hex,substr(iface,5,1)) - 1
            exact = (length(core) == 8 && length(iface) == 8 && core ~ /^[0-9a-f]+$/ && iface ~ /^[0-9a-f]+$/ &&
                     core != "ffffffff" && iface != "ffffffff" && (core != "00000000" || iface != "00000000"))
            fields = "BAR0 coreinfo=" core " iface=" iface " id=" sprintf("%03x",id) " rev=" rev " interfaces=" interfaces
            if ($7 ~ /^router=/) {
                exact = (exact && first_pair && router_rows < 11 &&
                         $0 == fields sprintf(" router=%03x",320 + 128 * router_rows))
                router_rows++
                print (exact ? "router-row" : "invalid")
            } else if ($7 ~ /^offset=/) {
                entry++
                exact = (exact && dap && entry < 35 && $0 == fields sprintf(" offset=%03x",8 * entry))
                last_pair = (exact && entry == 34 && core == "1820043b" && iface == "00001430")
                print (exact ? "erom1-row" : "invalid")
            } else {
                exact = (first_pair && exact && $0 == fields " reads=4 writes=0 cfg_checks=15 stable=1")
                dap = (exact && core == "00000065" && iface == "0000227c")
                print (exact ? "first-pair" : "invalid")
            }
            next
        }
        /^BAR0 router / {
            exact = (first_pair && router_rows == 11 && $0 == "BAR0 router entries=11 last=644 reads=44 writes=0 cfg_checks=132 stable=1")
            print (exact ? "router-table" : "invalid")
            next
        }
        /^BAR0 iface-data / {
            # Core interfaces follow the whole EROM1 inventory. Router
            # interfaces follow DAP alone, with a single word on the last row.
            base = entry ? 636 : 280
            rows = entry ? 28 : 23
            n = split(substr($3,5), values, "/")
            exact = (dap && (!entry || last_pair) && iface_row < rows && n == (!entry && iface_row == rows - 1 ? 1 : 4) &&
                     $0 == sprintf("BAR0 iface-data %03x=",base + 16 * iface_row) substr($3,5))
            for (j = 1; j <= n; j++) {
                off = base + 16 * iface_row + 4 * (j - 1)
                # Match the PCIE2 slave descriptor before accepting an all-ones limit.
                limit = ((off == 372 || (off == 376 && rom[372] == "ffffffff")) &&
                         rom[356] == "610001c0" && rom[360] == "08000013" &&
                         rom[364] == "00000020" && rom[368] == "80000000")
                if (length(values[j]) != 8 || values[j] !~ /^[0-9a-f]+$/ ||
                    (values[j] == "ffffffff" && !limit))
                    exact = 0
                if (off == 1076 && values[j] != "08000110" && values[j] != "28000110")
                    exact = 0
                rom[off] = values[j]
            }
            iface_row++
            print (exact ? "iface-row" : "invalid")
            next
        }
        /^BAR0 interfaces / {
            exact = (dap && iface_row == 23 && $0 == "BAR0 interfaces words=89 last=278 reads=178 writes=0 cfg_checks=534 stable=1")
            if (entry)
                exact = (last_pair && iface_row == 28 && $0 == "BAR0 interfaces words=112 last=438 reads=224 writes=0 cfg_checks=672 stable=1")
            print (exact ? "iface-table" : "invalid")
            next
        }
        /^BAR0 erom1 / {
            exact = (dap && entry == 34 && $0 == "BAR0 erom1 entries=35 last=114 reads=140 writes=0 cfg_checks=423 stable=1")
            print (exact ? "erom1-table" : "invalid")
            next
        }
        /^CFG0 masks=/ { print (sized() ? "cfg-sized" : "invalid"); next }
        /^CFG0 assigned=/ {
            known = (chain == "/fe035801/008a6805/0038ac09/00020010")
            exact = ($0 == "CFG0 assigned=60400004/60000004/6050000c upper=0 reads=80 writes=6 restored=6")
            combined = ($0 == "CFG0 assigned=60400004/60000004/6050000c upper=0 reads=88 writes=6 restored=6")
            decode = ($0 == "CFG0 assigned=60400004/60000004/6050000c upper=0 reads=120 writes=6 restored=6")
            if (known && decode) print "cfg-decoding"
            else if (known && combined) print "cfg-combined"
            else print (known && exact ? "cfg-assigned" : "invalid")
            next
        }
        /^CFG0 layout=/ {
            exact = ($0 == "CFG0 layout=60506000 atu1=60000000/605fffff/60000000 enable=0/1/0 cmd=0/0 restored=1")
            print (exact ? "cfg-layout" : "invalid")
            next
        }
        /^CFG0 decode / {
            exact = ($0 == "CFG0 decode ep=0/2/2/2/0 bridge=0/0/2/0/0 width=16 writes=4 restored=1")
            print (exact ? "cfg-decode" : "invalid")
            next
        }
        END { if (remaining || need_bars || ext_left || dbi_left || l1_stage) print "invalid" }
        /^LTSSM / {print result(); next}
        {print}
    '
}

# Clock and PHY reports precede the return of PERST to input mode.
# Require the completion and the original boot snapshot in order.
check_snapshot() {
    result=$(sed -n 's/^.*shiba-wlan-pcie: //p' |
        training_records |
        sed -E 's/^PERST input-low, output-low, input-low verified$/perst/
                s|^WL_REG_ON output=0/1/0 input=0 PERST=0 pmu=000000c0 checks=21$|power|
                s|^CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 checks=13 PERST=0 pmu=000000c0$|clkreq|
                s|^Powered CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000000c0$|powered-source|
                s|^Powered reset CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000000c0$|powered-reset|
                s|^Powered cal CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000000c0$|powered-cal|
                s|^PMU bit 10 active=00000401 samples=2 c800=00000421/00000421 pairs=2 restart required$|active-retained|
                s|^PMA clocks pmu=000004c1 gate=00010140 status=00000000 level=00000014/00000000 source=00000007 samples=2\+2$|clocks-retained|
                s|^PMA cal isolation=000004c0 analog=skipped$|isolated-retained|
                s|^Powered retain CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|retain|
                s|^Powered release CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|release|
                s|^Powered mode CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|mode|
                s|^Powered linkdown CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|linkdown|
                s|^Powered pending CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|pending|
                s|^Powered qch CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|qch|
                s|^Powered mnak CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|mnak|
                s|^Powered link-state CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|link-state|
                s|^Powered train CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|train|
                s|^Powered route CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|route|
                s|^Powered windows CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|windows|
                s|^Powered id CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|id|
                s|^Powered header CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|header|
                s|^Powered inventory CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|inventory|
                s|^Powered caps CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|caps|
                s|^Powered selector CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|selector|
                s|^Powered rom CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|rom|
                s|^Powered rom-size CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|rom-size|
                s|^Powered extcfg CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|extcfg|
                s|^Powered pcie-ctl CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|pcie-ctl|
                s|^Powered rcb CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|rcb|
                s|^Powered ep-intx CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|ep-intx|
                s|^Powered retrain CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|retrain|
                s|^Powered common-clock CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|common-clock|
                s|^Powered pci-ext CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|pci-ext|
                s|^Powered pci-vc CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|pci-vc|
                s|^Powered pci-read CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|pci-read|
                s|^Powered pme CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|pme|
                s|^Powered l1ss CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|l1ss|
                s|^Powered extcaps CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|extcaps|
                s|^Powered page CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|page|
                s|^Powered chipid CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|chipid|
                s|^Powered erom CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|erom|
                s|^Powered oobr CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|oobr|
                s|^Powered oobr-cores CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|oobr-cores|
                s|^Powered coreinfo CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|coreinfo|
                s|^Powered erom1 CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|erom1|
                s|^Powered erom2 CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|erom2|
                s|^Powered erom2-cores CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|erom2-cores|
                s|^Powered bars CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|bars|
                s|^Powered assign CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|assign|
                s|^Powered layout CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|layout|
                s|^Powered decode CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0$|decode|
                /^CFG0 /{
                    / id=([0-9a-f]{4}(0000|ffff)|ffff0001) /b
                    s|^CFG0 01:00\.0 id=[0-9a-f]{8} reads=1 restored=1$|cfg-id|
                    s|^CFG0 01:00\.0 id=444414e4 cmdstat=[0-9a-f]{7}[08] classrev=028000[0-9a-f]{2} misc=[0-9a-f]{2}00[0-9a-f]{4} passes=2 reads=8 restored=1$|cfg-header|
                    s|^CFG0 01:00\.0 id=444414e4 cmdstat=00100000 classrev=02800003 misc=00000000 passes=2 reads=24 restored=1$|cfg-inventory|
                    /^CFG0 bars=.*ffffffff/b
                    s|^CFG0 bars=([0-9a-f]{8}/){5}[0-9a-f]{8} subsys=[0-9a-f]{8} cap=000000[4-9a-f][048c]$|cfg-bars|
                }
                s|^Route link=[0-9a-f][0-3]1[1-3][0-9a-f]{4} buses=00000000 samples=2 wait_ms=100$|route-link|
                /^Route .*ffffffff/b
                s|^Route memory=[0-9a-f]{8} pref=[0-9a-f]{8} upper=[0-9a-f]{8}/[0-9a-f]{8} reset=2 released=2 link=2$|route-memory|
                s|^Route ATU0 ctrl=[0-9a-f]{8}/00000000 base=[0-9a-f]{8}/[0-9a-f]{8} limit=[0-9a-f]{8} target=[0-9a-f]{8}/[0-9a-f]{8}$|route-atu|
                s|^Route ATU([12]) ctrl=[0-9a-f]{8}/00000000 base=[0-9a-f]{8}/[0-9a-f]{8} limit=[0-9a-f]{8} target=[0-9a-f]{8}/[0-9a-f]{8}$|route-atu\1|
                s|^PERST levels=0/1/1/0 ltssm=0 checks=10 delay_us=15000-17000$|pulse|
                s|^PERST levels=0/1/1/0 ltssm=0 checks=14 delay_us=15000-17000$|mode-pulse|
                s|^PERST levels=0/1/1/0 ltssm=0 checks=18 delay_us=15000-17000$|selector-pulse|
                s|^PERST levels=0/1/1/0 ltssm=0 checks=22 delay_us=15000-17000$|pending-pulse|
                s|^PERST levels=0/1/1/0 ltssm=0 checks=26 delay_us=15000-17000$|qch-pulse|
                s|^PERST levels=0/1/1/0 ltssm=0 checks=30 delay_us=15000-17000$|mnak-pulse|
                # Preserve one marker per valid pair. Exclude L0 (0x11) while training is disabled.
                /^ELBI .* samples=2 02e8=[0-3] 02c8=([023][0-9a-f]|1[02-9a-f])$/{
                    i\
status
                    s/ 02e8=. 02c8=..$//
                }
                /^(mnak|train)-pulse$/,/^PMA settings /{
                    s/^ELBI (mnak|mreset) 03bc=00000001 03a0=00000002 0074=00000001 03a8=00000000 0474=00000001 samples=2$/\1-set/
                    s/^ELBI mreset 03bc=00000001 03a0=00000002 0074=00000001 03a8=00000000 0474=00000000 samples=2$/mreset-zero/
                    s/^ELBI mreset 03bc=0000000([01]) 03a0=0000000([02]) 0074=0000000([01]) 03a8=00000577 0474=00000000 samples=2$/mreset-\1\2\3/
                }
                /^(qch|mnak|train)-pulse$/,/^PMA settings /{
                    s/^ELBI (qch|qreset) 03bc=00000001 03a0=00000002 0074=00000001 03a8=00000000 0474=00000000 samples=2$/\1-zero/
                    s/^ELBI qreset 03bc=0000000([01]) 03a0=0000000([02]) 0074=0000000([01]) 03a8=00000577 0474=00000000 samples=2$/qreset-\1\2\3/
                }
                /^(pending|qch|mnak|train)-pulse$/,/^PMA settings /{
                    s/^ELBI (before|high|changed|selected|pending|held|reset|low|restored) 03bc=0000000([01]) 03a0=0000000([02]) 0074=0000000([01]) 03a8=00000577 0474=00000000 samples=2$/\1-\2\3\4/
                }
                /^selector-pulse$/,/^PMA settings /{
                    s/^ELBI (before|high|changed|selected|reset|low|restored) 03bc=0000000([01]) 03a0=0000000([02]) 0074=00000000 03a8=00000577 0474=00000000 samples=2$/\1-\2-\3/
                }
                /^mode-pulse$/,/^PMA settings /{
                    s/^ELBI (before|high|restored) 03bc=00000000 03a0=00000000 0074=00000000 03a8=00000577 0474=00000000 samples=2$/mode-\1/
                    s/^ELBI (changed|low) 03bc=000000(00|01|11) 03a0=00000000 0074=00000000 03a8=00000577 0474=00000000 samples=2$/mode-\1-\2/
                }
                /^ELBI .*=[f]{8} /b
                s/^ELBI (before|high|low) 03bc=[0-9a-f]{8} 03a0=[0-9a-f]{8} 0074=[0-9a-f]{8} 03a8=[0-9a-f]{8} 0474=[0-9a-f]{8} samples=2$/link-\1/
                s|^Powered sequence CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000000c0$|powered-sequence|
                s|^PHY powered gate 032c=04/07/04 source=07/03/33/03/07 open=00000000 selected=00000000 restored=00000000$|powered-gate|
                s|^Level clock 00000015/00000014/00000000 source=00000007$|level|
                /^PHY gate .*ffffffff/b
                s|^PHY gate 032c=04/07/04 source=07 open=[0-9a-f]{8} restored=[0-9a-f]{8}$|gate|
                s|^PHY reset gate 032c=04/07/04 source=07/03/33/03/07 open=00000000 selected=00000000 restored=00000000$|quiet|
                s#^PHY (cal|down) gate 032c=04/07/04 source=07/03/33/03/07 open=00000000 selected=00000000 restored=00000000$#\1#
                s|^PMA down pll=0 cdr=0 offset=0 down=0a/00/ff/0a lock=0$|off|
                s|^PMA clocks pmu=000000c1 gate=00010140 status=00000000 level=00000014/00000000 source=00000007 samples=2\+2$|clocks|
                s|^PMA down isolation=000000c0 analog=skipped$|isolated|
                /^PMA settings .*ffffffff/b
                /^PMA gating .*ffffffff/b
                /^PMA Gen3 .*ffffffff/b
                s|^PMA Gen3 cycle 0890=00002001/00012000/00002001 0034=40 checks=24$|eq-cycle|
                s|^PMA hold c710=00000f00/00000f00/00000c00 1078=00000000/00000000 input=07/04$|hold|
                s|^PMA sequence c710=00000f00/00000c00 1078=00000001/00000000 0890=00012000/00002001 checks=24$|sequence|
                s|^PMA Gen3 0890=00002001/[0-9a-f]{8}/[0-9a-f]{8} pairs=3 0034=40 checks=12$|gen3|
                s/^DBI capability 0034=[4-9a-f][048c] samples=2$/cap/
                /^DBI (port|idle|cal) .*ffffffff/b
                s/^DBI (idle|cal) bridge 0004=00100000 0008=00000001 000c=00010000 0010=00000004 0014=00000000 samples=2$/safe-\1-bridge/
                s/^DBI (idle|cal) windows 0018=00000000 001c=00000000 0020=00000000 0024=00010001 0028=00000000 002c=00000000$/safe-\1-windows/
                s/^DBI (idle|cal) control 0030=00000000 0038=00000000 003c=000001ff$/safe-\1-control/
                s/^DBI (idle|cal) outbound 300004=00000000 300204=00000000 300404=00000000$/safe-\1-outbound/
                s/^DBI ATU1 base=60000000 limit=605fffff target=60000000 enable=0 pairs=3 restored=1$/atu-stage/
                s|^DBI ATU1 base=60000000 limit=605fffff target=60000000 enable=0/1/0 pairs=5 restored=1$|atu-toggle|
                s|^DBI memory 0020=00000000/60506000/00000000 08bc=0 outbound=0 pairs=3$|bridge-mem|
                s/^DBI (idle|cal) bridge 0004=[0-9a-f]{8} 0008=[0-9a-f]{8} 000c=[0-9a-f]{2}[08]1[0-9a-f]{4} 0010=[0-9a-f]{8} 0014=[0-9a-f]{8} samples=2$/\1-bridge/
                s/^DBI (idle|cal) windows 0018=[0-9a-f]{8} 001c=[0-9a-f]{8} 0020=[0-9a-f]{8} 0024=[0-9a-f]{8} 0028=[0-9a-f]{8} 002c=[0-9a-f]{8}$/\1-windows/
                s/^DBI (idle|cal) control 0030=[0-9a-f]{8} 0038=[0-9a-f]{8} 003c=[0-9a-f]{8}$/\1-control/
                s/^DBI (idle|cal) outbound 300004=[0-9a-f]{8} 300204=[0-9a-f]{8} 300404=[0-9a-f]{8}$/\1-outbound/
                s/^DBI (idle|cal) headers 0040=c9c35001 0070=00420010 0034=40 samples=2$/fixed-\1-headers/
                s/^DBI (idle|cal) link 0044=00000008 007c=00736813 0098=00000000 00a0=00010003$/fixed-\1-link/
                s/^DBI (idle|cal) timing 08bc=00000000 0b40=0000004c 0b44=000000d2$/fixed-\1-timing/
                s/^DBI (idle|cal) lanes 0710=00010120 080c=000001f0$/fixed-\1-lanes/
                s|^DBI timing 0b40=4c/1a/1a/1a/4c 0b44=d2/d2/ea/d2/d2 08bc=0 pairs=7$|timing-cycle|
                s/^DBI (port|idle|cal) headers 0040=[0-9a-f]{6}01 0070=[0-9a-f]{2}42[0-9a-f]{2}10 0034=40 samples=2$/\1-headers/
                s/^DBI (port|idle|cal) link 0044=[0-9a-f]{8} 007c=[0-9a-f]{8} 0098=[0-9a-f]{8} 00a0=[0-9a-f]{8}$/\1-link/
                s/^DBI (port|idle|cal) timing 08bc=[0-9a-f]{8} 0b40=[0-9a-f]{8} 0b44=[0-9a-f]{8}$/\1-timing/
                s/^DBI (idle|cal) lanes 0710=[0-9a-f]{8} 080c=[0-9a-f]{8}$/\1-lanes/
                /^DBI Gen3 0890=ffffffff /b
                s/^DBI Gen3 0890=[0-9a-f]{8} samples=2 0034=40 checks=4$/eq/
                s|^PMA gating c800=[0-9a-f]{8}/[0-9a-f]{8}/[0-9a-f]{8}/[0-9a-f]{8} pairs=4$|gating|
                s|^PMA settings c710=00000c00/00000c00/00000c00 1078=00000000/00000000/00000000 pairs=3$|baseline|
                s|^PMA cycle c710=00000f00/00000c00 1078=00000000/00000000 input=07 source=33$|cycle|
                s|^PMA cycle c710=00000c00/00000c00 1078=00000001/00000000 input=04 source=07$|cycle|
                s|^PMA settings c710=[0-9a-f]{8}/[0-9a-f]{8}/[0-9a-f]{8} 1078=[0-9a-f]{8}/[0-9a-f]{8}/[0-9a-f]{8} pairs=3$|settings|
                s|^PMA calibration pll=1 cdr=10 offset=80 pending=0$|locks|
                s|^PMA cal isolation=000000c0 analog=skipped$|cal-isolated|
                s|^PMA cal pll=1 cdr=10 offset=80 down=0a/03/ff/0a lock=0$|calibrated|
                s|^PHY gate 032c=04/07/04 source=07/03/33/03/07 open=[0-9a-f]{8} selected=[0-9a-f]{8} restored=[0-9a-f]{8}$|gate|
                s|^ELBI 03a4 writes=0f/0d/0f released=0f setup=04/00 0a80=00000000$|reset|
                s|^PHY input 032c=00000004/00000004/00000004/00000004$|closed|
                /^PHY input .*ffffffff/b
                s|^PHY input 032c=[0-9a-f]{8}/[0-9a-f]{8}/[0-9a-f]{8}/[0-9a-f]{8}$|input|
                /^Level PLL .*status=ffffffff /b
                /^Level PLL .*\/ffffffff\//b
                s|^Level PLL gate=00010141 status=[0-9a-f]{7}[4567cdef] source=00000007 level=00000015/00000014/00000000 0a80=00000000/00000000/00000000/00000000$|unlocked|
                s|^Level PLL gate=00010141 status=[0-9a-f]{7}[4567cdef] source=00000007 level=00000015/00000014/00000000 0a80=00000000/[0-9a-f]{8}/[0-9a-f]{8}/00000000$|joint|
                /^PHY state .*=[f]{8}( |$)/b
                s/^PHY state 000c=[0-9a-f]{8} 0204=[0-9a-f]{8} 0208=[0-9a-f]{8} 0580=[0-9a-f]{8}( 0a80=[0-9a-f]{8})?$/state/
                /^PLL locked, .*status=ffffffff /b
                /^PLL locked, .*\/ffffffff\//b
                s|^PLL locked, gate=00010141 status=[0-9a-f]{7}[4567cdef] level=00000000 source=00000007, gate restored(, 0a80=00000000/[0-9a-f]{8}/00000000)?$|pll|
                s/^PHY isolated again, pll=00010140 status=00000000 level=00000000 source=00000007$/idle/
                s/^PHY isolated again, pll=[0-9a-f]{8} status=[0-9a-f]{8} level=[0-9a-f]{8} source=[0-9a-f]{8}$/phy/' |
        tr '\n' '/' |
        sed -E '/\/timing-cycle\//!s@/fixed-@/@g
                /\/(atu-stage|atu-toggle|bridge-mem|bridge-size|bridge-serr|bridge-rrs|bridge-intx|root-setup|root-scan)\//!s@/safe-@/@g
                s@/mnak-pulse/((status/[^/]+/){13})baseline/@/state-pulse/\1baseline/@
                s@/train-pulse/(train-l0|train-timeout)/((status/[^/]+/){13})baseline/@/complete-\1/\2baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/((status/[^/]+/){13})baseline/@/complete-route/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/route-memory/route-atu1/route-atu2/((status/[^/]+/){13})baseline/@/complete-windows/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-id/((status/[^/]+/){13})baseline/@/complete-id/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-header/((status/[^/]+/){13})baseline/@/complete-header/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-inventory/cfg-bars/((status/[^/]+/){13})baseline/@/complete-inventory/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/((status/[^/]+/){13})baseline/@/complete-caps/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-selector/((status/[^/]+/){13})baseline/@/complete-selector/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-rom/((status/[^/]+/){13})baseline/@/complete-rom/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-rom/cfg-rom-size/((status/[^/]+/){13})baseline/@/complete-rom-size/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-extcfg/((status/[^/]+/){13})baseline/@/complete-extcfg/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-width/cfg-pcie-ctl/((status/[^/]+/){13})baseline/@/complete-pcie-ctl/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-width/cfg-pcie-ctl/cfg-rcb/((status/[^/]+/){13})baseline/@/complete-rcb/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-width/cfg-pcie-ctl/cfg-ep-intx/((status/[^/]+/){13})baseline/@/complete-ep-intx/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-width/cfg-pcie-ctl/cfg-retrain/((status/[^/]+/){13})baseline/@/complete-retrain/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-width/cfg-pcie-ctl/cfg-common-clock/((status/[^/]+/){13})baseline/@/complete-common-clock/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-width/cfg-pcie-ctl/pci-buses/pci-root/pci-class/pci-pmcsr/pci-irq-root/pci-irq-ep/pci-core/pci-size/pci-retry/pci-extended/((status/[^/]+/){13})baseline/@/complete-pci-ext/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-width/cfg-pcie-ctl/pci-buses/pci-root/pci-class/pci-pmcsr/pci-irq-root/pci-irq-ep/pci-core/pci-size/pci-retry/pci-extended/pci-virtual/((status/[^/]+/){13})baseline/@/complete-pci-vc/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-width/cfg-pcie-ctl/pci-buses/pci-root/pci-class/pci-pmcsr/pci-irq-root/pci-irq-ep/pci-core/pci-size/pci-retry/((status/[^/]+/){13})baseline/@/complete-pci-read/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-width/cfg-pcie-ctl/pci-buses/pci-root/pci-class/pci-pmcsr/cfg-pme/((status/[^/]+/){13})baseline/@/complete-pme/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-extcaps/cfg-l1ss/((status/[^/]+/){13})baseline/@/complete-l1ss/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-extcaps/((status/[^/]+/){13})baseline/@/complete-extcaps/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-selector/cfg-page/((status/[^/]+/){13})baseline/@/complete-page/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-selector/cfg-page/cfg-decoding/cfg-layout/cfg-decode/chip-id/((status/[^/]+/){13})baseline/@/complete-chipid/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-selector/cfg-page/cfg-decoding/cfg-layout/cfg-decode/chip-id/erom2/((status/[^/]+/){13})baseline/@/complete-erom/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-selector/cfg-page/cfg-decoding/cfg-layout/cfg-decode/chip-id/erom2/router-page/oobr-count/((status/[^/]+/){13})baseline/@/complete-oobr/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-selector/cfg-page/cfg-decoding/cfg-layout/cfg-decode/chip-id/erom2/router-page/oobr-count/(router-row/){11}router-table/((status/[^/]+/){13})baseline/@/complete-oobr-cores/\2baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-selector/cfg-page/cfg-decoding/cfg-layout/cfg-decode/chip-id/erom2/router-page/oobr-count/erom1-page/first-pair/((status/[^/]+/){13})baseline/@/complete-coreinfo/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-selector/cfg-page/cfg-decoding/cfg-layout/cfg-decode/chip-id/erom2/router-page/oobr-count/erom1-page/first-pair/(erom1-row/){34}erom1-table/((status/[^/]+/){13})baseline/@/complete-erom1/\2baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-selector/cfg-page/cfg-decoding/cfg-layout/cfg-decode/chip-id/erom2/router-page/oobr-count/erom1-page/first-pair/(iface-row/){23}iface-table/((status/[^/]+/){13})baseline/@/complete-erom2/\2baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-selector/cfg-page/cfg-decoding/cfg-layout/cfg-decode/chip-id/erom2/router-page/oobr-count/erom1-page/first-pair/(erom1-row/){34}erom1-table/(iface-row/){28}iface-table/((status/[^/]+/){13})baseline/@/complete-erom2-cores/\3baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-sized/((status/[^/]+/){13})baseline/@/complete-bars/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-assigned/((status/[^/]+/){13})baseline/@/complete-assign/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-combined/cfg-layout/((status/[^/]+/){13})baseline/@/complete-layout/\1baseline/@
                s@/train-pulse/train-l0/route-link/route-atu/cfg-caps/cfg-decoding/cfg-layout/cfg-decode/((status/[^/]+/){13})baseline/@/complete-decode/\1baseline/@
                /\/(state-pulse|complete-decode|complete-layout|complete-assign|complete-bars|complete-erom1|complete-erom2|complete-erom2-cores|complete-coreinfo|complete-oobr|complete-oobr-cores|complete-erom|complete-chipid|complete-page|complete-rom|complete-rom-size|complete-extcfg|complete-pcie-ctl|complete-rcb|complete-ep-intx|complete-retrain|complete-common-clock|complete-pci-ext|complete-pci-vc|complete-pci-read|complete-pme|complete-l1ss|complete-extcaps|complete-selector|complete-caps|complete-inventory|complete-header|complete-id|complete-windows|complete-route|complete-train-l0|complete-train-timeout)\//s@/status/@/@g
                s@/mode-changed-01/mode-low-(00|01)/@/mode-changed/mode-low/@
                s@/mode-changed-11/mode-low-(00|11)/@/mode-changed/mode-low/@
                s@/reset-1-[02]/low-1-0/@/selector-cleared/@
                s@/mreset-(set|zero)/qreset-zero/@/mnak-cleared/qreset-zero/@
                s@/mreset-(121|120|100|000)/qreset-\1/@/mnak-cleared/qreset-\1/@
                s@/qreset-zero/held-121/@/qch-restored/held-121/@
                s@/qreset-(121|120|100|000)/held-\1/@/qch-restored/held-\1/@
                s@/held-12[01]/reset-120/low-100/@/pending-cleared/@
                s@/held-100/reset-100/low-100/@/pending-cleared/@
                s@/held-000/reset-000/low-000/@/pending-cleared/@
                s@/reset-0-0/low-0-0/@/selector-cleared/@')
    isolated='channel 1 resources verified, PHY isolation enabled'
    bypassed='channel 1 resources verified, PHY isolation bypassed'
    port_report="$isolated/port-headers/port-link/port-timing/idle/perst/"
    port_cal="$isolated/baseline/idle-headers/idle-link/idle-timing/idle-lanes/cal-headers/cal-link/cal-timing/cal-lanes"
    train_tail="before-000/high-000/changed-100/selected-120/pending-121/qch-zero/mnak-set/mnak-cleared/qch-restored/pending-cleared/restored-000/baseline/sequence/locks/clocks-retained/isolated-retained/train/perst/"
    routed="$isolated/active-retained/complete-route/${train_tail%train/perst/}route/perst/"
    windows_report="$isolated/active-retained/complete-windows/${train_tail%train/perst/}windows/perst/"
    identified="$isolated/active-retained/complete-id/${train_tail%train/perst/}id/perst/"
    header_report="$isolated/active-retained/complete-header/${train_tail%train/perst/}header/perst/"
    inventory_report="$isolated/active-retained/complete-inventory/${train_tail%train/perst/}inventory/perst/"
    caps_report="$isolated/active-retained/complete-caps/${train_tail%train/perst/}caps/perst/"
    selector_report="$isolated/active-retained/complete-selector/${train_tail%train/perst/}selector/perst/"
    rom_report="$isolated/active-retained/complete-rom/${train_tail%train/perst/}rom/perst/"
    rom_size_report="$isolated/active-retained/complete-rom-size/${train_tail%train/perst/}rom-size/perst/"
    extcfg_report="$isolated/active-retained/complete-extcfg/${train_tail%train/perst/}extcfg/perst/"
    pcie_ctl_report="$isolated/active-retained/complete-pcie-ctl/${train_tail%train/perst/}pcie-ctl/perst/"
    rcb_report="$isolated/active-retained/complete-rcb/${train_tail%train/perst/}rcb/perst/"
    ep_intx_report="$isolated/active-retained/complete-ep-intx/${train_tail%train/perst/}ep-intx/perst/"
    retrain_report="$isolated/active-retained/complete-retrain/${train_tail%train/perst/}retrain/perst/"
    common_clock_report="$isolated/active-retained/complete-common-clock/${train_tail%train/perst/}common-clock/perst/"
    pci_ext_report="$isolated/active-retained/complete-pci-ext/${train_tail%train/perst/}pci-ext/perst/"
    pci_vc_report="$isolated/active-retained/complete-pci-vc/${train_tail%train/perst/}pci-vc/perst/"
    pci_read_report="$isolated/active-retained/complete-pci-read/${train_tail%train/perst/}pci-read/perst/"
    ep_scan_report="${pci_read_report}ep-scan/"
    live_scan_report="${pci_read_report}live-scan/"
    claim_report="${live_scan_report}claim/"
    match_report="${claim_report}match/"
    owned_layout_report="${match_report}owned-layout/"
    owned_decode_report="${live_scan_report}cycle-claim/cycle-match/cycle-owned/owned-decode/"
    owned_chipid_report="${owned_decode_report}owned-chipid/"
    live_config_report="${pci_read_report}config-scan/cycle-claim/cycle-match/cycle-owned/owned-decode/owned-chipid/live-config/"
    pme_report="$isolated/active-retained/complete-pme/${train_tail%train/perst/}pme/perst/"
    l1ss_report="$isolated/active-retained/complete-l1ss/${train_tail%train/perst/}l1ss/perst/"
    extcaps_report="$isolated/active-retained/complete-extcaps/${train_tail%train/perst/}extcaps/perst/"
    page_report="$isolated/active-retained/complete-page/${train_tail%train/perst/}page/perst/"
    chipid_report="$isolated/active-retained/complete-chipid/${train_tail%train/perst/}chipid/perst/"
    erom_report="$isolated/active-retained/complete-erom/${train_tail%train/perst/}erom/perst/"
    oobr_report="$isolated/active-retained/complete-oobr/${train_tail%train/perst/}oobr/perst/"
    oobr_cores_report="$isolated/active-retained/complete-oobr-cores/${train_tail%train/perst/}oobr-cores/perst/"
    coreinfo_report="$isolated/active-retained/complete-coreinfo/${train_tail%train/perst/}coreinfo/perst/"
    erom1_report="$isolated/active-retained/complete-erom1/${train_tail%train/perst/}erom1/perst/"
    erom2_report="$isolated/active-retained/complete-erom2/${train_tail%train/perst/}erom2/perst/"
    erom2_cores_report="$isolated/active-retained/complete-erom2-cores/${train_tail%train/perst/}erom2-cores/perst/"
    bars_report="$isolated/active-retained/complete-bars/${train_tail%train/perst/}bars/perst/"
    assign_report="$isolated/active-retained/complete-assign/${train_tail%train/perst/}assign/perst/"
    layout_report="$isolated/active-retained/complete-layout/${train_tail%train/perst/}layout/perst/"
    decode_report="$isolated/active-retained/complete-decode/${train_tail%train/perst/}decode/perst/"
    trained="$isolated/active-retained/complete-train-l0/$train_tail"
    timed_out="$isolated/active-retained/complete-train-timeout/$train_tail"
    atu_idle="$port_cal/safe-idle-bridge/safe-idle-windows/safe-idle-control/safe-idle-outbound/safe-cal-bridge/safe-cal-windows/safe-cal-control/safe-cal-outbound"
    atu_stage="$atu_idle/atu-stage"
    atu_toggle="$atu_idle/atu-toggle"
    bridge_mem="$atu_idle/bridge-mem"
    bridge_size="$atu_idle/bridge-size"
    bridge_serr="$atu_idle/bridge-serr"
    bridge_rrs="$atu_idle/bridge-rrs"
    bridge_intx="$atu_idle/bridge-intx"
    root_setup="$atu_idle/root-setup"
    bridge="$port_cal/idle-bridge/idle-windows/idle-control/idle-outbound/cal-bridge/cal-windows/cal-control/cal-outbound"
    timing="$isolated/baseline/fixed-idle-headers/fixed-idle-link/fixed-idle-timing/fixed-idle-lanes"
    timing="$timing/fixed-cal-headers/fixed-cal-link/fixed-cal-timing/fixed-cal-lanes/timing-cycle"
    # Missing lines can otherwise look like a different test.
    if [ "$expected" = root-port ]; then
        [ "$result" = "$port_report" ] || fail 'incomplete root port snapshot'
    elif [ "$expected" = port-cal ]; then
        case "$result" in
            "$port_cal/locks/"*|"$port_cal/cal/"*) ;;
            *) fail 'incomplete calibrated root port comparison' ;;
        esac
    elif [ "$expected" = bridge-mem ]; then
        case "$result" in
            "$bridge_mem/"*) ;;
            *) fail 'incomplete bridge memory programming or restoration' ;;
        esac
    elif [ "$expected" = bridge-size ]; then
        case "$result" in
            "$bridge_size/"*) ;;
            *) fail 'incomplete root port sizing or restoration' ;;
        esac
    elif [ "$expected" = bridge-serr ]; then
        case "$result" in
            "$bridge_serr/"*) ;;
            *) fail 'incomplete bridge error forwarding or restoration' ;;
        esac
    elif [ "$expected" = bridge-rrs ]; then
        case "$result" in
            "$bridge_rrs/"*) ;;
            *) fail 'incomplete retry visibility or restoration' ;;
        esac
    elif [ "$expected" = bridge-intx ]; then
        case "$result" in
            "$bridge_intx/"*) ;;
            *) fail 'incomplete INTx mask or restoration' ;;
        esac
    elif [ "$expected" = root-scan ]; then
        case "$result" in
            "$atu_idle/"*"/perst/root-scan/") ;;
            *) fail 'incomplete root scan or removal' ;;
        esac
    elif [ "$expected" = root-setup ]; then
        case "$result" in
            "$root_setup/"*) ;;
            *) fail 'incomplete root setup or restoration' ;;
        esac
    elif [ "$expected" = atu-toggle ]; then
        case "$result" in
            "$atu_toggle/"*) ;;
            *) fail 'incomplete ATU enable, disable or restoration' ;;
        esac
    elif [ "$expected" = atu-stage ]; then
        case "$result" in
            "$atu_stage/"*) ;;
            *) fail 'incomplete disabled ATU staging and restoration' ;;
        esac
    elif [ "$expected" = bridge ]; then
        case "$result" in
            "$bridge/"*) ;;
            *) fail 'incomplete root port bridge comparison' ;;
        esac
    elif [ "$expected" = port-timing ]; then
        case "$result" in
            "$timing/"*) ;;
            *) fail 'incomplete root port timing cycle' ;;
        esac
    elif [ "$expected" = decode ]; then
        [ "$result" = "$decode_report" ] || fail 'missing memory decode cycle or rollback'
    elif [ "$expected" = layout ]; then
        [ "$result" = "$layout_report" ] || fail 'missing combined address checks or rollback'
    elif [ "$expected" = assign ]; then
        [ "$result" = "$assign_report" ] || fail 'missing BAR assignment or configuration rollback'
    elif [ "$expected" = bars ]; then
        [ "$result" = "$bars_report" ] || fail 'missing BAR sizing or configuration rollback'
    elif [ "$expected" = erom2-cores ]; then
        [ "$result" = "$erom2_cores_report" ] || fail 'incomplete EROM1 core interface data or rollback'
    elif [ "$expected" = erom2 ]; then
        [ "$result" = "$erom2_report" ] || fail 'incomplete EROM2 interface data or rollback'
    elif [ "$expected" = erom1 ]; then
        [ "$result" = "$erom1_report" ] || fail 'incomplete EROM1 inventory or rollback'
    elif [ "$expected" = coreinfo ]; then
        [ "$result" = "$coreinfo_report" ] || fail 'missing first EROM1 pair, core fields or rollback'
    elif [ "$expected" = oobr-cores ]; then
        [ "$result" = "$oobr_cores_report" ] || fail 'incomplete router descriptors or rollback'
    elif [ "$expected" = oobr ]; then
        [ "$result" = "$oobr_report" ] || fail 'missing router capability, count or rollback'
    elif [ "$expected" = erom ]; then
        [ "$result" = "$erom_report" ] || fail 'missing NCI EROM pointer or rollback'
    elif [ "$expected" = chipid ]; then
        [ "$result" = "$chipid_report" ] || fail 'missing ChipCommon ID or rollback'
    elif [ "$expected" = page ]; then
        [ "$result" = "$page_report" ] || fail 'missing BAR0 page change or rollback'
    elif [ "$expected" = rom ]; then
        [ "$result" = "$rom_report" ] || fail 'missing expansion ROM base, interrupt line or rollback'
    elif [ "$expected" = rom-size ]; then
        [ "$result" = "$rom_size_report" ] || fail 'missing ROM sizing mask, original header or rollback'
    elif [ "$expected" = pci-ext ]; then
        [ "$result" = "$pci_ext_report" ] || fail 'missing PCI extended capability lookups or rollback'
    elif [ "$expected" = pci-vc ]; then
        [ "$result" = "$pci_vc_report" ] || fail 'missing PCI Virtual Channel capability reads or rollback'
    elif [ "$expected" = live-config ]; then
        [ "$result" = "$live_config_report" ] || fail 'missing live PCI configuration or restore'
    elif [ "$expected" = owned-chipid ]; then
        [ "$result" = "$owned_chipid_report" ] || fail 'missing ChipCommon read or BAR0 cleanup'
    elif [ "$expected" = owned-decode ]; then
        [ "$result" = "$owned_decode_report" ] || fail 'missing owned memory decode or restore'
    elif [ "$expected" = owned-layout ]; then
        [ "$result" = "$owned_layout_report" ] || fail 'missing owned bridge and region 1 layout or restore'
    elif [ "$expected" = match ]; then
        [ "$result" = "$match_report" ] || fail 'missing PCI claim, BAR match or restore'
    elif [ "$expected" = claim ]; then
        [ "$result" = "$claim_report" ] || fail 'missing live scan, PCI resource claims or release'
    elif [ "$expected" = live-scan ]; then
        [ "$result" = "$live_scan_report" ] || fail 'missing PCI reads, live scan or removal'
    elif [ "$expected" = ep-scan ]; then
        [ "$result" = "$ep_scan_report" ] || fail 'missing PCI reads, endpoint scan or removal'
    elif [ "$expected" = pci-read ]; then
        [ "$result" = "$pci_read_report" ] || fail 'missing PCI bus reads, PMCSR pairs, interrupt controls, PCI core discovery, configuration size, retry controls or rollback'
    elif [ "$expected" = pme ]; then
        [ "$result" = "$pme_report" ] || fail 'missing PME disable, restore or paired power checks'
    elif [ "$expected" = rcb ]; then
        [ "$result" = "$rcb_report" ] || fail 'missing endpoint RCB, link or rollback checks'
    elif [ "$expected" = ep-intx ]; then
        [ "$result" = "$ep_intx_report" ] || fail 'missing endpoint INTx, link or rollback checks'
    elif [ "$expected" = retrain ]; then
        [ "$result" = "$retrain_report" ] || fail 'missing retraining, link or rollback checks'
    elif [ "$expected" = common-clock ]; then
        [ "$result" = "$common_clock_report" ] || fail 'missing common clock, link or rollback checks'
    elif [ "$expected" = pcie-ctl ]; then
        [ "$result" = "$pcie_ctl_report" ] || fail 'missing PCIe control, access width or rollback checks'
    elif [ "$expected" = extcfg ]; then
        [ "$result" = "$extcfg_report" ] || fail 'missing device ID, extended configuration word or rollback'
    elif [ "$expected" = l1ss ]; then
        [ "$result" = "$l1ss_report" ] || fail 'missing L1 substate data or rollback'
    elif [ "$expected" = extcaps ]; then
        [ "$result" = "$extcaps_report" ] || fail 'missing extended capability list or rollback'
    elif [ "$expected" = selector ]; then
        [ "$result" = "$selector_report" ] || fail 'missing BAR0 selector, SPROM control or rollback'
    elif [ "$expected" = caps ]; then
        [ "$result" = "$caps_report" ] || fail 'missing capability list or configuration rollback'
    elif [ "$expected" = inventory ]; then
        [ "$result" = "$inventory_report" ] || fail 'missing Type 0 inventory or configuration rollback'
    elif [ "$expected" = header ]; then
        [ "$result" = "$header_report" ] || fail 'missing endpoint header or configuration rollback'
    elif [ "$expected" = id ]; then
        [ "$result" = "$identified" ] || fail 'missing endpoint ID or configuration rollback'
    elif [ "$expected" = windows ]; then
        [ "$result" = "$windows_report" ] || fail 'missing stable bridge memory and outbound regions'
    elif [ "$expected" = route ]; then
        [ "$result" = "$routed" ] || fail 'missing local route check after L0'
    elif [ "$expected" = train ]; then
        [ "$result" = "$trained" ] || fail 'missing verified L0 and training stop'
    elif [ "$expected" = train-timeout ]; then
        [ "$result" = "$timed_out" ] || fail 'missing training timeout and verified stop'
    elif [ -n "$expected" ]; then
        case "$result" in
            *"/$expected/perst/") ;;
            *) fail "missing $expected completion" ;;
        esac
    fi
    case "$result" in
        "$decode_report"|"$layout_report"|"$assign_report"|"$bars_report"|"$erom1_report"|"$erom2_report"|"$erom2_cores_report"|"$coreinfo_report"|"$oobr_report"|"$oobr_cores_report"|"$erom_report"|"$chipid_report"|"$page_report"|"$rom_report"|"$rom_size_report"|"$extcfg_report"|"$pcie_ctl_report"|"$rcb_report"|"$ep_intx_report"|"$retrain_report"|"$common_clock_report"|"$pci_ext_report"|"$pci_vc_report"|"$pci_read_report"|"$ep_scan_report"|"$live_scan_report"|"$claim_report"|"$match_report"|"$owned_layout_report"|"$owned_decode_report"|"$owned_chipid_report"|"$live_config_report"|"$pme_report"|"$l1ss_report"|"$extcaps_report"|"$selector_report"|"$caps_report"|"$inventory_report"|"$header_report"|"$identified"|"$windows_report"|"$routed"|"$trained"|"$timed_out"|\
        "$isolated/power/perst/"|\
        "$isolated/clkreq/perst/"|\
        "$isolated/powered-gate/closed/unlocked/idle/powered-source/perst/"|\
        "$isolated/powered-gate/closed/unlocked/reset/idle/powered-reset/perst/"|\
        "$isolated/baseline/locks/clocks/cal-isolated/powered-cal/perst/"|\
        "$isolated/baseline/powered-gate/closed/unlocked/reset/calibrated/idle/powered-cal/perst/"|\
        "$isolated/active-retained/baseline/sequence/locks/clocks-retained/isolated-retained/retain/perst/"|\
        "$isolated/active-retained/pulse/link-before/link-high/link-low/baseline/sequence/locks/clocks-retained/isolated-retained/release/perst/"|\
        "$isolated/active-retained/mode-pulse/mode-before/mode-high/mode-changed/mode-low/mode-restored/baseline/sequence/locks/clocks-retained/isolated-retained/mode/perst/"|\
        "$isolated/active-retained/selector-pulse/before-0-0/high-0-0/changed-1-0/selected-1-2/selector-cleared/restored-0-0/baseline/sequence/locks/clocks-retained/isolated-retained/linkdown/perst/"|\
        "$isolated/active-retained/pending-pulse/before-000/high-000/changed-100/selected-120/pending-121/pending-cleared/restored-000/baseline/sequence/locks/clocks-retained/isolated-retained/pending/perst/"|\
        "$isolated/active-retained/qch-pulse/before-000/high-000/changed-100/selected-120/pending-121/qch-zero/qch-restored/pending-cleared/restored-000/baseline/sequence/locks/clocks-retained/isolated-retained/qch/perst/"|\
        "$isolated/active-retained/mnak-pulse/before-000/high-000/changed-100/selected-120/pending-121/qch-zero/mnak-set/mnak-cleared/qch-restored/pending-cleared/restored-000/baseline/sequence/locks/clocks-retained/isolated-retained/mnak/perst/"|\
        "$isolated/active-retained/state-pulse/before-000/high-000/changed-100/selected-120/pending-121/qch-zero/mnak-set/mnak-cleared/qch-restored/pending-cleared/restored-000/baseline/sequence/locks/clocks-retained/isolated-retained/link-state/perst/"|\
        "$isolated/baseline/sequence/locks/clocks/cal-isolated/powered-sequence/perst/"|\
        "$isolated/baseline/sequence/powered-gate/closed/unlocked/reset/calibrated/idle/powered-sequence/perst/"|\
        "$isolated/clocks/isolated/perst/"|\
        "$isolated/cap/idle/perst/"|\
        "$port_report"|\
        "$port_cal/locks/clocks/cal-isolated/perst/"|\
        "$port_cal/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$atu_stage/locks/clocks/cal-isolated/perst/"|\
        "$atu_stage/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$atu_toggle/locks/clocks/cal-isolated/perst/"|\
        "$atu_toggle/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$bridge_mem/locks/clocks/cal-isolated/perst/"|\
        "$bridge_mem/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$bridge_size/locks/clocks/cal-isolated/perst/"|\
        "$bridge_size/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$bridge_serr/locks/clocks/cal-isolated/perst/"|\
        "$bridge_rrs/locks/clocks/cal-isolated/perst/"|\
        "$bridge_intx/locks/clocks/cal-isolated/perst/"|\
        "$root_setup/locks/clocks/cal-isolated/perst/"|\
        "$atu_idle/locks/clocks/cal-isolated/perst/root-scan/"|\
        "$bridge_serr/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$bridge_rrs/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$bridge_intx/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$root_setup/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$atu_idle/cal/closed/unlocked/reset/calibrated/idle/perst/root-scan/"|\
        "$bridge/locks/clocks/cal-isolated/perst/"|\
        "$bridge/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$timing/locks/clocks/cal-isolated/perst/"|\
        "$timing/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$isolated/eq/idle/perst/"|\
        "$isolated/baseline/eq-cycle/locks/clocks/cal-isolated/perst/"|\
        "$isolated/baseline/sequence/locks/clocks/cal-isolated/perst/"|\
        "$isolated/baseline/hold/locks/clocks/cal-isolated/perst/"|\
        "$isolated/settings/gen3/locks/clocks/cal-isolated/perst/"|\
        "$isolated/baseline/gen3/locks/clocks/cal-isolated/perst/"|\
        "$isolated/settings/gating/locks/clocks/cal-isolated/perst/"|\
        "$isolated/baseline/gating/locks/clocks/cal-isolated/perst/"|\
        "$isolated/baseline/cycle/locks/clocks/cal-isolated/perst/"|\
        "$isolated/baseline/locks/clocks/cal-isolated/perst/"|\
        "$isolated/settings/locks/clocks/cal-isolated/perst/"|\
        "$isolated/locks/clocks/cal-isolated/perst/"|\
        "$isolated/down/closed/unlocked/reset/off/idle/perst/"|\
        "$isolated/baseline/eq-cycle/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$isolated/baseline/sequence/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$isolated/baseline/hold/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$isolated/settings/gen3/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$isolated/baseline/gen3/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$isolated/settings/gating/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$isolated/baseline/gating/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$isolated/baseline/cycle/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$isolated/baseline/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$isolated/settings/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$isolated/cal/closed/unlocked/reset/calibrated/idle/perst/"|\
        "$isolated/quiet/closed/unlocked/reset/idle/perst/"|\
        "$isolated/gate/closed/unlocked/idle/perst/"|"$isolated/closed/unlocked/idle/perst/"|\
        "$isolated/input/unlocked/idle/perst/"|"$isolated/unlocked/idle/perst/"|\
        "$isolated/gate/closed/joint/idle/perst/"|"$isolated/closed/joint/idle/perst/"|\
        "$isolated/input/joint/idle/perst/"|"$isolated/joint/idle/perst/"|\
        "$isolated/"|"$isolated/perst/"|"$isolated/level/idle/perst/"|\
        "$isolated/idle/perst/"|"$isolated/pll/idle/perst/"|"$isolated/state/idle/perst/"|\
        "$isolated/phy/perst/"|"$isolated/pll/phy/perst/"|"$isolated/state/phy/perst/")
            printf '%s\n' "$isolated" ;;
        "$bypassed/") printf '%s\n' "$bypassed" ;;
        *) fail 'expected one channel 1 snapshot and complete test reports' ;;
    esac
}

dt=/sys/firmware/devicetree/base
port=/sys/bus/platform/devices/13120000.pcie
pins=/sys/kernel/debug/pinctrl
tr '\000' '\n' < "$dt/compatible" | grep -Fxq 'google,ZUMA SHIBA' || fail machine
[ "$(readlink -f "$port/of_node")" = "$dt/pcie@13120000" ] || fail port
[ ! -L "$port/driver" ] || fail 'controller already bound'
[ "$(cat "$port/waiting_for_supplier")" = 0 ] || fail 'pending supplier'
[ "$(tr -d '\000' < "$port/of_node/wlan/compatible")" = android,bcmdhd_wlan ] || fail endpoint
if [ "$baseline" = no ]; then
    [ -d /sys/bus/pci/devices ] || fail 'PCI core'
    dmesg | check_snapshot
fi

show_pin() {
    bank=$pins/$1.pinctrl-samsung-pinctrl
    state=$(grep -F "($2)" "$bank/pinmux-pins") || fail "$2 ownership"
    case "$state" in
        *' (MUX UNCLAIMED) (GPIO UNCLAIMED)') ;;
        *) fail "$2 already claimed" ;;
    esac
    fields=$(grep -F "($2)" "$bank/pins" | sed -n \
        's/.* CON(\(0x[0-9a-f]*\)) DAT(\(0x[01]\)) .*/mux=\1 level=\2/p')
    [ -n "$fields" ] || fail "$2 readback"
    printf '%s %s %s\n' "$3" "$2" "$fields"
}

show_pin 13040000 gph3-0 PERST
show_pin 13040000 gph3-1 CLKREQ
show_pin 13040000 gph3-4 WL_REG_ON
show_pin 13040000 gph3-5 WL_DEV_WAKE
show_pin 154e0000 gpa5-1 WL_HOST_WAKE
