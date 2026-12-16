import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "host"))
from pcap04 import Calibration, PCap04, PCapError, Q527, Sample


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.board = object.__new__(PCap04)
        self.board._mode = "f"
        self.board._ref_internal = None
        self.board.board_serial = "test-board"
        self.board.cal = Calibration({31: 40.0}, estimated=True)
        self.board.cmd = Mock(return_value=self.params_text())

    @staticmethod
    def params_text(internal=1, code=31):
        return ("firmware in PCAP04 SRAM : loaded\nmode : FLOATING\n"
                f"C_REF_INT : {internal} C_REF_SEL = {code}\n"
                "C_PORT_EN : 0x3F\nC_COMP_INT / C_COMP_EXT : 1 / 1")

    @staticmethod
    def sample(board, ratios):
        raw = [int(ratio * Q527) for ratio in ratios] + [0] * 5
        return Sample(0, raw, (0x01, 0x80, 0), board.active_calibration, "f")

    def test_three_channels_share_scale_and_open_channel_has_no_pf(self):
        self.board.params()
        self.assertEqual(self.sample(self.board, [1.25, 2, 2.5]).pf, [50.0, 80.0, 100.0])
        sample = self.sample(self.board, [1.25, 16, 2.5])
        self.assertEqual(sample.pf, [50.0, None, 100.0])
        self.assertEqual(sample.channels[1], 16)

    def test_port_fault_affects_only_its_pair(self):
        self.board.params()
        sample = self.sample(self.board, [1, 2, 3])
        sample.status = (1, 0x82, 0x30)
        self.assertEqual(sample.channel_error(2), "PC4/PC5")
        self.assertEqual(sample.pf, [40.0, 80.0, None])
        self.assertEqual(sample.channels[2], 3)
        sample.status = (1, 0x80, 0x40)
        self.assertEqual(sample.pf, [None] * 3)
        sample.status = (0, 0x80, 0)
        self.assertEqual(sample.pf, [None] * 3)

    @unittest.skipUnless(sys.platform.startswith(("linux", "darwin")), "POSIX serial links")
    def test_serial_alias_uses_board_identity_and_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            device = Path(directory).resolve() / "ttyACM0"
            device.touch()
            alias = device.with_name("by-id")
            alias.symlink_to(device)
            port = Mock(device=str(device), vid=0x1209, pid=1, serial_number="test-board")
            profile = Calibration({31: 40.15}, board_serial="test-board")
            with patch("pcap04.list_ports") as ports, patch("pcap04.serial"), \
                    patch.object(PCap04, "_take_lock", return_value=None) as lock:
                ports.comports.return_value = [port]
                with PCap04(str(alias), calibration=profile) as board:
                    self.assertIs(board.cal, profile)
                    lock.assert_called_once_with(str(device))

    def test_reference_readback_does_not_apply_wrong_scale(self):
        self.board.params()
        old = self.sample(self.board, [1, 2, 3])
        for internal, code in [(1, 22), (0, 31)]:
            self.board.cmd.return_value = self.params_text(internal, code)
            self.board.params()
            self.assertEqual(self.sample(self.board, [1, 2, 3]).pf, [None, None, None])
            self.assertEqual(old.pf, [40.0, 80.0, 120.0])
        self.board.cmd.return_value = self.params_text()
        self.board.params()
        self.assertEqual(self.sample(self.board, [1, 2, 3]).pf, old.pf)

    def test_open_input_cannot_overwrite_calibration(self):
        board = self.board
        board.set_refsel = Mock()
        board.set_comp = Mock()
        board.collect = Mock(return_value=[self.sample(board, [16, 2, 16])] * 2)
        previous = board.cal
        with self.assertRaisesRegex(PCapError, "Invalid calibration samples"):
            board.calibrate(100, channel=0, n=2)
        self.assertIs(board.cal, previous)
        self.assertEqual(board.cal.cref, {31: 40.0})
        board.set_refsel.assert_called_with(31)
        board.set_comp.assert_called_with(True, True)

    def test_known_capacitor_replaces_estimated_profile(self):
        board = self.board
        board.set_refsel = Mock()
        board.set_comp = Mock()
        board.collect = Mock(return_value=[self.sample(board, [16, 2.5, 16])] * 2)
        cal = board.calibrate(100, channel=1, n=2, measure_stray=False)
        self.assertFalse(cal.estimated)
        self.assertEqual(cal.board_serial, "test-board")
        self.assertEqual(cal.cref_pf(), 40.0)

    def test_legacy_profile_and_estimate_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cal.json"
            path.write_text(json.dumps({"cref_pf_by_refsel": {"31": 40.15}}))
            cal = Calibration.load(path)
            self.assertEqual(cal.cref_pf(), 40.15)
            self.assertFalse(cal.estimated)
            cal.estimated, cal.board_serial = True, "test-board"
            cal.save(path)
            saved = Calibration.load(path)
            self.assertTrue(saved.estimated)
            self.assertEqual(saved.board_serial, "test-board")


if __name__ == "__main__":
    unittest.main()
