"""Regression tests for the external-input runtime port (MIDI parsing).

Stdlib unittest only (no pytest): every case lives on a TestCase so the module
runs under ``python3 -m unittest tests/test_external_input.py``.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from noisemaker_cpu.external_input import MidiState  # noqa: E402


class MidiMessageRoutingTest(unittest.TestCase):
    def test_channel_pressure_two_byte_message_is_routed(self):
        """[0xD0, pressure] is a valid two-byte channel-pressure message: the JS
        oracle reads the absent velocity byte as `undefined` and exempts 0xD0 from
        the velocity check (external-input.js handleMessage), so parsing must not
        raise and the pressure must land on the channel."""
        state = MidiState()
        self.assertEqual(state.handle_message([0xD0, 64]), 0)
        self.assertEqual(state.channels[1].pressure, 64)

    def test_program_change_needs_a_velocity_byte_like_the_oracle(self):
        """The oracle's velocity check exempts only 0xD0, so a two-byte program
        change is unhandled there (velocity undefined) and a three-byte one routes
        (verified against external-input.js at b0e6c4130ac2: `[0xC0,5]` -> -1,
        `[0xC0,5,0]` -> 0 program 5)."""
        state = MidiState()
        self.assertEqual(state.handle_message([0xC0, 5]), -1)
        self.assertEqual(state.handle_message([0xC0, 5, 0]), 0)
        self.assertEqual(state.channels[1].program, 5)

    def test_one_byte_channel_message_is_unrouted(self):
        """A bare status byte (key undefined in the oracle) is unhandled, not an
        IndexError."""
        state = MidiState()
        self.assertEqual(state.handle_message([0xC0]), -1)
        self.assertEqual(state.handle_message([0xD0]), -1)

    def test_non_integer_status_is_unrouted_not_a_crash(self):
        """Desktop Web MIDI only delivers byte-valued status, but a fixture or a
        JSON round-trip can hand the port a float or string status. The oracle's
        strict ``===`` comparisons all miss, so the message falls through to the
        ``-1`` return instead of raising on the ``&`` mask."""
        state = MidiState()
        for status in (200.0, "90", 144.5):
            with self.subTest(status=status):
                self.assertEqual(state.handle_message([status, 1, 2]), -1)
        # Nothing was routed, so channel state stayed at its reset values.
        self.assertEqual(state.channels[1].keys[1], 0)

    def test_status_outside_the_byte_range_is_unrouted(self):
        state = MidiState()
        for status in (-1, 256, 1 << 20):
            with self.subTest(status=status):
                self.assertEqual(state.handle_message([status, 1, 2]), -1)

    def test_byte_status_boundaries_still_route(self):
        """0x90 note-on at the velocity extremes: 0 is a note-off, 127 is full
        velocity; both stay inside the byte range the guard must preserve."""
        state = MidiState()
        self.assertEqual(state.handle_message([0x9F, 127, 127]), 0)
        self.assertEqual(state.channels[16].velocity, 127)
        self.assertEqual(state.channels[16].gate, 1)
        self.assertEqual(state.handle_message([0x90, 127, 0]), 0)
        self.assertEqual(state.channels[1].gate, 0)

    def test_out_of_range_key_or_velocity_is_unrouted(self):
        state = MidiState()
        self.assertEqual(state.handle_message([0x90, 128, 64]), -1)
        self.assertEqual(state.handle_message([0x90, -1, 64]), -1)
        self.assertEqual(state.handle_message([0x90, 60, 128]), -1)
        self.assertEqual(state.handle_message([0x90, 60, -1]), -1)
        self.assertEqual(state.channels[1].gate, 0)

    def test_channel_counters_and_reset(self):
        state = MidiState()
        self.assertEqual(state.handle_message([0xF8]), 0)
        self.assertEqual(state.handle_message([0xF8]), 0)
        self.assertEqual(state.clock_count, 2)
        self.assertEqual(state.handle_message([0x90, 60, 100]), 0)
        self.assertEqual(state.handle_message([0xFF]), 0)
        self.assertEqual(state.clock_count, 0)
        self.assertEqual(state.channels[1].gate, 0)
        self.assertEqual(int(state.channels[1].keys[60]), 0)

    def test_byte_sequence_containers_route_like_lists(self):
        """A port may hand the parser any byte sequence, not only a list: bytes,
        bytearray and memoryview index to ints in 0..255, so the same note-on
        must route and set the channel gate as the list form does."""
        for data in ([0x90, 60, 64], bytes([0x90, 60, 64]),
                     bytearray([0x90, 60, 64]), memoryview(bytes([0x90, 60, 64]))):
            with self.subTest(container=type(data).__name__):
                state = MidiState()
                self.assertEqual(state.handle_message(data), 0)
                self.assertEqual(state.channels[1].velocity, 64)
                self.assertEqual(state.channels[1].gate, 1)

    def test_status_byte_at_the_range_edges_is_still_processed(self):
        """The 0..0xFF guard is inclusive: 0x00 is inside the byte range so it
        reaches the status branch and reports an unhandled type (-1), and 0xFF
        still resets the clock instead of being rejected by the guard."""
        state = MidiState()
        self.assertEqual(state.handle_message([0x00, 1, 2]), -1)
        self.assertEqual(state.handle_message([0xF8]), 0)
        self.assertEqual(state.clock_count, 1)
        self.assertEqual(state.handle_message([0xFF]), 0)
        self.assertEqual(state.clock_count, 0)

    def test_boolean_status_is_unrouted_not_a_note_on(self):
        """``True`` is an ``int`` subclass, so ``True & 0x0F`` would route a
        phantom note on channel 2. The oracle compares with ``===`` against
        numbers, and a boolean is never a status byte, so it must fall through
        to -1 and leave every channel at its reset values."""
        state = MidiState()
        self.assertEqual(state.handle_message([True, 60, 64]), -1)
        self.assertEqual(state.handle_message([False, 60, 64]), -1)
        self.assertEqual(int(state.note_grid.sum()), 0)
        self.assertEqual(state.channels[2].gate, 0)

    def test_boolean_key_or_velocity_is_unrouted(self):
        """The same ``int``-subclass trap sits on the data bytes: a ``True`` key
        would land a note on key 1 and a ``True`` velocity would store a bool in
        the byte grid. Booleans are never data bytes, so the message is
        unhandled and the channel stays silent."""
        state = MidiState()
        self.assertEqual(state.handle_message([0x90, True, 64]), -1)
        self.assertEqual(state.handle_message([0x90, 60, True]), -1)
        self.assertEqual(state.handle_message([0xB0, 5, True]), -1)
        self.assertEqual(state.channels[1].gate, 0)
        self.assertEqual(int(state.channels[1].keys.sum()), 0)
        self.assertEqual(int(state.channels[1].cc.sum()), 0)

    def test_integer_byte_carriers_route_like_plain_ints(self):
        """A packed byte buffer hands the parser integer scalars that are not
        ``int`` (``__index__`` carriers such as ``numpy.uint8``). They are real
        bytes, so status, key and velocity normalize and route exactly as the
        plain-int message does -- including the 0xF8 clock counter."""
        class Byte:
            def __init__(self, value):
                self.value = value

            def __index__(self):
                return self.value

        state = MidiState()
        self.assertEqual(state.handle_message([Byte(0x90), Byte(60), Byte(64)]), 0)
        self.assertEqual(state.channels[1].velocity, 64)
        self.assertEqual(state.channels[1].gate, 1)
        self.assertEqual(state.handle_message([Byte(0xF8)]), 0)
        self.assertEqual(state.clock_count, 1)
        # Out-of-range carriers are still rejected, not silently truncated.
        self.assertEqual(state.handle_message([Byte(0x90), Byte(256), Byte(64)]), -1)

    def test_packed_numpy_byte_message_routes_end_to_end(self):
        """The packed carrier the runtime actually hands over is a ``numpy.uint8``
        array: its elements are integer scalars (``__index__``) but not ``int``.
        Status, key and velocity must normalize, so the note lands exactly as the
        list form does and the clock counter still advances -- while an array
        element out of byte range stays unrouted rather than being truncated."""
        import numpy as np

        state = MidiState()
        message = np.array([0x90, 60, 64], dtype=np.uint8)
        self.assertEqual(state.handle_message(message), 0)
        self.assertEqual(state.channels[1].velocity, 64)
        self.assertEqual(state.channels[1].gate, 1)
        self.assertEqual(int(state.channels[1].keys[60]), 64)
        self.assertEqual(state.handle_message(np.array([0xF8], dtype=np.uint8)), 0)
        self.assertEqual(state.clock_count, 1)
        # Wider carriers are rejected on value, not truncated by dtype.
        self.assertEqual(state.handle_message(np.array([0x90, 300, 64], dtype=np.int64)), -1)
        self.assertEqual(int(state.channels[1].keys[300 % 128]), 0)

    def test_non_sequence_message_is_unrouted_not_a_crash(self):
        """A bare byte, a lazy iterator or a string carries no indexed message:
        ``len()`` raises on the iterator and the first element is not a byte on
        the others, so the message falls through to -1 without escaping."""
        state = MidiState()
        for data in (0x90, iter([0x90, 60, 64]), "90", [[0x90], 60, 64]):
            with self.subTest(data=type(data).__name__):
                self.assertEqual(state.handle_message(data), -1)
        self.assertEqual(int(state.note_grid.sum()), 0)

    def test_empty_or_missing_message_is_not_routed(self):
        """No data means no status byte to mask; the port reports it without a
        TypeError, and does not disturb channel state."""
        state = MidiState()
        self.assertEqual(state.handle_message(None), 0)
        self.assertEqual(state.handle_message([]), 0)
        self.assertEqual(int(state.note_grid.sum()), 0)


if __name__ == "__main__":
    unittest.main()
