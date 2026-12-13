# Prius bench monitor

This prototype is for a supervised test with a Particle Muon 524. The board and its optional sensors report the conditions at their location. It needs no key and has no vehicle or servo outputs. Flashing it replaces the previous firmware.

## Run the firmware

1. Read https://explain.soyspray.vip/prius/ first. Use Particle setup to activate the SIM and auxiliary power. Connect the supplied GNSS antenna before power-up.
2. With power off, connect optional 3.3 V sensors on the Qwiic bus. Read the electrical limits in the walkthrough. Never put a 12 V source on the Muon header.
3. In this unpacked folder, with the Particle CLI signed in, run the following.

```
particle compile msom . --saveTo monitor.bin
particle flash YOUR_DEVICE monitor.bin
```

4. Check the board in Particle Console first. After ten seconds read sensors. The board temperature should be numeric. Missing sensors return null. Send fix to locate once outdoors. Wait up to 90 seconds and read position. A successful location expires on the device after five minutes. GPS coordinates are shared with Particle when queried. No map service is used.

## Install the card on a private Home Assistant server

1. Take a configuration backup. Use your existing private secrets mechanism for the three device URLs and authorization header in secrets.example.yaml. Get a limited-lifetime Particle access token for the device account and keep it only on the server. Rotate it before expiry. Restrict who can operate the device. Never publish your populated files.
2. Merge this entry under the existing homeassistant mapping in configuration.yaml if packages are not enabled. If already enabled, use the existing directory.

```yaml
homeassistant:
  packages: !include_dir_named packages
```

3. Put prius.yaml in packages/. Keep the other YAML files out of packages/. Check configuration before restarting Home Assistant. In a managed cluster, deliver the configuration via the normal deployment process.
4. Confirm that the sensor and script entity IDs match card.yaml. Add a Manual card with the content of card.yaml to a private dashboard. Disable voice exposure for the scripts, keep them out of automations and restrict the dashboard to trusted operators. Limit GPS access to trusted users.
5. Open the dashboard over the existing private network. For GPS tap Request a GPS fix. Wait up to 90 seconds, then run rest_command.prius_position in Developer Tools → Actions to see the result. Coordinates can appear in API responses or diagnostics. Keep those private. The package does not store a location history.
6. To remove it, delete the card and package, remove the dedicated secrets and revoke the token, check configuration and restart. Disconnect power to stop sensing.

This package requires an online Particle account, a compatible Device OS and hardware validation. The shared 100 MB allowance includes firmware transfers, reconnections and protocol overhead. Monitor usage before leaving a prototype running.
