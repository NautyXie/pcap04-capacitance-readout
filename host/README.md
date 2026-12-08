# Host tools

Python library, command line and GUI. Licence: **MIT**.

```bash
pip3 install -r requirements.txt
```

`pyserial` is the only hard requirement. `pyusb` + `libusb-package` are needed
for DFU flashing; `pyocd` only if you use a CMSIS-DAP probe over SWD.

## Files

| | |
|---|---|
| `pcap04.py` | the library: `PCap04`, `Sample`, `Calibration` |
| `pcap.py` | command line |
| `pcap_gui.py` | tkinter GUI with a strip chart; `--sim` needs no hardware |
| `pcapdfu.py` | USB DFU flasher, pure Python |
| `pcapflash.py` | SWD flasher via pyOCD (optional) |
| `swdlib.py` | shared pyOCD helpers |
| `characterisation/` | the sweeps behind `../docs/measurements.md` |

## Library

```python
from pcap04 import PCap04

with PCap04() as d:
    d.power(True)
    d.load('f')                     # or d.mode('g') to switch at runtime
    d.speed('precise')
    for s in d.stream(100):
        print(s.pf)                 # [ch0, ch1, ch2] in pF when calibrated
        if s.errors:
            print(s.errors)
```

`Sample` exposes `.raw` `.ratios` `.channels` `.pf` `.status` `.errors`
`.por_flags` `.runbit` `.is_open(i)`.

## Three traps this code exists to avoid

**Console framing.** The firmware prints `> ` when ready. Some commands sit in a
500 ms delay mid-output, so waiting for a silent gap returns early and the *next*
command is written while the firmware is not listening — dropped with no error.
Everything here waits for the prompt.

**Duplicate samples.** Polling faster than the conversion rate re-reads the same
registers, and a naive standard deviation then comes out as exactly 0.
`stream()` is gated on INTN in firmware; `read()` de-duplicates on the raw word;
`stats()` raises rather than reporting zero variance.

**Stale data after a reset.** A PCAP04 power-on reset zeroes the config
registers but leaves the *result* registers holding the previous conversion, so
a dead chip hands back plausible numbers. `read()` checks `RUNBIT` and raises;
pass `allow_stale=True` if you want to inspect them anyway.

There is also an advisory lock on the serial port: two processes opening
`/dev/cu.*` on macOS does not error, it just interleaves bytes and looks exactly
like wedged hardware. Linux/macOS retain this `fcntl` file lock. On Windows,
pyserial opens the serial port exclusively, so no `fcntl` module or lock file
is needed; a second open fails with `serial.SerialException`.

## Calibration

With the internal reference and the three-pair floating mode, `ch0`, `ch1`, and
`ch2` use J2/J3, J4/J5, and J6/J7 respectively. Leave `CTEST1` unpopulated when
a probe is connected to J6/J7. It is a 100 pF test load across that pair.

Disconnect the probe on one channel and temporarily attach a known capacitor
across that input pair. Enter its value and channel in the GUI calibration
dialog, or use the CLI. The commands below assume a 100 pF capacitor across J6/J7.

```bash
python3 pcap.py calib 100 -c 2            # 100 pF on channel 2
python3 pcap.py calib 100 -c 2 --sweep    # characterise all 31 reference codes
```

The result gives one shared scale for all three pairs at the measured reference
setting. The tools load the board's local, gitignored `pcap04_calibration.json`
automatically. A calibration file that records a USB serial number applies
only when connected through that board's USB port. An external reference or an
internal setting without a matching calibration leaves readings in `C / Cref`.
The GUI labels pF readings based on a local calibration marked as estimated.

Remove the known capacitor and reconnect the probe before taking data. To check
each input independently, move the same known capacitor across the three pairs
and compare the readings.

## Full configuration editor

The GUI **前端参数** button exposes 90 named user fields, including the
10/180 kΩ charging resistor and precharge/full-charge timing. It reads the
actual configuration, pauses acquisition, applies only edits with RUNBIT held
low, verifies readback, and supports JSON snapshots. No firmware reflash is
required. See [configuration controls](../docs/register-controls.md) for timing,
protected fields, CLI/API examples and the hardware-validation boundary.

```sh
python3 pcap.py registers --list
python3 pcap.py registers
```
