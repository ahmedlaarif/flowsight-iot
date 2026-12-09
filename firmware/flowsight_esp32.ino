/*
 * ============================================================================
 *  FlowSight — Smart IV Drip Monitoring & Prediction IoT Firmware (ESP32)
 * ============================================================================
 *
 *  Features:
 *    - Dual-sensor support via compile-time flags:
 *        * Gravimetric: HX711 24-bit Load Cell ADC (tracks remaining IV bag mL)
 *        * Optical:     IR Drop Counter via hardware interrupt (tracks live drops)
 *    - Wi-Fi auto-reconnect & HTTP POST JSON telemetry to FastAPI backend
 *    - Thread-safe ISR drop counter with debounce (prevents drop bounce)
 *    - Local LED / optional buzzer feedback on network or clinical alert state
 *
 *  ESP32 Pinout Wiring Guide:
 *    +---------------------+-------------+-----------------------------------+
 *    | Peripheral          | ESP32 GPIO  | Notes                             |
 *    +---------------------+-------------+-----------------------------------+
 *    | HX711 DOUT (DT)     | GPIO 16     | 3.3V logic                        |
 *    | HX711 SCK           | GPIO 4      | Clock                             |
 *    | IR Optical OUT      | GPIO 27     | Hardware interrupt (FALLING edge) |
 *    | Tare Pushbutton     | GPIO 14     | Active LOW (internal pull-up)     |
 *    | Status LED          | GPIO 2      | Built-in ESP32 blue LED           |
 *    | Optional Buzzer     | GPIO 25     | Active 3.3V buzzer (optional)     |
 *    +---------------------+-------------+-----------------------------------+
 *
 *  Libraries Required (Arduino Library Manager / PlatformIO):
 *    - WiFi.h & HTTPClient.h (built into ESP32 Arduino Core)
 *    - HX711 by Bogdan Necula (only required when ENABLE_LOAD_CELL == 1)
 *
 *  Calibration Notes (HX711):
 *    1. Hang an empty IV hook/hanger and press the Tare button (or reboot).
 *    2. Hang a known 500 g reference weight (approx. 500 mL saline bag).
 *    3. Adjust LOAD_CELL_CALIBRATION_FACTOR until Serial Monitor reads 500.0 mL.
 * ============================================================================
 */

#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>

// ============================================================================
//  1. SENSOR FEATURE FLAGS (Set to 1 to enable, 0 to disable)
//     Default: Load Cell (HX711) enabled as primary sensor;
//              IR Drop Counter disabled (optional hardware add-on).
// ============================================================================
#define ENABLE_LOAD_CELL        1   // Primary sensor: Gravimetric HX711 Load Cell (DEFAULT ON)
#define ENABLE_IR_SENSOR        0   // Optional toggle: Optical IR Break-Beam Drop Counter (DEFAULT OFF)
#define ENABLE_LOCAL_BUZZER     0   // Optional toggle: Active 3.3V alert buzzer

#if !ENABLE_LOAD_CELL && !ENABLE_IR_SENSOR
  #error "At least one of ENABLE_LOAD_CELL or ENABLE_IR_SENSOR must be set to 1."
#endif

#if ENABLE_LOAD_CELL
  #include "HX711.h"
#endif

// ============================================================================
//  2. NETWORK & DEVICE CONFIGURATION (Loaded from gitignored secrets.h)
//     Copy `firmware/secrets.h.example` to `firmware/secrets.h` before building.
// ============================================================================
#if __has_include("secrets.h")
  #include "secrets.h"
#else
  #error "Missing firmware/secrets.h! Copy firmware/secrets.h.example to firmware/secrets.h and fill in your Wi-Fi & server settings."
#endif

static const uint32_t TELEMETRY_INTERVAL_MS = 2000;  // Send telemetry every 2 seconds
static const uint32_t WIFI_RETRY_MS         = 5000;

// ============================================================================
//  3. HARDWARE PIN DEFINITIONS & CALIBRATION CONSTANTS
// ============================================================================
static const int PIN_HX711_DOUT          = 16;
static const int PIN_HX711_SCK           = 4;
static const int PIN_IR_DROP_SENSOR      = 27;
static const int PIN_TARE_BUTTON         = 14;
static const int PIN_STATUS_LED          = 2;
static const int PIN_BUZZER              = 25;

