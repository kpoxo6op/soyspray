// Particle Muon 524, M-SoM. A supervised servo experiment, not vehicle firmware.
// Keep the key away on power-up and throughout calibration.
// D4 is physical pin 33. The servo needs a separate 5 V rail and common ground.
#include "Particle.h"
SYSTEM_MODE(AUTOMATIC);
#if __has_include("telemetry.h")
#include "telemetry.h"
#endif

Servo arm;
constexpr int REST = 90;
constexpr int DOWN = 96;  // Change to 84 if the horn goes up. Adjust one degree at a time.
enum class Phase { Center, Idle, Armed, Press, Release, Wait };
Phase phase = Phase::Center;
uint32_t since;
int ticket = 1000;

void enter(Phase next) {
    phase = next;
    since = millis();
}

int cool(String arg) {
    if (phase == Phase::Idle && arg == "arm") {
        ticket = random(1000, 10000);
        enter(Phase::Armed);
        return ticket;  // Short-lived confirmation, not authentication.
    }
    if (phase != Phase::Armed) return -1;
    if (millis() - since >= 30000 || arg != String(ticket)) {
        enter(Phase::Idle);
        return -2;
    }
    arm.attach(D4);
    if (!arm.attached()) {
        enter(Phase::Idle);
        return -3;
    }
    arm.write(DOWN);
    enter(Phase::Press);
    return 1;  // Requested a press. No feedback from the servo or car.
}

void setup() {
#if __has_include("telemetry.h")
    monitor::setup();
#endif
    arm.attach(D4);
    arm.write(REST);
    enter(Phase::Center);
    Particle.function("cool", cool);
}

void loop() {
#if __has_include("telemetry.h")
    monitor::poll(phase == Phase::Idle || phase == Phase::Wait);
#endif
    const uint32_t elapsed = millis() - since;
    switch (phase) {
        case Phase::Center:
            if (elapsed >= 900) { arm.detach(); enter(Phase::Idle); }
            break;
        case Phase::Armed:
            if (elapsed >= 30000 || !Particle.connected()) enter(Phase::Idle);
            break;
        case Phase::Press:
            if (elapsed >= 1800) { arm.write(REST); enter(Phase::Release); }
            break;
        case Phase::Release:
            if (elapsed >= 600) { arm.detach(); enter(Phase::Wait); }
            break;
        case Phase::Wait:
            if (elapsed >= 180000) enter(Phase::Idle);
            break;
        case Phase::Idle: break;
    }
}
