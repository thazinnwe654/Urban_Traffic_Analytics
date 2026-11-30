// Urban Traffic Analytics — miniature traffic-kit firmware (ESP32 / Arduino core)
//
// Sensors
//   IR break-beam / light gate  GPIO 27 (digital out)  -> cumulative vehicle count
//   HC-SR04 ultrasonic         trig 32, echo 33        -> stop-bar presence 0/1
//                              (NOTE: put a 1k/2k divider on echo, HC-SR04 is 5V)
//   DS18B20 thermometer        GPIO 4 + 4.7k pullup    -> temperature (OneWire)
//
// Actuators (traffic-light LEDs, active-HIGH, use 220R resistors)
//   gate signal    R 16  Y 17  G 18
//   north signal   R 19  Y 21  G 22
//   center signal  R 23  Y 25  G 26
//
// Data flow (1 Hz)
//   POST http://<laptop>:8050/api/live/ingest   header: X-Device-Key: <key>
//   body:   {"device_id":"esp32-kit","ir_total":N,"ultrasonic":0,"temp_c":24.5}
//   reply:  {"signals":{"gate":{"state":"green","green":12,...},...},...}
//   -> LEDs mirror the server state; "green" carries the dial setting so the
//      laptop-side dials re-sync the kit (and vice versa the kit follows).
//
// Get the device key: GET /api/admin/users (admin token) is NOT it —
// use GET /api/live/device-key with an admin JWT, printed once at server start.

#include <WiFi.h>
#include <HTTPClient.h>
#include <Arduino.h>
#include <OneWire.h>
#include <DallasTemperature.h>

// ---- user settings ----
const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";
const char* SERVER    = "http://192.168.1.10:8050";  // laptop IP running uvicorn
const char* DEVICE_KEY = "paste-device-key-here";
const char* DEVICE_ID  = "esp32-kit";

// ---- pins ----
#define PIN_IR        27
#define PIN_TRIG      32
#define PIN_ECHO      33
#define PIN_ONEWIRE    4

struct SignalPins { const char* id; int r, y, g; };
SignalPins SIGNALS[] = {
  {"gate",   16, 17, 18},
  {"north",  19, 21, 22},
  {"center", 23, 25, 26},
};
const int N_SIGNALS = sizeof(SIGNALS) / sizeof(SIGNALS[0]);

// ---- state ----
volatile unsigned long irCount = 0;
OneWire oneWire(PIN_ONEWIRE);
DallasTemperature dallas(&oneWire);
float lastTemp = NAN;
unsigned long lastPost = 0;
unsigned long lastUltrasonic = 0;
int stopbarPresent = 0;

void IRAM_ATTR irBreak() { irCount++; }

// ---- helpers: minimal JSON field extraction from the reply ----
String jsonStringValue(const String& src, int from, const String& key) {
  int k = src.indexOf("\"" + key + "\"", from);
  if (k < 0) return "";
  int colon = src.indexOf(':', k);
  int q1 = src.indexOf('"', colon);
  if (q1 < 0) return "";
  int q2 = src.indexOf('"', q1 + 1);
  if (q2 < 0) return "";
  return src.substring(q1 + 1, q2);
}

long jsonNumberValue(const String& src, int from, const String& key) {
  int k = src.indexOf("\"" + key + "\"", from);
  if (k < 0) return -1;
  int colon = src.indexOf(':', k);
  if (colon < 0) return -1;
  int i = colon + 1;
  while (i < (int)src.length() && (src[i] == ' ')) i++;
  long val = 0; bool neg = false;
  if (i < (int)src.length() && src[i] == '-') { neg = true; i++; }
  bool any = false;
  while (i < (int)src.length() && isDigit(src[i])) { val = val * 10 + (src[i] - '0'); i++; any = true; }
  if (!any) return -1;
  return neg ? -val : val;
}

void setLamps(const SignalPins& sp, const String& state) {
  digitalWrite(sp.r, state == "red"   ? HIGH : LOW);
  digitalWrite(sp.y, state == "yellow"? HIGH : LOW);
  digitalWrite(sp.g, state == "green" ? HIGH : LOW);
}

float readTempC() {
  dallas.requestTemperatures();
  float t = dallas.getTempCByIndex(0);
  if (t == DEVICE_DISCONNECTED_C || t < -40 || t > 85) return isnan(lastTemp) ? 24.5 : lastTemp;
  return t;
}

int readStopbar() {
  digitalWrite(PIN_TRIG, LOW); delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH); delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  long duration = pulseIn(PIN_ECHO, HIGH, 25000UL);
  if (duration == 0) return stopbarPresent;               // timeout: keep last
  int cm = duration / 58;
  return (cm > 0 && cm < 60) ? 1 : 0;                     // vehicle within 60 cm of the stop bar
}

void syncFromReply(const String& body) {
  // body looks like: {"ok":true,"signals":{"gate":{...},"north":{...},"center":{...}},"primary":...}
  int sigRoot = body.indexOf("\"signals\"");
  if (sigRoot < 0) return;
  for (int i = 0; i < N_SIGNALS; i++) {
    int s = body.indexOf(String("\"") + SIGNALS[i].id + "\"", sigRoot);
    if (s < 0) continue;
    String state = jsonStringValue(body, s, "state");
    if (state.length()) setLamps(SIGNALS[i], state);
    long green = jsonNumberValue(body, s, "green");
    // green arrives every second; nothing persistent to store (dial is server-side)
    (void)green;
  }
}

void setup() {
  Serial.begin(115200);
  for (int i = 0; i < N_SIGNALS; i++) {
    pinMode(SIGNALS[i].r, OUTPUT);
    pinMode(SIGNALS[i].y, OUTPUT);
    pinMode(SIGNALS[i].g, OUTPUT);
  }
  pinMode(PIN_IR, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_IR), irBreak, RISING);
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);
  dallas.begin();

  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.printf("Connecting to %s", WIFI_SSID);
  while (WiFi.status() != WL_CONNECTED) { delay(300); Serial.print("."); }
  Serial.printf("\nConnected, IP=%s\n", WiFi.localIP().toString().c_str());
}

void loop() {
  unsigned long now = millis();

  if (now - lastUltrasonic >= 250) {
    lastUltrasonic = now;
    stopbarPresent = readStopbar();
    float t = readTempC();
    if (!isnan(t)) lastTemp = t;
  }

  if (now - lastPost >= 1000 && WiFi.status() == WL_CONNECTED) {
    lastPost = now;
    float temp = isnan(lastTemp) ? 24.5 : lastTemp;
    String body = String("{\"device_id\":\"") + DEVICE_ID +
                  "\",\"ir_total\":" + String((unsigned long)irCount) +
                  ",\"ultrasonic\":" + String(stopbarPresent) +
                  ",\"temp_c\":" + String(temp, 1) + "}";

    HTTPClient http;
    http.begin(String(SERVER) + "/api/live/ingest");
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Key", DEVICE_KEY);
    http.setTimeout(1500);
    int code = http.POST(body);
    if (code == 200) {
      syncFromReply(http.getString());
    } else if (code == 401) {
      Serial.println("INGEST 401 — check DEVICE_KEY (GET /api/live/device-key as admin)");
    } else {
      Serial.printf("INGEST failed: %d\n", code);
    }
    http.end();

    Serial.printf("ir=%lu stopbar=%d temp=%.1f\n", (unsigned long)irCount, stopbarPresent, temp);
  }
}
