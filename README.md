# Palgate Home Assistant integration

![GitHub Release](https://img.shields.io/github/v/release/doron1/ha-palgate?style=for-the-badge&label=Stable%20Release) ![Analytics](https://img.shields.io/badge/dynamic/json?style=for-the-badge&color=blue&label=Installs&suffix=%20Total&cacheSeconds=15600&url=https://analytics.home-assistant.io/custom_integrations.json&query=$.palgate.total)
<!-- Goodbye HACS! [![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration) -->

This is a Home Assistant integration for Palgate gate controllers. It creates a gate/cover entity in Home Assistant, allowing for gate control from HA dashboards and automations.

This is an unofficial integration, use at your own risk.

<!-- ha-marketplace:exclude-start -->
## Installation

1. Open `Settings` --> `Marketplace`
2. Search for and install the `Palgate` integration
3. Restart Home Assistant
4. Configure the `Palgate` integration

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=doron1&repository=ha-palgate&category=Integration)
<!-- ha-marketplace:exclude-end -->

## Configuration

This integration needs the Palgate app to be installed on your phone (Android or iOS), and your gate(s) already configured and working in the app. When adding your first gate to this integration (via `Add Integration`), you will be guided through the process of linking your Palgate app to Home Assistant.
> [!NOTE]
> 1. Your Palgate user needs to have the _Linked Device_ permission granted to it. Without this permission, you will get `400` type errors when trying to operate the gate. If that happens, ask your gate administrator to grant this permission to your Palgate user.
> 2. When being guided to link the Palgate app to this integration (QR code scanning), select the device linking function on the Palgate app (_Linked Devices_ in Android, _Device Linking_ in iOS).
> 3. The Palgate app typically allows up to two Linked Devices. If you already have two devices linked (a car device, a tablet etc.), you will need to either unlink one of them, or just use a separate Palgate user for this integration.

Once linking is successful, you will be guided to complete the gate selection and configuration.

If your Palgate account (phone number) is authorized to control more than one gate, you can select and configure any/all of them, one by one. You can also link other phones (accounts) to this integration, and configure the gates those phones are authorized for, the same way.

## Advanced Configuration
To have the integration reflect gate state more accurately during open/close (see [note](#Notes) below), you can use these optional configuration parameters:
1. `Time (sec) gate takes to open` - The time it takes for the gate to open, in seconds (default 25)
2. `Time (sec) gate remains open` - The time the gate remains open, in seconds (default 45)
3. `Time (sec) gate takes to close` - The time it takes for the gate to close, in seconds (default 35)
4. `Allow triggering gate while opening, to invert direction` - If enabled, the gate can be triggered while opening, to invert the direction

## Features
### Cover
- Open
- Stop (in most gates, invert movement)
- Custom open/close timeouts
### Select Relay Mode
Using the Relay Mode selector entity (disabled by default) you can control the gate relay operational modes:
- Normal (open/close work as usual, per the other gate settings)
- Latched open (`latched`): the gate opens and remains open. Any user with the "Latch Output N" permission for this gate can set it, and any such user can release it (select Normal). Similar to a long press on the gate icon in the Palgate app.
- Locked open, NC (`hold_open`): an administrator locks the gate relay in the open position. Nobody can operate the gate until an administrator releases it by selecting Normal mode.
- Locked closed, NO (`hold_closed`): the same, in the closed position.

The two lock modes are offered to gate administrators only. A regular user sees a lock mode set by an administrator, but cannot change it.

After every change, the integration reads the state back from the controller. If the controller did not apply the mode you asked for, the action fails with an error that says what the controller reports.

This entity is initially created as _disabled_. To use it, you will need to:
1. Explicitly enable the Relay Mode entity from the device page
2. Make sure the user (phone) that this gate is linked through, has the special permission for this action (on Palgate app, admin user: Gate settings -> Manager Options -> Users -> Selected user -> "Latch Output 1"). Administrators have it.\
➡️If the linked phone's user does not have the right permission, the selector entity will be marked `unavailable`. Once permission is granted, it will become operational.

To use this in an automation, you can use the `select.select_option` action with the selector entity of the gate (e.g. `select.4G123456789_relay_mode`), available options: `normal`, `latched`, and, for administrators, `hold_open` and `hold_closed`.
### Actions (Services)
Starting with release 1.7.0, the integration exposes several actions, that can be used from scripts, automations or Developer Tools, to query / manage gate users, permissions and access log. For more information check out [ACTIONS](ACTIONS.md).
## Troubleshooting
### Secondary Device Not Authorized
You might encounter this error message when trying to perform a gate action (like open):
```
Failed to perform the action cover/open_cover. Not OK 400 {'err': 'not authorized', 'msg': 'Secondary device not authorized!', 'status': 'failed'}
```

This means your gate user is not allowed to use the `Linked Device` function for the gate you are trying to open.
To use it, ask the administrator of that gate to enable this permission for your gate user.
If you are the administrator (e.g. single gate / private home), you can do it via the Palgate App: Gate Settings -> Manager Options -> Users -> `your user` -> Linked Device.

## Notes
- Palgate's API does not report the position of the gate. In practice, this means that Home Assistant does not have definitive knowledge of the gate being closed, being actively moving, or its current position. This in turn means that the indications of "opening", "closed" etc. are in fact simulated, based on your configured timing parameters (see [Advanced Configuration](#advanced-configuration) above).

## Note for Release 1.6.x

Release 1.6 introduces a new, _optional_ entity to the gate device. This new feature allows a user with the right permission to select between three gate operational modes: Normal, Hold Open and Hold Closed. See [Select Relay Mode](#select-relay-mode) above.

**Note**: Once you enable this entity, the integration will be polling the Palgate API server periodically for status. This is normal for HA integrations, but it is new for this version so worth mentioning.

Thanks to Matan for proposing this feature and providing valuable info.

## Note for Release 1.5.x

Release 1.5 brings a simplified and streamlined configuration process. You no longer need to manually look up and type your gate ID from the Palgate app - it is now fetched automatically. If your Palgate account is authorized for more than one gate, you will be presented with a list to choose from. One gate per configuration entry; configure as many as you need. Thanks to [adi6409](https://github.com/adi6409) for providing valuable info from his multi-gate setup.


## Note for Release 1.4.x

As of release 1.4 of this integration, each gate is set up as a separate device, with a single "cover" type control. In previous releases, if you added multiple gates, they were all created as multiple "cover" entities under one device. The new setup allows for better control of multiple gates, e.g. assigning them to different areas.

The entity names for the gates remain the same, so existing automations, scripts or scenes *should* continue functioning as before, but it is advised to double check that everything still works as planned.

## Administrivia - New Maintainer

As of 5 March 2026, I ([doron1](https://github.com/doron1)) will be taking over as maintainer of this repo. On behalf of the Palgate users' community I'd like to express deep gratitudes to [@ShonP40](https://github.com/ShonP40), who provided an excellent home and ongoing code maintainance to this integration for quite a few years, enabling the rest of us to control our home, community or municipal gates via Home Assistant.
## Credits
- [sindrebroch](https://github.com/sindrebroch) - Original creator
- [ShonP40](https://github.com/ShonP40) - Devoted owner/maintainer of this integration for many years
- [DonutByte](https://github.com/DonutByte) - [Python implementation with an updated time-sensitive token generator](https://github.com/DonutByte/pylgate)
- [bondar](https://github.com/bondar) - [Implemented support for devices that control multiple gates](https://github.com/doron1/ha-palgate/pull/18)