// Adjust for your specific 1 kg / 5 kg load cell (raw ADC counts per gram/mL)
static const float LOAD_CELL_CALIBRATION_FACTOR = 420.0f;
static const float FLUID_DENSITY_G_PER_ML       = 1.005f;  // 0.9% Normal Saline ~1.005 g/mL
static const float EMPTY_BAG_WEIGHT_G           = 18.0f;   // Typical empty plastic IV bag mass (g)
static const int   HX711_SAMPLE_AVG             = 5;

// Optical IR drop debounce (35 ms = max ~1700 drops/min, blocks double-triggers)
static const uint32_t IR_DEBOUNCE_US            = 35000;

// ============================================================================
//  4. RUNTIME STATE & ISR
// ============================================================================
#if ENABLE_LOAD_CELL
HX711 scale;
float lastKnownWeightMl = 0.0f;
#endif

#if ENABLE_IR_SENSOR
portMUX_TYPE dropMux = portMUX_INITIALIZER_UNLOCKED;
volatile uint32_t isrDropCount = 0;
volatile uint32_t lastDropMicros = 0;

void IRAM_ATTR onIrDropDetected() {
  uint32_t nowUs = micros();
  if ((uint32_t)(nowUs - lastDropMicros) >= IR_DEBOUNCE_US) {
    portENTER_CRITICAL_ISR(&dropMux);
    isrDropCount++;
    lastDropMicros = nowUs;
    portEXIT_CRITICAL_ISR(&dropMux);
  }
}

uint32_t consumeDropCount() {
  uint32_t count = 0;
  portENTER_CRITICAL(&dropMux);
  count = isrDropCount;
  isrDropCount = 0;
  portEXIT_CRITICAL(&dropMux);
  return count;
}
#endif

uint32_t lastTelemetryMs = 0;
uint32_t lastWifiCheckMs = 0;
bool remoteAlertActive = false;

// ============================================================================
//  5. HELPER FUNCTIONS
// ============================================================================
void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) {
    return;
  }
  Serial.printf("[WiFi] Connecting to %s", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  uint8_t attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < 20) {
    delay(250);
    Serial.print(".");
    digitalWrite(PIN_STATUS_LED, !digitalRead(PIN_STATUS_LED));
    attempts++;
  }
  Serial.println();

  if (WiFi.status() == WL_CONNECTED) {
    digitalWrite(PIN_STATUS_LED, HIGH);
    Serial.printf("[WiFi] Connected! IP: %s\n", WiFi.localIP().toString().c_str());
  } else {
    digitalWrite(PIN_STATUS_LED, LOW);
    Serial.println("[WiFi] Connection failed; will retry in background.");
  }
}

#if ENABLE_LOAD_CELL
float readRemainingVolumeMl() {
  if (!scale.is_ready()) {
    return lastKnownWeightMl;
  }
  float grossGrams = scale.get_units(HX711_SAMPLE_AVG);
  float netFluidGrams = grossGrams - EMPTY_BAG_WEIGHT_G;
  float volumeMl = netFluidGrams / FLUID_DENSITY_G_PER_ML;
  if (volumeMl < 0.0f) {
    volumeMl = 0.0f;
  }
  lastKnownWeightMl = volumeMl;
  return volumeMl;
}
#endif

void updateAlertFeedback(bool isAlert) {
  remoteAlertActive = isAlert;
#if ENABLE_LOCAL_BUZZER
  digitalWrite(PIN_BUZZER, isAlert ? HIGH : LOW);
#endif
  if (isAlert) {
    // Quick triple blink on status LED
    for (int i = 0; i < 3; i++) {
      digitalWrite(PIN_STATUS_LED, LOW);
      delay(60);
      digitalWrite(PIN_STATUS_LED, HIGH);
      delay(60);
    }
  }
}

void sendTelemetryPacket(uint32_t actualIntervalMs) {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[Telemetry] Skipped — WiFi disconnected.");
    return;
  }

  // Build JSON payload dynamically based on enabled sensors
  char jsonPayload[256];

