# rails49-bus

The bus every rails49 program is on, as the Python package `bus`:

- `bus.bus`: `Bus`, the interface an app is handed, and `InProcessBus`, its
  in-process binding.
- `bus.mqtt`: `MqttBus`, the binding over a broker that the deployed programs
  run on.
- `bus.inventory`: every topic, its fields, and whether it is state or event.
- `bus.clock`: `Clock`, the run clock.

## Contract

[docs/BUS.md](docs/BUS.md) is the bus contract: what the bus promises, every
topic and payload, time, and the device vocabulary. `bus.inventory` is its
inventory in code.

## Use

Add it by path, as a uv path source of the folder beside yours (see
`dccex/pyproject.toml`):

```toml
[tool.uv.sources]
rails49-bus = { path = "../bus", editable = true }
```

A change here runs the gates of the folders that take it, in the same pull
request, so there is no version to move.

## Development

`scripts/check.sh` is the gate CI runs: Ruff, Black, Pyright and pytest. The
MQTT tests run against a real `mosquitto` from `rails49-testing`; without one
they skip, except under `CI`, where they fail.
