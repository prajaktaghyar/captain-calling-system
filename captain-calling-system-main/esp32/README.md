# ESP32 Table Calling Device (Arduino IDE — Plug-and-Play v2.0)

Flash the **exact same firmware** (`waiter_caller/waiter_caller.ino`) onto **every** ESP32 board — you do **not** need to edit `TABLE_NUMBER` per board anymore!

## How Admin Assigns Table Devices (No Coding Required)

1. Flash `waiter_caller.ino` with your restaurant Wi-Fi, `SERVER_HOST`, and `DEVICE_API_KEY` onto each ESP32.
2. Hand the powered boxes to the restaurant admin.
3. On the laptop, open **Admin Dashboard → Menu `☰` → Table Devices (ESP32)**.
4. Plug in any ESP32 box — it appears automatically with its unique **MAC address** and **Online** badge.
5. Press **any button** on the box in your hand → that box highlights live as **Just pressed!**.
6. Pick the Table (`T1`, `T2`, `T3`, …) from the dropdown and click **Save / Assign**.

*(To replace a broken box at Table 4 later, just plug in a spare box and assign it to `T4` — the old box is unlinked automatically!)*

## Wiring Table (ESP32 DevKit v1)

All push buttons use `INPUT_PULLUP` — connect **one leg to the GPIO pin** and **the other leg to GND** (no external resistors needed).

| Button | `request_type` | ESP32 GPIO | Status |
| ------ | -------------- | ---------- | ------ |
| Call Waiter | `call_waiter` | `GPIO 18` | Active |
| Menu | `menu` | `GPIO 19` | Active |
| Bill | `bill` | `GPIO 21` | Active |
| Water | `water` | `GPIO 22` | Active |
| Cleaning | `cleaning` | `GPIO 23` | Commented out — uncomment when wired |

### Optional Feedback Hardware (Next Iteration)
- **Status LED (Active Now):** Uses onboard `GPIO 2` (`USE_STATUS_LED = true`).
  - `1×` pulse → Request sent (`201`)
  - `2×` long pulse → Captain **accepted** your request
  - `2×` quick pulse → Same request already pending (`409`)
  - `3×` quick pulse → Box unassigned or error
- **Vibration Motor (Planned):** Reserved on `GPIO 25` (`USE_VIBRATION_MOTOR = false`).
  - **Important:** Do **not** drive a bare vibration motor directly from an ESP32 GPIO pin — use a vibration motor driver module or an NPN transistor (e.g., 2N2222) + flyback diode powered from 3.3V/5V.
- **24-LED NeoPixel Ring (Planned — Next Iteration):**
  - Suggested data pin: `GPIO 26`, 330 Ω series data resistor, 1000 µF capacitor across 5V/GND, common GND, `Adafruit NeoPixel` library.

## Setup Steps (Same Firmware for All Boards)

1. Ensure `DEVICE_API_KEY` is set in your backend `.env` (restart `uvicorn` if changed).
2. Copy `esp32/waiter_caller/secrets.example.h` → `esp32/waiter_caller/secrets.h`.
3. Fill in `WIFI_SSID`, `WIFI_PASSWORD`, `SERVER_HOST`, and `DEVICE_API_KEY` (no `TABLE_NUMBER` needed!).
4. Open `esp32/waiter_caller/waiter_caller.ino` in **Arduino IDE**, select your ESP32 board, and click **Upload** to every board.
5. Open **Serial Monitor** at `115200` baud to verify Wi-Fi connection and see the board's MAC ID (`Device ID (MAC)`).

## Test Plug-and-Play Without Hardware (PowerShell)

```powershell
$headers = @{ "X-Device-Key" = "YOUR_DEVICE_API_KEY" }
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/devices/heartbeat" -Headers $headers -ContentType "application/json" -Body '{"device_uid":"AA:BB:CC:DD:EE:01","firmware_version":"2.0"}'
```
Open `/admin/table_devices.html` and you will see `AA:BB:CC:DD:EE:01` waiting to be assigned to a table!
