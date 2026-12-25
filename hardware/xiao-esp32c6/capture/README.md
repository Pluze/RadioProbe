# C6 recovery trial and raw window kernel

Experimental, offline only. The ordinary Arduino target is unchanged.
Do not flash this project onto a deployed probe. The IDF project builds
only the rollback trial. A full-project flash could replace the primary
with the trial. The standalone kernel ELF is not an application image.

The proposed table retains the primary offset, NVS, OTA metadata, SPIFFS
and coredump offsets. It splits the former 3 MiB application into a 2 MiB
primary and a 1 MiB trial. Application rollback cannot recover a torn
partition table. Migration needs a tested independent ROM recovery path,
a current verified device backup, a compatible rollback bootloader and
a confirmed valid primary. Test on recoverable hardware first.

With a pending trial and a verified primary, the trial requests rollback
without marking itself valid. The trial requests a 9 s boot watchdog, verifies that the RTC watchdog
is running and never feeds it. A missing watchdog triggers rollback.
The isolation gate remains closed. A failed handoff permanently invalidates
the current capture, even if the next cursor reading looks normal. A software reset alone is insufficient. The ticket is a model
until a shared retained address is allocated in both images. Never use
Arduino auto-validation for this transient image.

The freestanding kernel reserves the first 48 KiB for code and excludes
the top 20 KiB from IQ storage. Two alternating 64 KiB ADC rings are
surrounded by packed output regions. Each of the first eight visits is
packed eight complex samples per five words. The final two arcs stay raw.
Measured edges, ownership, and timing must be supplied by a separate
receiver. No live modem, watchdog or USB driver is linked to this kernel.
The window holds 160000 ordered low-20-bit pairs. LTE frame alignment
requires external timing or a longer capture.

For offline evaluation use the repository framing test and compile
kernel.cpp with the C6 cross compiler using -march=rv32imac -mabi=ilp32
-std=c++17 -ffreestanding -nostdlib -O3 -T kernel.ld. Validate physical
bank switch timing, watchdog recovery and USB return before integration.

On a board already migrated to this layout, the application-only uploader
accepts --capture-table pointing to the 3072-byte table generated from
partitions.csv with the pinned core. It checks both the table digest and
the device contents, then limits app0 to 2 MiB. Never use a merged Huge
APP image on this layout. The receive-only tuning adapter in Receiver.cpp
requires an isolated callback. The recovery trial does not invoke it.

## Qualification images

RollbackTrial and RadioTrial are separate Arduino sketches. Compile each
with the pinned C6 configuration. Only the application binary belongs in
the 1 MiB trial slot. Never upload the default merged image. Neither
sketch validates the pending slot. RollbackTrial deliberately resets
during pending verification. Check primary identity and the VALID and
ABORTED records before attempting RadioTrial.

RadioTrial waits up to ten seconds for one ASCII R over native USB.
It requests 2115 MHz and returns RPQ1, then three little-endian uint32
fields (sample rate, complex count, CRC32 of payload). Each uint32
contains signed I in bits 0 through 9 and signed negative Q in bits 10
through 19. Discard incomplete, corrupt and counter-like recordings.
The diagnostic window is 16380 pairs at 16 MS/s. It does not invoke
the four-bank kernel. The linked IRAM extends into that kernel's output
region, so activating it would overwrite live code.

### Native footprint test

With ESP-IDF 5.4.2 configured for the C6, build from this directory in a
fresh output directory with `idf.py -D RP_MEASURE_RECEIVER=ON build`.
Keep generated sdkconfig and build products out of the repository.
This retains the RF adapter and SRAM kernel even though the boot trial
does not call them. The receiver may run from flash during initialization.
The inner packing loop must execute from IRAM while sampling.

Generate symbols with `riscv32-esp-elf-nm build/rp_recovery_trial.elf > build/layout.nm`.
Run `python3 check_layout.py build/rp_recovery_trial.map build/layout.nm`. A nonzero
exit blocks the trial with SRAM takeover. Even if IRAM fits, global
state, drivers and live stacks must not overlap either output region.
Inspect the disassembly for out-of-line calls and qualify actual switch
timing separately. Do not use a size-only build as a flash image.

