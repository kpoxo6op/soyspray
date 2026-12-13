// Particle Muon 524 bench monitor. No vehicle outputs.
#include "Particle.h"
SYSTEM_MODE(AUTOMATIC);
#include "telemetry.h"

void setup() {
    monitor::setup();
}

void loop() {
    monitor::poll();
}
