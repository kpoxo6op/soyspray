// For the Particle Muon 524. Qwiic peripherals must use 3.3 V logic.
// Only service these peripherals outside the servo's time-critical sequence.
#pragma once
#include "Particle.h"
#include "QuectelGnssRK.h"
#include <atomic>
#include <cmath>

namespace monitor {
using GPS = QuectelGnssRK;
GPS::LocationConfiguration settings;
String readings = "{}", position = "no fix";
std::atomic<bool> locating{false}, received{false};
double lat, lon;
bool valid = false, pending = false;
uint32_t lastRead = 0, fixAt = 0;

bool wordAt(uint8_t chip, uint8_t reg, uint16_t &out) {
    Wire.beginTransmission(chip);
    Wire.write(reg);
    if (Wire.endTransmission() != 0 || Wire.requestFrom(chip, (size_t)2) != 2) return false;
    const int high = Wire.read();
    const int low = Wire.read();
    if (high < 0 || low < 0) return false;
    out = (high << 8) | low;
    return true;
}

String celsius(uint8_t address) {
    uint16_t raw;
    if (!wordAt(address, 0, raw)) return "null";
    // TMP112 temperature register includes an extended-mode indicator in bit 0.
    double temperature = (int16_t)(raw & 0xfff8) / ((raw & 1) ? 128.0 : 256.0);
    return String::format("%.2f", temperature);
}

String voltage() {
    uint16_t manufacturer, device, raw;
    if (!wordAt(0x40, 0xfe, manufacturer) || manufacturer != 0x5449 ||
        !wordAt(0x40, 0xff, device) || (device >> 4) != 0x226 ||
        !wordAt(0x40, 2, raw) || raw > 28800) return "null";
    return String::format("%.3f", raw * .00125);
}

int locate(String arg) {
    if (arg != "fix" || locating || pending) return -1;
    pending = true;
    position = "searching";
    return 1;
}

void setup() {
    Wire.begin();
    Particle.variable("sensors", readings);
    Particle.variable("position", position);
    Particle.function("locate", locate);
}

void poll(bool idle) {
    // Do not touch the bus or start a new fix during a press.
    if (!idle) return;
    if (received.exchange(false)) {
        position = valid ? String::format("%.5f, %.5f", lat, lon) : String("no fix");
        fixAt = millis();
        locating = false;
    }
    if (pending) {
        pending = false;
        locating = true;
        settings.maximumFixTime(90);
        auto &gps = GPS::instance();
        gps.begin(settings);
        auto rc = gps.getLocationAsync([](GPS::LocationResults result, const GPS::LocationPoint &p) {
            valid = result == GPS::LocationResults::Fixed && p.fix &&
                    std::isfinite(p.latitude) && std::isfinite(p.longitude) &&
                    std::abs(p.latitude) <= 90 && std::abs(p.longitude) <= 180;
            if (valid) { lat = p.latitude; lon = p.longitude; }
            received = true;
        });
        if (rc != GPS::LocationResults::Acquiring) {
            locating = false;
            position = "no fix";
        }
    }
    if (!locating && millis() - fixAt > 300000) position = "no fix";
    if (millis() - lastRead >= 10000) {
        lastRead = millis();
        const String board = celsius(0x48), air = celsius(0x49), volts = voltage();
        readings = String::format("{\"board\":%s,\"air\":%s,\"volts\":%s}",
            board.c_str(), air.c_str(), volts.c_str());
    }
}
} // namespace monitor
