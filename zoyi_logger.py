#!/home/mi/docs/prog/python/ZOYI_logger/.venv/bin/python

"""
Listen on serial port for data from ZOYI ZT-703S multimeter
Data frames start with 0xFF, 18 bytes
Parse thanks to https://github.com/marcinozog/ZOYI
Thank you!

Ploting data to terminal, after interupt output all data to stdout or file if given
"""

import argparse
import os
import sys
from time import time

import pandas as pd
import serial

# ==== Configuration ====
BAUD_RATE = 9600
PORT = "/dev/ttyUSB0"
# =======================
# ====Global consts======
# data send in frames every ~0.5sec
SYNC = 0xFF  # frame start byte
FRAME_SIZE = 18  # frame length
BIT5 = 0x10  # 5th bit inform about value sign or decimal delimeter location
# frame bytes
DIGS = 5  # 5 bytes where value sit (from 1 to 5 included)
MODE1 = 10  # 1st byte describing mode
MODE2 = 11  # 2nd byte describing mode
UNIT1 = 15  # 1st byte describing unit
UNIT2 = 16  # 2nd byte describing unit
# mappings
UNIT = {
    0x00 + 0x01: "A",
    0x00 + 0x02: "V",
    0x00 + 0x04: "F",
    0x40 + 0x04: "nF",
    0x80 + 0x04: "uF",
    0x0C + 0x04: "mF",
    0x00 + 0x09: "mA",
    0x00 + 0x0A: "mV",
    0x0E + 0x40: "\u03a9",  # omega
    0x0E + 0x50: "M\u03a9",
    0x0E + 0x60: "k\u03a9",
    0x0E + 0x02: "V",
}
MODE = {
    0x02 + 0x44: "AC",
    0x00 + 0x14: "DC",
    0x00 + 0x04: "AUTO",
    0x00 + 0x40: "CONTINUITY",
    0x00 + 0x80: "DIODE",
}
DIGITS = {
    0xEB: "0",
    0x0A: "1",
    0xAD: "2",
    0x8F: "3",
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
    usage=f"python {fname} [output.csv] [port] [baud] [-d] [-h]",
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

arg_parser.add_argument(
    "-d",
    "--debug",
    action="store_true",
    default=False,
    help="Print also raw stream for debuging purpose",
)

args = arg_parser.parse_args()


class ParseSerial:
    """Parse data recived from UART
    split stream into frames[]: start from 0xFF, 18 bytes len
    """

    def __init__(self) -> None:
        self.time_fmt = "%H:%M:%S:%f"
        self.buffer = bytearray()
        self.frame = []
        self.t0 = int(time() * 1000)
        self.data_row = {
            "t_ms": 0,
            "value": "",
            "mode": "",
            "unit": "",
            "frame": "",
        }
        self.data = pd.DataFrame(columns=pd.Series(self.data_row.keys()))
        self.debug_col = len(self.data.columns)
        if not args.debug:
            self.debug_col -= 1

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
        self.data_row["unit"] = UNIT.get(
            self.frame[UNIT1] + self.frame[UNIT2], "unknown"
        )
        self.data_row["mode"] = MODE.get(self.frame[MODE1] + self.frame[MODE2], " ")
        self.decode_digit()
        self.data_row["frame"] = " ".join(hex(b) for b in self.frame)  # for debuging
        self.data_row["t_ms"] = int(time() * 1000 - self.t0)
        self.data.loc[len(self.data)] = self.data_row

    def decode_digit(self):
        """decode digits
        write digits as string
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
            self.data_row["value"] = "0L"
            return
        if "?" in val:
            self.data_row["value"] = "unknown"
            return
        self.data_row["value"] = "".join(val)

    def print(self):
        """print data
        10 last rows
        clearing screen after each print
        """
        txt = self.data.tail(10).iloc[:, 0 : self.debug_col].to_string(index=False)
        sys.stdout.write("\033[H\033[J")  # clear screen
        sys.stdout.write("Ctrl+C to exit\n")
        sys.stdout.write(txt + "\n")
        sys.stdout.flush()

    def __str__(self) -> str:
        """print whole dataframe"""
        sys.stdout.write("\033[H\033[J")  # clear screen
        return self.data.iloc[:, 0 : self.debug_col].to_string()

    def save_csv(self, file_name: str):
        """save data to file"""
        if self.data.empty:
            print("No data to save.")
        return self.data.iloc[:, 0 : self.debug_col].to_csv(file_name)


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
    while True:
        parse.parse(ser.read(FRAME_SIZE))
        parse.print()
except KeyboardInterrupt:
    print("caught Ctrl+C. Exit.")
    ser.close()
    if args.out_file:
        parse.save_csv(args.out_file)
        print(f"saved to file: {args.out_file}")
    else:
        print(parse)
        print("No destination file provided. Data not saved.")
    sys.exit(1)