The native footprint profile reserves 80 KiB at the bottom and 24 KiB
at the top of SRAM. Seven packed visits and two final raw rings retain
144,000 complex pairs (9 ms). Compile the framing test with
`-DRP_NATIVE_LAYOUT` to exercise that profile. The standalone linker
script and default host test retain the experimental 10 ms layout.
Neither profile grants permission to write the FreeRTOS heap.

## Isolated 10 ms trial (C6 only)

The explicit RP_TAKEOVER build changes the behavior above. It is a
non-returning experiment for a separately verified pending capture slot.
Never run this as a job in the primary. Use both RP_MEASURE_RECEIVER
and RP_TAKEOVER with a fresh IDF 5.4.2 configuration that loads
`sdkconfig.defaults;sdkconfig.shot`. Verify the effective configuration,
map, nm, stack usage and disassembly for each binary. The footprint-only
build still defaults to 9 ms. No primary firmware changes are required.

The trial checks its slot, pending state, valid primary and running RTC
watchdog before accepting the four USB bytes IQ10. It configures the
receiver, disables MAC receive, checks the receive bit again with IRQs
masked and switches to a dedicated 4096-byte RTC stack. The code from
that point must never return, call driver code or use ordinary globals.
Reusing the old stack, heap and static data destroys the trial runtime.
The bootloader must roll the pending image back on watchdog reset.
Check the actual bootloader separately. The project's sdkconfig does
not reconfigure an installed bootloader. Bluetooth and probe operation
pause while the trial runs.

The first eight visits retain all ten bits of each I and Q lane. Two
final visits remain raw until export. A bad edge, late bank change or
wrong bank invalidates the entire window. The polled USB packet begins
with IQ10, then little-endian uint32 failure code, visits, worst processing
cycles and total measured samples. Successful packets add ten runs,
each with a uint32 count and ceil(count/8) groups of 20 bytes. The
trailer is a little-endian CRC32 over every preceding byte including
the tag. Pass the exact packet to decode_shot.decode. Frozen samples
can have a valid CRC. Check for test patterns and validate RF timing
with an independent signal before claiming frame alignment.

### Bench observations

A PHY-only startup produced a CRC-valid constant recording. Reject this
case even when all ten cursor transitions pass. With Wi-Fi initialization
and MAC receive disabled at handoff, one C6 run retained 160000 of
160082 observed pairs. The longest measured post-switch work took 85959
CPU cycles. The receiver returned to a verified primary via watchdog
rollback. Normal and extended BLE observations passed, including another
BLE observation after the primary's shorter SDR job. The final Wi-Fi
scan in that sequence failed twice across the two trials, although the
network probe reconnected. This remains experimental. No external clock
or known RF waveform was used to establish gap-free timing or LTE sync.

The primary now waits for station startup and retries a failed survey
once after releasing the station. An empty successful survey is final.
Two consecutive BLE, Wi-Fi, sensor and SDR sequences passed after this
change. The receiver remains a separate temporary trial.

For a dominant stable tone, phase_check(packet, tone_hz) reports the
nine phase residuals in radians relative to interior windows. Use signed
baseband frequency with the negative-Q convention. A missing or repeated
sample changes the phase by plus or minus 2*pi*f/Fs. Reject weak or
unstable references. Whole cycles of phase and errors away from the joins
can go undetected. This diagnostic cannot certify losslessness.

Set the receive center at configure time with `-DRP_TRIAL_MHZ=2120`
(example, integer MHz). The default stays 2115. Record this setting
separately because the USB packet carries no frequency metadata.
For LTE analysis use the signed negative-Q convention and pass the
actual channel offset in Hz to radioprobe.lte.inspect with rate 16000000.

### Reusing an installed trial

After qualification, compile the primary with RP_IQ10_DIGEST set to the
unquoted lowercase 64-digit ESP application image digest of that exact
trial (the appended checksum of a verified hash-appended image, not
the ELF digest or hash of the whole file). Set RP_IQ10_CENTER to the
same integer MHz as RP_TRIAL_MHZ. Both are C++ compiler defines. The
primary checks the installed digest, exact slots, valid running app0 and
aborted trial before requesting one new OTA boot. Do not enable this on
an untested bootloader. No partition migration or provisioning is done
by the Web client. The Python package owns decoding in radioprobe.iq10.
