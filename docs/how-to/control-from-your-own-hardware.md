# Control the panel from your own hardware

This guide shows how to switch the panel from a microcontroller, a computer, or a shell, without
the driver in this repository. The example is a brake light: the panel turns red while a switch is
closed and returns to its normal picture by itself when the sender stops, loses power, or leaves
the network.

Every command is one UDP datagram to `192.168.43.1`, port 9090. The complete list is in the
[protocol reference](../reference/protocol.md).

> **Test status.** The packet format was tested with the simulator of this repository and with the
> driver on one backpack. The sketch below was compiled on a computer with stand-ins for the
> Arduino functions, and the simulator accepted its datagrams. It was **not** compiled with the
> ESP32 toolchain and **not** run on a microcontroller. The Python script and the shell command
> ran against the simulator.

## Before you begin

- The custom firmware runs on the backpack. See [Get started](../getting-started.md) or
  [Install the firmware](install-the-firmware.md).
- You know the name and the password of the backpack's Wi-Fi network: `LEDPACK-` plus four
  hexadecimal digits, and `12345678`, until you change them. Change the password before you use
  the backpack outside: everybody who knows it can send every command.
- Your device has a 2.4 GHz Wi-Fi radio and joins that network as a station. The firmware has no
  wired control input, and connector J5 is not used.

> **Warning:** A panel on your back does not replace a brake light that your traffic rules
> require. UDP datagrams can get lost and the radio link can fail. Treat the panel as an addition.

## Choose the command

| Goal | Command | How it ends |
|---|---|---|
| One color | FILL, repeated | Automatically after the TTL, or with STOP |
| A still picture from the library | PLAY, repeated | Automatically after the TTL, or with STOP |
| An animation from the library | One PLAY with the loop flag and TTL 0, with a reply | Only with STOP or another command |
| A picture that your device computes | LIVE | Automatically after the TTL, or with STOP |

The TTL (time to live) is the number of milliseconds after which the backpack ends an override
that nothing renewed. Then the base item comes back.

Do not repeat PLAY to keep an animation alive: every PLAY starts the item from its first frame.

## Choose the interval and the TTL

1. Repeat the command every 100 ms while the condition holds.
2. Set the TTL to 400 ms. Two datagrams in a row can then get lost. The third one still arrives
   before the TTL ends.
3. Set the no-reply flag (bit 0 of byte 3). The next datagram repeats the order anyway, and
   without replies the Wi-Fi module has less to send.
4. Send STOP once when the condition ends. If the STOP gets lost, the TTL ends the override.

| Interval | TTL | Datagrams in a row that can get lost | Longest red after the sender dies |
|---|---|---|---|
| 100 ms | 300 ms | 1 | 0.3 s |
| 100 ms | 400 ms | 2 | 0.4 s |
| 200 ms | 1,000 ms | 3 | 1.0 s |

These values are Computed. For *k* lost datagrams, (*k* + 1) × interval must be shorter than the
TTL. With equality, the panel can show the base item for a moment.

