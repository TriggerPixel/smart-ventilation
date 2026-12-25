# Smart Ventilation – Demand Control

**Make your mechanical ventilation smart by reading every room.**

Mechanical ventilation in most homes is dumb. At best it follows one sensor, usually in the living room, so it does not notice a stuffy bedroom or a steamy bathroom.

You probably already have better information in Home Assistant. This integration uses the temperature, humidity and CO₂ sensors in **all** your rooms. Each room asks for the air it needs, and the ventilation unit follows the room that needs it most.

- Ventilates only when it helps: outside air has to be cooler to cool a room, and has to be drier (at indoor temperature) to dry it.
- Does not cool a room while its thermostat is heating.
- Works with a dimmable `light`, a `fan` with adjustable speed, or a `number`.
- Limits the speed at night.
- Set up entirely in the UI. Runs locally, in English and Dutch.

![The integration page with two rooms](docs/images/overview.png)

## Installation

Requires Home Assistant 2026.9 or newer.

**Marketplace** (Home Assistant 2026.11 and newer): go to **Settings → Marketplace → Add from link**, enter `https://github.com/TriggerPixel/smart-ventilation`, and install it.

**Manually**, also on older versions: copy `custom_components/smart_ventilation` to the `custom_components` folder in your configuration folder and restart Home Assistant.

## Setup guide

### Before you start

You need:

- A ventilation unit whose speed you can set from Home Assistant, as a dimmable `light` (such as a 0–10 V dimmer), a `fan` with adjustable speed, or a `number`.
- A weather entity, or your own outside temperature and humidity sensors.
- For each room, at least one of: a CO₂ sensor, a temperature sensor, or a temperature and humidity sensor.

If another automation already controls the unit, turn it off first.

### 1. Add the ventilation system

Go to **Settings → Devices & services → Add integration** and choose **Smart Ventilation – Demand Control**. Select the fan and the source of the outside air. Under **Outside air**, sensors are optional and replace the values of the weather entity.

<img src="docs/images/setup.png" alt="Form for the fan and outside air" width="480">

The fan does not change yet: there are no rooms to base a speed on.

### 2. Add your rooms

On the integration page, select **Add room**. Each measurement has its own section. Fill in the sensors that the room has and leave the rest empty.

<img src="docs/images/room.png" alt="Form for a living room" width="480">

- **Humidity** also needs a temperature sensor, because humidity can only be compared with outside air at the same temperature.
- **Cool with outside air** ventilates when the room is warmer than the target and it is cooler outside. Turn it off for rooms that are supposed to be warm.
- **Thermostat** prevents cooling a room that is being heated.

Repeat this for every room. The fan starts following them right away.

### 3. Give the bathroom a stronger response

A shower needs more air, faster. For the bathroom, turn off **Cool with outside air**, and under **Humidity** enter a humidity range of 10 and a maximum humidity demand of 80%. Settings that you leave empty follow the shared settings.

<img src="docs/images/bathroom.png" alt="Form for a bathroom with its own settings" width="480">

### 4. Set the night limit

On the integration page, select **Configure** (the gear) next to **Smart Ventilation** to open the shared settings. Under **Speed and night**, set **Maximum speed at night**, for example to 40%. It is off (100%) by default and applies from 22:00 to 08:00, which you can also change.

<img src="docs/images/settings.png" alt="The shared settings, grouped into sections" width="480">

### 5. Check and adjust

The **Ventilation demand** of each room shows what it asks for, and its attributes show which measurement causes it. Look at them for a few days before changing settings:

| If… | Then… |
|---|---|
| The fan is often louder than you like | Lower the maximum demand of the measurement that causes it |
| CO₂ stays too high | Lower the **CO₂ range** for a stronger response |
| The fan never becomes quiet | Raise **Target CO₂**; outside air is already above 400 ppm |
| A room reacts too strongly to heat | Lower the **Temperature response** |
| Only one room is different | Give that room its own response, range or maximum demand |

## How the speed is calculated

Each measurement gives a demand from 0 to 100%:

| Measurement | Demand | Never more than |
|---|---|---|
| Temperature | response × °C above target | maximum temperature demand; response × °C that it is cooler outside |
| Humidity | maximum ÷ range × % outside the comfort band | maximum humidity demand; maximum ÷ range × % difference with outside air |
| CO₂ | 100 ÷ range × ppm above target | maximum CO₂ demand |

The highest measurement decides for the room, and the highest room decides for the fan. With the default CO₂ settings, 500 ppm gives 0%, 1,250 ppm gives 50%, and 1,625 ppm reaches the maximum of 75%.

This is proportional control only. There is no integral or derivative action, so the speed always follows directly from the current readings.

## Entities

| Entity | Purpose |
|---|---|
| Ventilation demand (per room) | Demand in %, with the demand per measurement as attributes |
| Target speed | The calculated speed, with the deciding room as attribute |
| Automatic control | Turn off to control the fan yourself; demands are still calculated |

## Settings

Select **Configure** on the integration page to change the settings that all rooms share:

| Section | Setting | Default |
|---|---|---:|
| Temperature | Target temperature | 21 °C |
| | Temperature response | 5 %/°C |
| | Maximum temperature demand | 50% |
| Humidity | Minimum / maximum humidity | 40% / 60% |
| | Humidity range | 20% |
| | Maximum humidity demand | 50% |
| CO₂ | Target CO₂ | 500 ppm |
| | CO₂ range | 1,500 ppm |
| | Maximum CO₂ demand | 75% |
| Speed and night | Minimum speed | 1% (0% turns the fan off when no room needs air) |
| | Maximum speed at night | 100% (no limit) |
| | Night start / end | 22:00 / 08:00 |

A room can have its own temperature response, ranges and maximum demands. Temperatures are entered in °C.

> [!IMPORTANT]
> In earlier versions these settings were `number` and `time` entities. Updating keeps your values but removes those entities, so remove them from your dashboards and automations.

## Good to know

- If you change the fan yourself, your speed holds until the demand changes. Turn off **Automatic control** to keep it.
- A missing or impossible reading only disables that measurement. If no room has a usable reading, the fan is left alone.
- A fan with fixed steps runs at the nearest step, which can be slightly above the night limit.
- The night limit has priority over the minimum speed.

## Development

```bash
pip install -r requirements-test.txt -c https://raw.githubusercontent.com/home-assistant/core/2026.10.4/homeassistant/package_constraints.txt
pytest
ruff check . && ruff format --check .
```

The formulas are in [`control.py`](custom_components/smart_ventilation/control.py), which does not depend on Home Assistant.
