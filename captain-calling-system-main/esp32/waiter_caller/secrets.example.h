// Copy this file to secrets.h in the same folder (esp32/waiter_caller/secrets.h).
// NEVER commit secrets.h to Git!

#ifndef SECRETS_H
#define SECRETS_H

// Local restaurant Wi-Fi credentials (2.4 GHz Wi-Fi)
const char* WIFI_SSID = "YOUR_WIFI_NAME";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Your Windows laptop's local IPv4 address (run `ipconfig` or start_server.bat)
const char* SERVER_HOST = "192.168.1.25";
const int SERVER_PORT = 8000;

// Must match DEVICE_API_KEY in your project's .env file
const char* DEVICE_API_KEY = "CHANGE_ME_TO_A_DEVICE_API_KEY";

// OPTIONAL (legacy v1 only): Firmware v2.0 uses the ESP32's built-in MAC address
// automatically, so you can flash the exact same file to every table board and
// assign tables from Admin -> Table Devices (ESP32)!
// const char* TABLE_NUMBER = "T1";

#endif
