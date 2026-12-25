# Radio Playground for the XIAO ESP32-C6

<!-- page-id: sdr-lab | type: task | audience: operator | summary: Capture rolling IQ windows and timestamped integrator readings with the unified application. -->

## Unified firmware

Install the RadioProbe application from [setup](setup.md) once. The same
application advertises sdr.iq and sensor.burst alongside the existing
operations. The C6 dump engine uses reserved sampling windows.
Radio jobs share the worker and run one at a time. No mode change writes
flash or changes the boot partition. Run this from the project root.

    .venv/bin/python -m radioprobe.studio --port PORT --lab-listen 8766

[Playground](http://127.0.0.1:8765/play) and the optional
[second listener](http://127.0.0.1:8766/) share one Studio and one USB
owner. Select Check board, then Single burst or Start. Stop the receiver
before selecting another experiment. Stop a running monitor on the radar
page first. Restart monitoring there after use. The endpoints are loopback
only. Do not open another serial program on the same device.

Check board and the Studio health panel show free heap, largest allocatable
block and minimum free heap in KiB when available. Compare the same job
sequence after warm-up with an unchanged boot ID. The minimum records an
earlier low even after the job releases memory.

The integrated receiver accepts integer centers from 1960 to 2670 MHz
for single bursts with iq_wide. Older firmware, rolling and stream modes
use 2412 through 2462 MHz in 5 MHz steps. Each capture uses 16, 40 or 80 MS/s and ten-bit signed components.
Selecting eight bits discards the two low bits on the host. Save spectrum
exports pooled frequency intervals and maxima. Save burst exports IQ.
Check the burst quality row before interpreting a peak. It reports
constant I or Q components and counts pairs where either magnitude is
within one code of full scale. A near-limit value alone cannot establish
clipping. DC is the magnitude of the raw complex mean. AC RMS and crest
factor use the full burst after mean removal, before windowing. Zero
amplitude has no finite dB value and displays a dash.

The 99% power span covers full-resolution Hann spectrum bins from the
0.5th to the 99.5th percentile of cumulative power, including both end
bins. It includes noise and gaps between signals and depends on tuning,
sample rate and capture length. It does not measure channel utilization.
Live, synthetic and replayed bursts use the same calculation. Timed
estimator results also show the longest consecutive run of intervals
within 10 percent of the nominal 250 microseconds.

## Rolling IQ and timed IQ stream

Rolling IQ keeps overwriting a 16384-pair buffer for 100 to 8000 ms.
Freeze early or let the timer expire. Save the captured window as SigMF.
The returned window ends 512 pairs behind the sampled cursor. At the
8192-pair export limit the retained time is 512, 204.8 or 102.4 microseconds
at 16, 40 or 80 MS/s respectively. Pointer checks sample progress roughly
every 2 ms. Zero unchanged checks cannot rule out gaps between probes.

Timed IQ stream exports elapsed microseconds and signed I and Q sums to CSV.
The hardware integrates between timer callbacks with a short rearm gap.
The target is 4000 pairs per second for 100 to 8000 ms. Use timestamps
to inspect jitter. Long intervals can exceed the integration limit.
Use these readings to study slow changes. They cannot reconstruct the
original wideband signal. Each new run starts a separate timeline.

## Simulation and BLE demonstration

Signal simulator generates Tone, AM, FM, Chirp, OOK, 2FSK, BPSK, QPSK and
16QAM locally. The digital loopback repeats the UTF-8 message, applies
a frequency offset, additive noise and ADC quantization, then detects
symbols with known timing and carrier. Bit errors cover all complete
symbols. The recovered message shows the first copy. Neither this path nor
file replay transmits. Stop before changing waveforms.

BLE transmitter requires arming each test. It advertises RadioProbe Demo
with the board's public BLE address and a simulated temperature service.
Use only with an authorized test receiver. Stop now requests cancellation.
The board stops advertising after ten seconds even if the browser closes.
Connected clients may remain. Command completion reports controller state,
not independent proof of reception. If stopping fails, use sensor.stop
after closing the other serial client. Arbitrary IQ transmission is
unsupported.

The [ESPARGOS description of the dump engine](https://github.com/ESPARGOS/esp-sdr/blob/3ab3b65bb62f2d9427ee33c2c3b627427e729294/docs/how-it-works.md)
documents the experimental receive path. This application uses its own
bounded protocol-1 implementation with Wi-Fi driver tuning, memory
reservation, register restoration and per-chunk CRC. The undocumented
hardware interface requires requalification on other revisions.

## Standalone simulator

The standalone receiver
runs independently of Studio and never starts the radar or contacts Bark.
The operator selects a source at launch. To exercise the entire display
and file workflow without opening any serial device, run

    .venv/bin/python -m radioprobe.sdr_lab --demo

Visit [SDR Lab](http://127.0.0.1:8766). Synthetic mode produces a fixed
2437 MHz tone and a moving tone at the default center and sample rate.
The display and saved files identify synthetic data. Stop the server with
Ctrl+C before using that port for a different source.

## Optional legacy ESP-SDR host

Only for a separate device already running ESP-SDR. The alternate receiver uses
[ESP-SDR revision 3ab3b65](https://github.com/ESPARGOS/esp-sdr/tree/3ab3b65bb62f2d9427ee33c2c3b627427e729294)
as a separate GPL-3.0-or-later firmware. Its source and images are not
included in this MIT package. The host speaks the published
[burst protocol](https://github.com/ESPARGOS/esp-sdr/blob/3ab3b65bb62f2d9427ee33c2c3b627427e729294/docs/protocol.md).
The Arduino sketch and both existing protocol 1 clients are unchanged.

The integrated RadioProbe board does not need these third-party images.
Use the following standalone command only for an existing external ESP-SDR
receiver after stopping any other process on port 8766.

    .venv/bin/python -m radioprobe.sdr_lab --port PORT

Choose an integer center frequency from 1960 to 2670 MHz, 16, 40 or 80 MS/s, a sample
count and 8 or 10 bits per axis. Select Single burst to check reception.
Start repeats bursts. Stop waits for the pending transaction to finish
and closes USB. Idle USB is released after about four seconds. Refreshing
or closing the page stops requests. After errors, check port ownership
and firmware and retry Single burst. A failed hardware run never falls
back to synthetic data.

The host checks a nonce, C6 identity, protocol, transport and limits.
Each CAP16 or CAP20 reply must match the requested sample count and CRC32.
For both receiver paths, signed components are converted from I and negative Q to complex
I and Q normalized by 128 or 512. The spectrum removes the burst mean,
applies a Hann window and normalizes by its sum. A full-scale complex tone
on a non-DC bin is approximately 0 dBFS. The median bin is descriptive.
No dBm calibration, PLL lock or usable bandwidth is inferred. The plotted
span is the nominal sampled bandwidth. The peak uses the full FFT. Display
bins use group maxima, and peak hold accumulates until Reset traces or a
change of source or settings.

For example, 4096 samples at 40 MS/s span 102.4 microseconds, with
9.765625 kHz bin spacing. The time between rows includes USB transfer
and rendering. Each waterfall row is an independent burst. Short signals
can be missed. The display reports wall-clock bursts per second separately.

## Save and replay

Save burst downloads the last complete burst in an uncompressed SigMF
archive. The data is unwindowed interleaved little-endian complex float32.
The metadata records the requested center, rate, source, bit depth and
host UTC command time. Replay file accepts the single-burst RadioProbe
subset only. No archive is extracted to disk by the server. File metadata
is descriptive and does not authenticate a recording. Keep captures private.

## Optional SDR bench

Enable analysis in the receiver or simulator. The bench is off on page load
and workspace changes. Self-test uses local vectors only. Stop any running
capture and select Analyze once. A new burst invalidates the old burst
analysis. Replayed metadata identifies the recording, not a live source.

* Current burst uses the full unwindowed IQ from the last completed capture
  or replay. Removing the input mean suppresses receiver DC and also removes
  genuine constant signals. Keep it by default.
* Reference tone and Custom IQ use a local signed 8 or 10 bit quantizer.
  Import a UTF-8 CSV up to 1 MiB with an optional i,q header and 256 to
  16384 normalized pairs in the range -1 to 1. Quantization EVM reports
  RMS error relative to the input RMS. Neither path sends IQ to USB or RF.
* Digital tune moves the selected offset to zero. Wide retains the entire
  periodic spectrum. The other settings apply a Hann-windowed sinc FIR
  with cutoff at 0.4 times the output rate before decimation. The channel
  can wrap at the sampled band edge. Only full filter windows are kept.
  CSV times refer to the original window centers in seconds.
* The channel spectrum retains DC and uses a Hann window padded to the next
  power of two. The 99 percent bandwidth excludes 0.5 percent of integrated
  power at each edge. Noise and signals split across edges can widen it.
  Displayed powers use a -140 dBFS floor. Peak offset is relative to the
  tuned center. Scatter scales to the largest magnitude in each window.
* Channel CSV includes both components, envelope, phase, adjacent-sample
  frequency in Hz, power and level gate. Undefined values are blank.
  Phase wraps at pi. FM wraps at half the output rate. Gate runs count
  consecutive above-threshold samples within this burst only.

Sweep once explicitly requests eleven sequential USB captures in receiver
mode. Each uses 4096 pairs at 16 MS/s. The survey removes the mean and
integrates the middle 5 MHz of the Hann spectrum with noise bandwidth
correction. CSV export requires a complete sweep. Stop finishes the current
capture. The sweep has gaps and independent receiver gain at each center.
Do not infer absolute signal strength, device count or channel occupancy
from these short samples. The monitor must be idle before USB use.

## Signal structure and transient timeline

Enable analysis. Inspect burst checks raw IQ at 40 or 80 MS/s, including
replay. Find pattern uses the selected center and takes up to twelve
separate 8192-pair USB bursts at 40 MS/s. Stop search waits for the current
capture. Save burst retains the last complete capture. Save scores refers
only to that capture. Gaps can hide signals.

After mean removal the detector compares a 0.8 microsecond interval to its
copy 3.2 microseconds later at every phase of a 4 microsecond period. Each
window combines eight periods and advances by four. A candidate requires
normalized correlation of at least 0.40, contrast above the phase median
of at least 0.25 and correlation of at least 0.25 in both halves at the
same phase. These heuristic thresholds reject uniformly correlated tones.
The displayed profile maximizes contrast among matches, or all windows
when none match. Adjacent matches overlap. The result cannot identify
a transmitter, count packets or prove a specific protocol.

Record stream and select Analyze stream to review the full timed record.
Divide each I and Q sum by elapsed microseconds, subtract the separate
component medians and compare the resulting magnitude with its median.
The default gate is 9 dB above that baseline. Intervals outside 225 to
275 microseconds break events and are excluded from baseline and valid
time. The graph shows peaks per display bin. CSV times are integration
interval boundaries relative to the start of the run. A single interval
can qualify. Noise, gain changes and rearming can affect the result.
These readings do not estimate channel occupancy.

## Compact transfer and digital tuning

Studio automatically requests compact transfers when the connected board
advertises iq_pair20. Two signed ten-bit complex samples take five bytes
instead of six before hex encoding. Firmware without that flag still works.
This reduces the payload, not the sampling interval or RF bandwidth.

Replay a burst or capture one. Under DSP choose the burst source. For a
stable isolated tone, **Center tone** fills Digital tune and runs analysis
once. Compare the residual peak with the original offset. The offset is
relative to the nominal center. A known reference is needed to measure
receiver frequency error. A disabled button means no eligible estimate.
The original recording is unchanged.

The design draws on [ChipCell](https://github.com/whstudio123/ChipCell)
at revision 7e934e4, particularly its packed sample path and combined
mixing/resampling and phase refinement in main/cal.c. RadioProbe uses an
independent portable C6 packer, browser FIR processing and a reference-free
single-tone estimator. It does not link ChipCell code or require S31
BitScrambler, private DMA APIs, cellular transmission or a test SIM.

## LTE downlink in SDR Lab

Enable DSP and open LTE downlink. Synthetic test generates PCI 137 with a
3.2 kHz carrier error and two TDD synchronization pairs 5 ms apart. It uses
no radio. Open 1.92 MS/s IQ accepts a contiguous, carrier-centered recording
of 128 to 20,000 interleaved little-endian float32 I/Q pairs without a header.
Prefer 10 ms (19,200 pairs). Inspect last burst instead uses the current RP
capture. Enter the target frequency minus the capture center in kHz.

The host mixes and resamples to 1.92 MS/s, searches three PSS roots with
coarse and fine frequency correction, then compares both SSS half-frames
for normal cyclic prefix FDD and TDD. See [TS 36.211 section 6.11](https://www.etsi.org/deliver/etsi_ts/136200_136299/136211/09.00.00_60/ts_136211v090000p.pdf).
PSS alone gives timing and a group member. A consistent SSS gives a PCI
candidate (0–503). Repetition checks the opposite half-frame 5 ms later.
Scores measure correlation. A PCI can be reused. No subscriber decoding or transmission is performed.

The integrated and standalone drivers and their SigMF files support the wider
tuning range. A successful frequency command confirms the request only.
The PLL may fail to lock. Use 16 MS/s and 16,380 pairs for LTE. Capture a
new burst if the required symbols lie outside the window.

For FDD, the analyzer compares port-zero cell-specific reference signals
(CRS) across available symbols. A score of at least 0.35 over two or more
pilot symbols is labeled consistent. This is a heuristic. A clipped SSS
needs at least 88 usable samples, a unique correlation peak and consistent
CRS. For subframe zero with four complete PBCH symbols and consistent CRS,
the decoder tries one, two and four antenna ports and all four frame phases.
Only a CRC pass with a valid bandwidth code reports resource blocks and
system frame number. Check independent captures before relying on one pass.
TDD supports synchronization only.

The standalone C6 spectrum mode can rotate two banks while reducing data
to FFT frames. Skipped processing work can coexist with zero USB frame
drops. This mode cannot export continuous raw IQ. For a bounded raw window
in integrated Studio select 16 MS/s, 10 bits and 28672 pairs, then Single
burst. Python callers use unified_capture with pair20=True and wide=True.
The worker checks the two circular spans before packing the original signed
samples. The saved SigMF description preserves the bank boundary. The
1.792 ms observation ends before USB transfer. Separate shots have gaps.

Single-bank captures still support up to 16,380 pairs. Neither length
guarantees a 5 ms LTE repetition. Sample rate cannot establish RF passband
coverage. Never concatenate disconnected captures to check repetition.

## Capture a narrowband LTE frame

In integrated Studio select **20 ms** under **IQ samples**, tune the center
directly to the carrier and use **Single burst**. Run LTE analysis on the
burst with zero offset. A 20 ms window leaves room for an entire 10 ms
frame even with unknown starting phase. Studio reports a candidate start
only after matching the same FDD cell at compatible half-frame positions.
The ten normal cyclic prefix scores compare each millisecond with its
expected OFDM repetition. Weak scores can reflect filtering, noise or
timing errors. They cannot certify every ADC sample.

Both presets integrate consecutive groups of ten 16 MS/s inputs. The
output is 1.6 MS/s. The 10 ms preset preserves exact sums and the 20 ms
preset quantizes them to eight bits per component. The boxcar filter has
limited alias rejection. Neither mode preserves the original wideband
waveform. SigMF replay preserves the delivered samples exactly.

With an idle, connected Device named board and a center in MHz:

```python
from radioprobe.sdr import frame_capture
from radioprobe.lte import inspect

burst = frame_capture(board, center_mhz, 32000)
result = inspect(burst.iq, 1600000)
if "frame_start_1600k" in result:
    start = result["frame_start_1600k"]
    frame = burst.iq[start:start + 16000]
```

The nearest output sample introduces up to half a sample of rounding.
Do not join successive bursts. Raw 10+10 bit capture at 16 MS/s needs
40 MB/s sustained or 400,000 bytes for just 10 ms, before overhead.
The two banks hide processing latency only. Once the 64,000-byte output
fills, capture stops before USB transfer. Active BLE sensor jobs block
acquisition. BLE scans and SDR run sequentially.