#if ENABLE_LOAD_CELL && ENABLE_IR_SENSOR
  float weightMl = readRemainingVolumeMl();
  uint32_t drops = consumeDropCount();
  snprintf(
      jsonPayload,
      sizeof(jsonPayload),
      "{\"device_id\":\"%s\",\"bed_id\":\"%s\",\"weight_ml\":%.2f,\"drop_count\":%lu,\"interval_ms\":%lu}",
      DEVICE_ID,
      BED_ID,
      weightMl,
      (unsigned long)drops,
      (unsigned long)actualIntervalMs
  );
#elif ENABLE_LOAD_CELL
  float weightMl = readRemainingVolumeMl();
  snprintf(
      jsonPayload,
      sizeof(jsonPayload),
      "{\"device_id\":\"%s\",\"bed_id\":\"%s\",\"weight_ml\":%.2f,\"interval_ms\":%lu}",
      DEVICE_ID,
      BED_ID,
      weightMl,
      (unsigned long)actualIntervalMs
  );
#elif ENABLE_IR_SENSOR
  uint32_t drops = consumeDropCount();
  snprintf(
      jsonPayload,
      sizeof(jsonPayload),
      "{\"device_id\":\"%s\",\"bed_id\":\"%s\",\"drop_count\":%lu,\"interval_ms\":%lu}",
      DEVICE_ID,
      BED_ID,
      (unsigned long)drops,
      (unsigned long)actualIntervalMs
  );
#endif

  HTTPClient http;
  http.setTimeout(3500);
  http.begin(TELEMETRY_ENDPOINT);
  http.addHeader("Content-Type", "application/json");

  int httpCode = http.POST(jsonPayload);
  if (httpCode > 0) {
    String response = http.getString();
    Serial.printf("[Telemetry] POST %d | %s\n", httpCode, jsonPayload);

    // Light local alert indicator if backend reports Alert status
    bool hasAlert = (response.indexOf("\"status\":\"Alert\"") != -1);
    updateAlertFeedback(hasAlert);
  } else {
    Serial.printf("[Telemetry] HTTP POST failed: %s\n", http.errorToString(httpCode).c_str());
  }

  http.end();
}

// ============================================================================
//  6. ARDUINO SETUP & MAIN LOOP
// ============================================================================
void setup() {
  Serial.begin(115200);
  delay(200);
  Serial.println("\n=== FlowSight ESP32 IV Drip Monitor Booting ===");

  pinMode(PIN_STATUS_LED, OUTPUT);
  digitalWrite(PIN_STATUS_LED, LOW);

#if ENABLE_LOCAL_BUZZER
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);
#endif

  pinMode(PIN_TARE_BUTTON, INPUT_PULLUP);

#if ENABLE_LOAD_CELL
  Serial.println("[HX711] Initializing load cell...");
  scale.begin(PIN_HX711_DOUT, PIN_HX711_SCK);
  scale.set_scale(LOAD_CELL_CALIBRATION_FACTOR);
  scale.tare(10);
  Serial.println("[HX711] Load cell ready & tared.");
#endif

#if ENABLE_IR_SENSOR
  Serial.println("[IR] Attaching drop interrupt on GPIO " + String(PIN_IR_DROP_SENSOR));
  pinMode(PIN_IR_DROP_SENSOR, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_IR_DROP_SENSOR), onIrDropDetected, FALLING);
#endif

  connectWiFi();
  lastTelemetryMs = millis();
  lastWifiCheckMs = millis();
}

void loop() {
  uint32_t nowMs = millis();

  // Optional manual tare button (hold briefly to zero empty hook)
#if ENABLE_LOAD_CELL
  if (digitalRead(PIN_TARE_BUTTON) == LOW) {
    delay(50);
    if (digitalRead(PIN_TARE_BUTTON) == LOW) {
      Serial.println("[HX711] Manual tare requested...");
      scale.tare(10);
      Serial.println("[HX711] Tare complete.");
      delay(400);
    }
  }
#endif

  // Maintain Wi-Fi connection
  if (WiFi.status() != WL_CONNECTED && (nowMs - lastWifiCheckMs >= WIFI_RETRY_MS)) {
    lastWifiCheckMs = nowMs;
    connectWiFi();
  }

  // Periodic telemetry broadcast
  if (nowMs - lastTelemetryMs >= TELEMETRY_INTERVAL_MS) {
    uint32_t actualInterval = nowMs - lastTelemetryMs;
    lastTelemetryMs = nowMs;
    sendTelemetryPacket(actualInterval);
  }
}
