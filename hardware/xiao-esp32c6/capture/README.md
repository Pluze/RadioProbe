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
