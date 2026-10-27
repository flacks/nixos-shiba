# ACPM receive capture and sequence-slot ownership

Stage44 separates SRAM capture from caller buffers. acpm_capture_rx takes one
RX-front snapshot and copies each response only into its persistent sequence
slot. acpm_get_rx and polling retrieve the cached response, including the
caller's own response. The capture helper takes no transfer pointer and performs
no allocation. It requires the caller to hold the existing RX mutex; it is not
an atomic mailbox callback.

A slot must be claimed in the sequence bitmap and not already completed.
Response lengths must fit both the message width and allocated cache capacity;
a nonempty response requires a cache pointer. The copied sequence header must
match the first observed header before completion is published. Duplicates,
unowned sequences, invalid indices/geometry and malformed cache state return
EIO without advancing RX rear. A failed batch may already have cached a valid
prefix; that prefix remains completed and immutable. The helper does not roll it
back, retry it, or latch permanent channel retirement. A late response carrying
a newly reused sequence ID can still alias a new request: on-wire ABA and full
firmware coherence are not solved by these checks.

Preparation holds the RX mutex while claiming/resetting the slot. Polling holds
it through any final saved-response copy and sequence release. Lock order is
TX mutex then RX mutex; receive capture never takes TX. Request buffers remain
owned by their synchronous caller. A future IRQ consumer must use a bounded
atomic-safe serialization scheme instead of acquiring this mutex.

Real command reuse exposed an existing encoding defect: preparation ORed a new
sequence into the old sequence field. IDs1 then2 could encode as3. Preparation
now clears that field before encoding the selected ID and preserves all other
protocol bits. Tests cover all63 IDs, pool exhaustion and repeated full cycles.

The actual-C UBSan fixture uses pthread mutexes and real capture, preparation,
saved-response, polling and transfer functions. It covers7044 cases: ring wrap,
cache/message capacities, ACK-only replies, unowned/duplicate slots, unstable
header, delayed completion between polling checks, front growth after the
snapshot, sequence cycles and concurrent waiters. Retained transfer-bounds563
cases pass. Test SRAM, firmware, timing and memory ordering are modeled; this is
not live IRQ, firmware or architecture-level concurrency qualification.

    python3 tests/acpm-rx-capture.py /path/to/linux

Next: an explicit atomic work budget and synchronization for every owned
asynchronous queue/buffer; aggregate ACPM routing and completion/sequence
quiescence. Consumer failure during PENDING must be able to stop provider ACK;
the current void callback notification does not provide such a veto. A RESCAN
failure must stop later traffic. Resolve those failure paths before activation,
along with firmware/IRQ-mask authority and sustained independent physical APM
clock/domain holds. The stage41 five-second nominal boot clock is insufficient.

No compatible, DT, production kernel pin/config/lock/recipe or phone state is
changed here. Stage43 provider RX remains unselected. PMIC rails and
HSI0/repeater/PHY/glue/DWC3 plus DMA/IOMMU/security still precede USB2/RNDIS.
Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-rx-capture-44/.
