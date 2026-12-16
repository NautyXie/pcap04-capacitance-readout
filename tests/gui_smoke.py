"""Native Tk smoke test; opens a simulator only, never a serial port."""
import csv
import io
import sys
import tempfile
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'host'))
from pcap_gui import App, SimDevice
from pcap_registers import FIELDS

calibration_dir = tempfile.TemporaryDirectory()
SimDevice.CAL_PATH = str(Path(calibration_dir.name) / 'simulation.json')
app=App(sim=True)
def until(check,timeout=5):
    end=time.monotonic()+timeout
    while not check():
        app.update();time.sleep(.02)
        if time.monotonic()>end:raise AssertionError('GUI timed out')
    app.update()
try:
    until(lambda: app.worker is not None and not app.busy)
    app._call('load f',lambda:(app.dev.power(True),app.dev.load('f'))[-1])
    until(lambda: not app.busy and app.chart.unit == 'pF', 8)
    app.dev._true_caps = lambda: [55.0, 95.0, 110.0]
    app._toggle_run()
    until(lambda: app.samples >= 3)
    for card, expected in zip(app.cards, (55.0, 95.0, 110.0)):
        assert abs(float(card.lbl_val.cget('text')) - expected) < 0.25
        assert card.lbl_unit.cget('text').startswith('pF')

    app.var_y.set('ac')
    app._on_ymode()
    until(lambda: app.samples >= 4)
    for points, expected in zip(app.chart.data, (55.0, 95.0, 110.0)):
        assert all(abs(value - expected) < 0.25 for _, value in points)

    recorded = io.StringIO()
    app.rec_writer = csv.writer(recorded)
    app.dev._true_caps = lambda: [55.0, None, 110.0]
    until(lambda: app.cards[1].lbl_val.cget('text') == 'open')
    assert list(csv.reader(io.StringIO(recorded.getvalue())))[-1][9] == ''
    faulty = app.dev._sample()
    faulty.status = (1, 0x82, 0x30)
    app._on_sample(faulty)
    assert app.cards[2].lbl_unit.cget('text') == 'PC4/PC5'
    assert list(csv.reader(io.StringIO(recorded.getvalue())))[-1][10] == ''
    app.rec_writer = None

    app._dlg_settings()
    d=app.settings_dialog
    until(lambda:d.registers is not None and not d.pending)
    assert len(d.vars)==90
    d.vars['PRECHARGE_TIME'].set('50')
    d.vars['RCHG_SEL'].set('1')
    d.apply()
    until(lambda:not d.pending)
    assert d.vars['PRECHARGE_TIME'].get()=='50',d.status.get()
    assert FIELDS['RCHG_SEL'].get(d.registers)==1
    assert not app.worker.streaming
    d.vars['C_REF_INT'].set('0')
    d.apply()
    until(lambda: not d.pending and '外部参考' in app.lbl_calinfo.cget('text'))
    assert app.chart.unit == '比值'
    assert all(not points for points in app.chart.data)
    d.vars['RUNBIT'].set('0');d.apply();until(lambda:not d.pending)
    assert not (d.registers[47]&1)
    d.close()
    print('PASS: three pF readouts; open-channel CSV; axis and external reference fallback; 90 settings fields; stopped state.')
finally:
    app._on_close()
    calibration_dir.cleanup()
