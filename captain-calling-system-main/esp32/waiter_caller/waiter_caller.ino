/*
 * Restaurant Waiter Calling Device — ESP32 v2.0 (Plug-and-Play!)
 *
 * Flash the EXACT SAME firmware onto every ESP32 board!
 * You do NOT need to edit TABLE_NUMBER for each table anymore.
 *
 * How it works:
 *   1. On boot, this ESP32 reads its unique built-in MAC address (device_uid).
 *   2. It sends a heartbeat to POST /api/devices/heartbeat every 30 seconds
 *      (and every 3 seconds while waiting for a captain to accept).
 *   3. It appears automatically in Admin Dashboard -> Table Devices (ESP32).
 *   4. The restaurant admin presses any button on the box to highlight it,
 *      picks its Table (T1, T2, ...), and clicks Save / Assign.
 *
 * Setup:
 *   1. Copy secrets.example.h to secrets.h in this same folder.
 *   2. Fill in Wi-Fi name/password, laptop IP (SERVER_HOST), and DEVICE_API_KEY.
 *   3. Wire 4 push buttons between each GPIO pin below and GND (INPUT_PULLUP).
 *   4. Flash to EVERY ESP32 and open Serial Monitor at 115200 baud.
 *
 * No third-party Arduino libraries needed — uses built-in WiFi.h and HTTPClient.h.
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include "secrets.h"

const char* FIRMWARE_VERSION = "2.0";

// Optional feedback hardware (set to true when you wire a vibration motor module)
const bool USE_VIBRATION_MOTOR = false;
const int VIBRATION_PIN = 25;

// Optional onboard status LED (GPIO 2 on most ESP32 DevKit boards)
const bool USE_STATUS_LED = true;
const int STATUS_LED_PIN = 2;

struct ButtonConfig {
  uint8_t pin;
  const char* requestType;
  bool lastStableState;
  bool lastReading;
  unsigned long lastDebounceTime;
};

// Currently 4 push buttons wired to safe digital GPIOs (active LOW with INPUT_PULLUP).
// To add the 5th button ("cleaning") later, simply uncomment the last line.
ButtonConfig buttons[] = {
  {18, "call_waiter", HIGH, HIGH, 0},
  {19, "menu",        HIGH, HIGH, 0},
  {21, "bill",        HIGH, HIGH, 0},
  {22, "water",       HIGH, HIGH, 0},
  // {23, "cleaning", HIGH, HIGH, 0},
};

const size_t BUTTON_COUNT = sizeof(buttons) / sizeof(buttons[0]);
const unsigned long DEBOUNCE_MS = 50;

// Unique hardware ID (built-in ESP32 Wi-Fi MAC address, e.g., "A4:CF:12:34:56:78")
String deviceUid = "";
bool isAssignedToTable = false;
String assignedTableName = "";

// Heartbeat & status polling intervals
bool waitingForAccept = false;
unsigned long lastHeartbeatMs = 0;
const unsigned long IDLE_HEARTBEAT_INTERVAL_MS = 30000;
const unsigned long ACTIVE_POLL_INTERVAL_MS = 3000;

void pulseFeedback(int count, int durationMs) {
  for (int i = 0; i < count; i++) {
    if (USE_STATUS_LED) digitalWrite(STATUS_LED_PIN, HIGH);
    if (USE_VIBRATION_MOTOR) digitalWrite(VIBRATION_PIN, HIGH);
    delay(durationMs);
    if (USE_STATUS_LED) digitalWrite(STATUS_LED_PIN, LOW);
    if (USE_VIBRATION_MOTOR) digitalWrite(VIBRATION_PIN, LOW);
    if (i < count - 1) delay(120);
  }
}

void ensureWiFiConnected() {
  if (WiFi.status() == WL_CONNECTED) return;

  Serial.print("Connecting to Wi-Fi: ");
  Serial.println(WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  unsigned long startAttempt = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - startAttempt < 15000) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();

  if (WiFi.status() == WL_CONNECTED) {
    deviceUid = WiFi.macAddress();
    deviceUid.toUpperCase();
    Serial.print("Wi-Fi connected! ESP32 IP: ");
    Serial.print(WiFi.localIP());
    Serial.print(" | Device ID (MAC): ");
    Serial.println(deviceUid);
    pulseFeedback(1, 150);
  } else {
    Serial.println("Wi-Fi connection failed. Will retry automatically.");
  }
}

// Small helper to read a simple JSON string value (e.g., "table_number":"T1")
String extractJsonString(const String& json, const char* key) {
  String pattern = String("\"") + key + "\":\"";
  int start = json.indexOf(pattern);
  if (start < 0) return "";
  start += pattern.length();
  int end = json.indexOf("\"", start);
  if (end < 0) return "";
  return json.substring(start, end);
}

void sendHeartbeat() {
  ensureWiFiConnected();
  if (WiFi.status() != WL_CONNECTED || deviceUid.length() == 0) return;

  String url = String("http://") + SERVER_HOST + ":" + SERVER_PORT + "/api/devices/heartbeat";
  String payload = String("{\"device_uid\":\"") + deviceUid +
                   "\",\"firmware_version\":\"" + FIRMWARE_VERSION + "\"}";

  HTTPClient http;
  http.setTimeout(4000);
  http.begin(url);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Key", DEVICE_API_KEY);

  int statusCode = http.POST(payload);
  String body = http.getString();
  http.end();

  if (statusCode == 200) {
    bool nowAssigned = (body.indexOf("\"assigned\":true") >= 0);
    String tableNum = extractJsonString(body, "table_number");

    if (nowAssigned != isAssignedToTable || tableNum != assignedTableName) {
      isAssignedToTable = nowAssigned;
      assignedTableName = tableNum;
      if (isAssignedToTable) {
        Serial.print("Device assigned to Table: ");
        Serial.println(assignedTableName);
      } else {
        Serial.println("Device registered! Waiting for Admin to assign a table in Admin -> Table Devices.");
      }
    }

    if (waitingForAccept) {
      if (body.indexOf("\"latest_status\":\"accepted\"") >= 0) {
        Serial.println("Captain ACCEPTED your request!");
        waitingForAccept = false;
        // Double pulse so the guest knows a captain is on the way!
        pulseFeedback(2, 250);
      } else if (body.indexOf("\"has_active_request\":false") >= 0) {
        waitingForAccept = false;
      }
    }
  } else {
    Serial.print("Heartbeat HTTP ");
    Serial.print(statusCode);
    Serial.print(": ");
    Serial.println(body);
  }
}

void sendWaiterRequest(const char* requestType) {
  ensureWiFiConnected();
  if (WiFi.status() != WL_CONNECTED || deviceUid.length() == 0) {
    Serial.println("Cannot send request — Wi-Fi offline.");
    return;
  }

  String url = String("http://") + SERVER_HOST + ":" + SERVER_PORT + "/api/devices/call";
  String payload = String("{\"device_uid\":\"") + deviceUid +
                   "\",\"request_type\":\"" + requestType + "\"}";

  HTTPClient http;
  http.setTimeout(5000);
  http.begin(url);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Key", DEVICE_API_KEY);

  Serial.print("Sending POST ");
  Serial.print(url);
  Serial.print(" -> ");
  Serial.println(payload);

  int statusCode = http.POST(payload);
  String responseBody = http.getString();
  http.end();

  Serial.print("HTTP Status: ");
  Serial.print(statusCode);
  Serial.print(" | Response: ");
  Serial.println(responseBody);

  if (statusCode == 201) {
    // Request created and pushed live to Captain & Admin dashboards!
    waitingForAccept = true;
    lastHeartbeatMs = millis();
    pulseFeedback(1, 200);
  } else if (statusCode == 409) {
    if (responseBody.indexOf("not assigned") >= 0) {
      // Unassigned box: highlighted live in Admin -> Table Devices so admin can assign it!
      Serial.println("Tip: Open Admin -> Table Devices and assign this box to a table.");
      pulseFeedback(3, 80);
    } else {
      // Same request is already pending for this table — avoid spamming.
      waitingForAccept = true;
      lastHeartbeatMs = millis();
      pulseFeedback(2, 80);
    }
  } else {
    // Error (e.g., wrong X-Device-Key or server unreachable).
    pulseFeedback(3, 80);
  }
}

void setup() {
  Serial.begin(115200);
  delay(200);
  Serial.println();
  Serial.println("=== ESP32 Waiter Caller v2.0 (Plug-and-Play) ===");

  if (USE_STATUS_LED) {
    pinMode(STATUS_LED_PIN, OUTPUT);
    digitalWrite(STATUS_LED_PIN, LOW);
  }
  if (USE_VIBRATION_MOTOR) {
    pinMode(VIBRATION_PIN, OUTPUT);
    digitalWrite(VIBRATION_PIN, LOW);
  }

  for (size_t i = 0; i < BUTTON_COUNT; i++) {
    pinMode(buttons[i].pin, INPUT_PULLUP);
  }

  ensureWiFiConnected();
  sendHeartbeat();
  lastHeartbeatMs = millis();
}

void loop() {
  unsigned long now = millis();

  for (size_t i = 0; i < BUTTON_COUNT; i++) {
    bool reading = digitalRead(buttons[i].pin);

    if (reading != buttons[i].lastReading) {
      buttons[i].lastDebounceTime = now;
      buttons[i].lastReading = reading;
    }

    if ((now - buttons[i].lastDebounceTime) > DEBOUNCE_MS) {
      if (reading != buttons[i].lastStableState) {
        buttons[i].lastStableState = reading;
        // Button pressed (active LOW with INPUT_PULLUP)
        if (buttons[i].lastStableState == LOW) {
          Serial.print("Button pressed: ");
          Serial.println(buttons[i].requestType);
          sendWaiterRequest(buttons[i].requestType);
        }
      }
    }
  }

  unsigned long interval = waitingForAccept ? ACTIVE_POLL_INTERVAL_MS : IDLE_HEARTBEAT_INTERVAL_MS;
  if (now - lastHeartbeatMs >= interval) {
    lastHeartbeatMs = now;
    sendHeartbeat();
  }
}
