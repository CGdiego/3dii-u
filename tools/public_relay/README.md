# 3Dii U public relay

3Dii U games use the Azahar room protocol over UDP. The Linux relay forwards game packets between players. The optional Cloudflare Worker supplies the Builder's public room list over HTTPS. A Cloudflare DNS record for the UDP relay uses **DNS only**.

## Start the UDP room

Use an always-on Linux host with Docker Compose and a reachable public IPv4 address. Allow inbound UDP 64000 to this host. Players connect outbound and can keep their router settings.

Download the matching archive from [Azahar 2127.0.1](https://github.com/azahar-emu/azahar/releases/tag/2127.0.1) and verify its SHA-256 before importing it.

| Architecture | SHA-256 |
| --- | --- |
| x86_64 | `0a2d39ac91cdfa0b58a9bf53d70dd05dfbf712f501e8bc179cbf5b02eeb1be86` |
| ARM64 | `645a2c60cf1ef61d219d46dc348592559723b136503f3700a4a4eaee9075567e` |

From this folder on the host, use the archive for the host's architecture.

```sh
docker load -i azahar-room-x86_64-2127.0.1.dockerimage
docker compose up -d
docker compose logs relay
```

Use two clients on different networks to verify that they can join the room, see each other in Mario Kart 7's local multiplayer menu, finish a race, leave and rejoin. Use test builds with room multiplayer enabled.

## Publish the room list

In `wrangler.jsonc`, populate `vars.ROOMS` with the verified relay's name, DNS hostname or IPv4 address, and UDP port. Each room uses the form `{"name":"3Dii U","host":"relay.example.org","port":64000}`.

Deploy this folder from the project Cloudflare account with `npx wrangler deploy`. Enter the deployed HTTPS base URL in the Wii U Network menu as the directory URL. The console reads `/lobby`. Players choose a relay and open the supported game's local multiplayer menu. A custom address remains available for private rooms and LAN play.
