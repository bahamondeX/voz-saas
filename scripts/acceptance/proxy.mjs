import http from "node:http";
const origin = "127.0.0.1:19492";
http
  .createServer((req, res) => {
    if (
      req.headers.host !== origin ||
      !req.url.startsWith("/") ||
      req.url.startsWith("//")
    ) {
      res.writeHead(400);
      return res.end();
    }
    const upstream = http.request(
      {
        host: "127.0.0.1",
        port: req.url.startsWith("/api/") ? 19494 : 19493,
        path: req.url,
        method: req.method,
        headers: { ...req.headers, host: origin },
      },
      (response) => {
        res.writeHead(response.statusCode, response.headers);
        response.pipe(res);
      },
    );
    upstream.on("error", () => {
      if (!res.headersSent) res.writeHead(502);
      res.end();
    });
    req.pipe(upstream);
  })
  .listen(19492, "127.0.0.1");