Stay at or below about 20 small datagrams per second: the Wi-Fi module already lost 256-byte
datagrams at about 40 per second (Verified). A FILL every 100 ms uses little of the link: the module
needs roughly 9 ms for each one (Computed, see
[The Wi-Fi link](../explanation/wifi-link.md#throughput-ceiling)).

## Send from an ESP32 (Arduino)

1. Connect the switch between GPIO 4 and GND. The sketch uses the internal pull-up resistor.

   > **Caution:** An ESP32 pin accepts 3.3 V at most. Do not connect a brake wire of an e-bike or
   > a motorcycle directly: use an optocoupler or a relay contact.

2. Install the ESP32 board support ("esp32" by Espressif) in the Arduino IDE. The sketch needs no
   other library.

3. Create a sketch with this content, and enter your network name and password:

   ```cpp
   // Brake light for the LED backpack with the custom firmware (UDP, port 9090).
   // Switch between BRAKE_PIN and GND: closed = red panel, open = normal picture.
   #include <WiFi.h>
   #include <WiFiUdp.h>

   const char *SSID = "LEDPACK-1A2B";      // your network name
   const char *PASSWORD = "12345678";      // your password
   const IPAddress BACKPACK(192, 168, 43, 1);
   const uint16_t PORT = 9090;

   const int BRAKE_PIN = 4;
   const uint32_t REPEAT_MS = 100;         // renew the red this often
   const uint16_t TTL_MS = 400;            // the panel goes back this long after the last one

   const uint8_t CMD_FILL = 0x03;
   const uint8_t CMD_STOP = 0x06;
   const uint8_t NO_REPLY = 0x01;

   WiFiUDP udp;
   uint16_t sequence = 0;
   bool braking = false;
   uint32_t lastSent = 0;

   // CRC-16/CCITT-FALSE: polynomial 0x1021, start 0xFFFF
   uint16_t crc16(const uint8_t *p, size_t n) {
     uint16_t crc = 0xFFFF;
     while (n--) {
       crc ^= (uint16_t)(*p++ << 8);
       for (int bit = 0; bit < 8; bit++)
         crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x1021) : (uint16_t)(crc << 1);
     }
     return crc;
   }

   // 'L' 'P' command flags sequence:u16 length:u16 payload crc:u16, little-endian
   bool sendCommand(uint8_t command, const uint8_t *payload, uint16_t length) {
     uint8_t d[32];
     if (length + 10u > sizeof d)
       return false;
     sequence++;
     d[0] = 'L';
     d[1] = 'P';
     d[2] = command;
     d[3] = NO_REPLY;
     d[4] = (uint8_t)sequence;
     d[5] = (uint8_t)(sequence >> 8);
     d[6] = (uint8_t)length;
     d[7] = (uint8_t)(length >> 8);
     for (uint16_t i = 0; i < length; i++)
       d[8 + i] = payload[i];
     const uint16_t crc = crc16(d, 8 + length);
     d[8 + length] = (uint8_t)crc;
     d[9 + length] = (uint8_t)(crc >> 8);
     return udp.beginPacket(BACKPACK, PORT) && udp.write(d, 10 + length) == 10u + length &&
            udp.endPacket();
   }

   // brightness 0 = the global brightness of the backpack
   void sendFill(uint8_t r, uint8_t g, uint8_t b, uint8_t brightness, uint16_t ttl) {
     const uint8_t p[6] = {r, g, b, brightness, (uint8_t)ttl, (uint8_t)(ttl >> 8)};
     sendCommand(CMD_FILL, p, sizeof p);
   }

   void setup() {
     pinMode(BRAKE_PIN, INPUT_PULLUP);
     WiFi.mode(WIFI_STA);
     WiFi.setAutoReconnect(true);
     WiFi.begin(SSID, PASSWORD);
     udp.begin(9090);                      // local port
   }

   void loop() {
     const bool pressed = digitalRead(BRAKE_PIN) == LOW;
     const uint32_t now = millis();
     if (WiFi.status() != WL_CONNECTED) {
       braking = false;                    // start again as soon as the network is back
     } else {
       if (pressed && (!braking || now - lastSent >= REPEAT_MS)) {
         sendFill(255, 0, 0, 255, TTL_MS);
         lastSent = now;
       } else if (!pressed && braking) {
         sendCommand(CMD_STOP, nullptr, 0);
       }
       braking = pressed;
     }
     delay(10);                            // also keeps contact bounce from sending bursts
   }
   ```

4. Upload the sketch, switch the backpack on, and wait until the ESP32 has joined the network.

5. Close the switch. The panel turns red. Open it. The base item comes back.

If the ESP32 does not join the network, check the name and the password first, then see
[Troubleshooting](troubleshooting.md).

### Show a stored picture instead of a color

1. Save the picture and note the item number that the driver prints:

   ```bash
   python3 driver/ledfw.py put brake.png --name brake
   ```

2. Add this function to the sketch and call it in place of `sendFill`, for example
   `sendPlay(3, TTL_MS, 255)` for item 3:

   ```cpp
   // a still picture from the library; brightness 0 = the global brightness of the backpack
   void sendPlay(uint16_t item, uint16_t ttl, uint8_t brightness) {
     const uint8_t p[6] = {(uint8_t)item, (uint8_t)(item >> 8), (uint8_t)ttl, (uint8_t)(ttl >> 8),
                           brightness, 0};
     sendCommand(0x05, p, sizeof p);
   }
   ```

### Send constant datagrams without a CRC routine

With the no-reply flag the sequence number may stay the same, so a small controller can store
complete datagrams as constants:

| Datagram | Bytes |
|---|---|
| FILL red, brightness 255, TTL 400 ms, no reply | `4c 50 03 01 00 00 06 00 ff 00 00 ff 90 01 74 16` |
| STOP, no reply | `4c 50 06 01 00 00 00 00 7e 1b` |

Do not do this with requests that ask for a reply. The backpack takes a second request with the
same sender, sequence number, and command for a repetition: it answers again, but does not carry
it out and does not renew the TTL. See [Repeat rule](../reference/protocol.md#repeat-rule).

## Send from Python

This script needs no part of this repository. It reads the state of the backpack, shows the brake
light for 3 seconds, and goes back.

1. Join the backpack's Wi-Fi network with the computer.

2. Save the script as `brake.py`:

   ```python
   #!/usr/bin/env python3
   """Brake light demo for the LED backpack.  Usage: brake.py [address] [port]"""
   import binascii
   import random
   import socket
   import struct
   import sys
   import time

   ADDRESS = (sys.argv[1] if len(sys.argv) > 1 else "192.168.43.1",
              int(sys.argv[2]) if len(sys.argv) > 2 else 9090)
   INFO, FILL, STOP = 0x01, 0x03, 0x06
   NO_REPLY = 1

   sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
   sequence = random.randrange(0x10000)


   def datagram(command, payload=b"", flags=0):
       global sequence
       sequence = (sequence + 1) & 0xFFFF
       d = struct.pack("<2sBBHH", b"LP", command, flags, sequence, len(payload)) + payload
       return d + struct.pack("<H", binascii.crc_hqx(d, 0xFFFF))


   def send(command, payload=b""):
       """One datagram without a reply."""
       sock.sendto(datagram(command, payload, NO_REPLY), ADDRESS)


   def request(command, payload=b""):
       """Sends the same datagram again until its reply comes; returns the reply payload."""
       d = datagram(command, payload)
       for wait in (0.3, 0.6, 1.2, 2.0, 2.0):
           sock.sendto(d, ADDRESS)
           end = time.monotonic() + wait
           while (left := end - time.monotonic()) > 0:
               sock.settimeout(left)
               try:
                   r = sock.recv(2048)
               except socket.timeout:
                   break
               if len(r) >= 10 and r[2] == command | 0x80 and r[4:6] == d[4:6] and \
                       binascii.crc_hqx(r[:-2], 0xFFFF) == struct.unpack("<H", r[-2:])[0]:
                   if r[3]:
                       raise RuntimeError(f"the backpack answered with status {r[3]}")
                   return r[8:-2]
       raise TimeoutError("no answer; is this computer on the backpack's Wi-Fi?")


   version, _, mode, uptime, hz = struct.unpack_from("<HBBIH", request(INFO))
   print(f"firmware {version >> 8}.{version & 255}, up {uptime // 1000} s, {hz / 10:.0f} Hz")

   end = time.monotonic() + 3
   while time.monotonic() < end:  # the brake is pressed
       send(FILL, struct.pack("<4BH", 255, 0, 0, 255, 400))  # r g b brightness ttl
       time.sleep(0.1)
   request(STOP)
   ```

3. Run it:

   ```bash
   python3 brake.py
   ```

For pictures, animations, and the library, import the driver instead of writing your own encoder.
See [Use the driver](use-the-driver.md).

## Send from a shell

This command needs `bash` or `zsh`, and `nc`. It sends one ready datagram: the panel is red for 2
seconds. The output is the reply of the backpack.

```bash
printf '\x4c\x50\x03\x00\x01\x00\x06\x00\xff\x00\x00\xff\xd0\x07\x72\xcc' | nc -u -w1 192.168.43.1 9090 | xxd -p
```

Expected output:

```text
4c50830001000000ba50
```

The fourth byte is the status: `00` means OK. No output means that no reply arrived.

## Send pictures from your own device

1. Encode the picture with the [ops codec](../reference/data-formats.md#image-data-ops). Split it
   into LIVE datagrams that each cover different rows, because datagrams can arrive in another
   order.
2. Keep each datagram at or below 1,100 B.
3. Ask for replies and keep at most two requests in flight. With more, the Wi-Fi module drops
   datagrams.
4. If a reply does not come within 0.3 s, send the oldest unanswered datagram again without
   changing it.

| What you send | Rate to expect | Status |
|---|---|---|
| Small changes, one datagram per frame | 28-32 frames/s | Verified |
| Every pixel changes, 5 datagrams (5,280 B) per frame | 4.1-4.4 frames/s | Verified |
| Datagrams of 1 KB without replies, no loss | About 22 kB/s | Verified |

The rates were measured with builds that ran from SRAM, not with the installed firmware at its
default display timing.

For a fast animation, store it once with `put` and start it with PLAY. Playback from the library
does not use the Wi-Fi link.

## Test without the backpack

The simulator runs the same protocol, library, and playback code on your computer.

1. Build and start it from the repository root:

   ```bash
   cc -O1 -o /tmp/ledsim firmware/sim.c firmware/store.c firmware/play.c firmware/proto.c
   /tmp/ledsim 9090 /tmp/ledsim_flash.bin /tmp/ledsim_frame.ppm
   ```

2. In a second terminal, run your program against `127.0.0.1`:

   ```bash
   python3 brake.py 127.0.0.1
   ```

3. Open `/tmp/ledsim_frame.ppm` to see the panel. The simulator writes the file after each change.

The simulator listens on `127.0.0.1` only, so it tests programs on the same computer. It does not
model the Wi-Fi module: no loss, no delay, and no limit on the datagram rate.

## Rules for several senders

- There is one override at a time. A new FILL, PLAY, or LIVE replaces the previous one, whoever
  sent it. There are no priorities.
- STOP ends the override of every sender.
- The backpack tells senders apart by IP address and UDP port, and answers to the address and port
  that the request came from. Senders on different devices can use the same port number.
- The number of stations that the access point accepts at the same time is not known.

## See also

- [Protocol reference](../reference/protocol.md)
- [Data formats](../reference/data-formats.md)
- [The Wi-Fi link](../explanation/wifi-link.md)
- [Use the driver](use-the-driver.md)
