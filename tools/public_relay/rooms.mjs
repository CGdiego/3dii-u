export default {
  fetch(request, env) {
    const path = new URL(request.url).pathname;
    if (path !== "/rooms" && path !== "/lobby")
      return new Response("Not found", { status: 404 });
    if (request.method !== "GET")
      return new Response("Method not allowed", { status: 405, headers: { Allow: "GET" } });
    const rooms = path === "/rooms" ? env.ROOMS : { rooms: env.ROOMS.map(room => ({
      name: room.name, address: room.host, port: room.port, maxPlayers: room.maxPlayers ?? 16,
      netVersion: 4, hasPassword: false, preferredGameName: room.game ?? "", players: [],
    })) };
    return Response.json(rooms, { headers: { "Cache-Control": "public, max-age=60" } });
  },
};
