#!/home/mi/docs/prog/python/ZOYI_logger/.venv/bin/python

"""
Listen on serial port for data from ZOYI ZT-703S multimeter
start with 0xFF, 18 bytes
Parse, thanks to https://github.com/marcinozog/ZOYI
Thank you!

Display on plot, after interupt output all data to stdout or file if given
"""

import argparse
import os
import sys

import serial

# ==== Configuration ====
BAUD_RATE = 9600
PORT = "/dev/ttyUSB0"
# =======================
# ====Global consts======
SYNC = 0xFF
FRAME_SIZE = 18
BIT5 = 0x10
# frame bytes
DIGS = 5  # 5 bytes (from 1 to 5 included)
MODE1 = 10
MODE2 = 11
UNIT1 = 15
UNIT2 = 16
# mappings
UNIT = {
    0x01: "A",
    0x02: "V",
    0x04: "F",
    0x40 + 0x04: "nF",
    0x80 + 0x04: "uF",
    0x0C + 0x04: "mF",
    0x09: "mA",
    0x0A: "mV",
    0x0E + 0x40: "\u03a9",  # omega
    0x0E + 0x50: "M\u03a9",
    0x0E + 0x60: "k\u03a9",
    0x0E + 0x02: "V",
}
MODE = {
    0x02 + 0x44: "AC",  #
    0x14: "DC",
    0x04: "AUTO",
    0x40: "CONTINUITY",
    0x80: "DIODE",
}
DIGITS = {
    0xEB: "0",
    0x0A: "1",
    0xAD: "2",
    0xBF: "3",
    0x4E: "4",
    0xC7: "5",
    0xE7: "6",
    0x8A: "7",
    0xEF: "8",
    0xCF: "9",
    0x61: "L",
}

fname = os.path.basename(sys.argv[0])
arg_parser = argparse.ArgumentParser(
    usage=f"python {fname} [output.csv] [port] [baud] [-a] [-h]",
    description=__doc__,
    formatter_class=argparse.RawDescriptionHelpFormatter,
)
arg_parser.add_argument(
    "out_file",
    nargs="?",
    default=None,
    help="CSV file where to write collected data. Print to stdout if ommited",
)
arg_parser.add_argument(
    "-p",
    "--port",
    nargs="?",
    default=PORT,
    help="""provide serial port to read from. default /dev/ttyUSB0.
    Use com_ports.py script to list available.""",
)

arg_parser.add_argument(
    "-b",
    "--baud",
    nargs="?",
    default=BAUD_RATE,
    help="provide baud rate for serial communication. default 115200",
)
args = arg_parser.parse_args()


class ParseSerial:
    """Parse data recived from UART
    split stream into frames[]: start from 0xFF, 18 bytes len
    """

    def __init__(self) -> None:
        self.buffer = bytearray()
        self.frame = []
        self.data = {"value_str": "", "value_f": 0.0, "mode": "", "unit": ""}

    def parse(self, data):
        """take data stream
        search for 0xFF - start of sequence
        read next 18 bytes
        collect frame and parse
        """
        if not data:
            return
        self.buffer.extend(data)

        while True:
            # do we have begining of frame?
            try:
                start = self.buffer.index(SYNC)
            except ValueError:
                self.buffer.clear()
                return
            # enough data?
            if len(self.buffer) - start < FRAME_SIZE:
                # wait for more data
                return
            self.frame = self.buffer[start : start + FRAME_SIZE]
            del self.buffer[: start + FRAME_SIZE]
            self.decode()

    def decode(self):
        """decode frame:
        - units
        - mode
        - value
        """
        self.data["unit"] = UNIT.get(self.frame[UNIT1] + self.frame[UNIT2], "unknown")
        self.data["mode"] = MODE.get(self.frame[MODE1] + self.frame[MODE2], " ")
        self.decode_digit()

    def decode_digit(self):
        """decode digits
        write digits as string
        only at the end convert to float
        float value = 99999 when "0L" or 0 when "unknown"
        """
        val = []
        for i in range(DIGS, 0, -1):
            # 5th BIT in byte inform about sign or delimeter
            bit = self.frame[i]
            if bit & BIT5:
                if i == DIGS:
                    val.append("-")
                else:
                    val.append(".")
                # XOR 5th bit (turn to 0 if 1)
                bit ^= BIT5
            val.append(DIGITS.get(bit, "?"))
        if "L" in val:
            self.data["value_str"] = "0L"
            self.data["value_f"] = 99999
            return
        if "?" in val:
            self.data["value_str"] = "unknown"
            self.data["value_f"] = 0
            return
        self.data["value_str"] = "".join(val)
        self.data["value_f"] = float(self.data["value_str"])


def update(_):
    parse.parse(ser.read(64))
    print(" ".join(hex(b) for b in parse.frame[1:6]))
    print(parse.data["value_str"])
    print(parse.data["unit"])
    print(parse.data["mode"])


# set up parser
parse = ParseSerial()

# init serial and parse stream
try:
    ser = serial.Serial(args.port, args.baud, timeout=1, rtscts=False)
except serial.SerialException as e:
    print(f"Could not open serial port {args.port}: {e} at {args.baud}bps")
    sys.exit(1)

try:
    print(f"Started listening to {args.port}...")
    print("Ctrl+C to exit")
    while True:
        update(None)
except KeyboardInterrupt:
    print("caught Ctrl+C. Exit.")
    ser.close()
    sys.exit(1)
