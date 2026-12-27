# TC500A Control

A fastAPI-based web server for controlling the TC500A thermostat.

## Configuration

Copy `.env.example` to `.env` and set the server and BACnet network settings.

Copy `thermostats.example.toml` to `thermostats.toml` and list your thermostats. Each id
is used in API URLs, such as `/api/thermostats/lobby/temperature`.

## Finding thermostats

With the server stopped, run:

```sh
uv run tc500a-discover
```

This lists the BACnet devices on the local subnet as TOML to paste into `thermostats.toml`.
Replace each `device-<instance>` id with a name of your choice. Devices on other subnets
won't reply and must be added by hand.

## Running with Docker

The image builds the frontend and serves it from the backend on `API_PORT`. Set up `.env`
and `thermostats.toml` as above, then start it from the repo root:

```sh
docker compose up -d --build
```

The container uses host networking so BACnet can bind to the host's LAN address. This needs
a Linux host: Docker Desktop can't bind host IP addresses. In `.env`, set `API_HOST=0.0.0.0`
and set `BACNET_BIND_INTERFACE` to the host's address and prefix, such as `192.168.0.50/24`.

The usage database is stored in the `tc500a-data` Docker volume, so it survives a container
rebuild. `compose.yaml` sets `DATABASE_URL` to `/data/tc500a.db` inside that volume. Run
`docker compose down -v` to delete the stored history.

To find thermostats, stop the server first, because both use the BACnet port:

```sh
docker compose stop
docker compose run --rm tc500a tc500a-discover
docker compose start
```
