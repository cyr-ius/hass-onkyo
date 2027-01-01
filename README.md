# Onkyo Receiver

Custom Home Assistant integration for Onkyo network receivers, using the eISCP protocol.
It replaces the `onkyo` integration included in Home Assistant: both use the same domain.

Requires Home Assistant 2026.12 or later.

## Features

- One media player per zone: power, volume, mute, source, sound mode and radio presets
- Selection and renaming of the sources and sound modes shown in Home Assistant
- Playback control, title, artist and album for the network, USB, Bluetooth and AirPlay sources
- Bass, treble, sleep timer and display brightness, when the receiver supports them
- Muting of each speaker (switches disabled by default)
- State pushed by the receiver, without polling, and automatic reconnection
- Automatic discovery of receivers via SSDP or eISCP
- Configurable maximum volume and receiver volume scale
- `onkyo.select_hdmi_output` service to choose the HDMI output

## Installation

### HACS

1. Add `https://github.com/cyr-ius/hass-onkyo` as a custom repository (category: integration).
2. Install **Onkyo Receiver** and restart Home Assistant.

### Manual

Copy `custom_components/onkyo` into your Home Assistant `custom_components` folder and restart.

## Configuration

Go to **Settings → Devices & services → Add integration → Onkyo**, or accept the discovered receiver.
Volume limits, sources and sound modes can be changed later from the integration options.

To change the address of the receiver, use **Reconfigure** in the menu of the integration.

## Upgrading from 1.x

The settings are converted at the first start, and the existing entities keep their identifiers.
Back up Home Assistant first: version 1.x cannot read the converted settings.

- The YAML configuration is no longer imported.
- With a network source, the state becomes `playing`, `paused` or `idle` instead of `on`: check the
  automations that wait for `on`.
- The `movie`, `game`, `auto` and `surr` sound modes, which cycled through several modes, are removed.

## Issues

Please report problems on the [issue tracker](https://github.com/cyr-ius/hass-onkyo/issues).

## Credits

Large parts of this integration come from the
[Onkyo integration of Home Assistant](https://github.com/home-assistant/core/tree/dev/homeassistant/components/onkyo),
by its contributors, under the [Apache License 2.0](LICENSE-APACHE), and were modified. The rest is under
the [MIT License](LICENSE). The protocol is handled by [aioonkyo](https://pypi.org/project/aioonkyo/) (GPL-3.0).
