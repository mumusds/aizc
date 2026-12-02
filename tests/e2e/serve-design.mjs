// Serves design/ (the three working prototypes) for the screenshot check, as validation/test_prototype.py does; only
// files whose real path is inside the root.
import { createServer } from 'node:http';
import { readFile, realpath } from 'node:fs/promises';
import path from 'node:path';

// usage: node serve-design.mjs <port> [root]; the root is design/ unless another is given (the tests give one); port 0
// takes a free port, printed once listening.
const port = Number(process.argv[2] ?? 4174);
const root = await realpath(process.argv[3] ?? path.resolve(import.meta.dirname, '../../design'));
const TYPES = {
  '.html': 'text/html',
  '.js': 'text/javascript',
  '.css': 'text/css',
  '.json': 'application/json',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
};

createServer(async (request, response) => {
  const url = new URL(request.url ?? '/', 'http://localhost');
  // The real path, links followed: a link inside design/ that leads out of it is refused like a path that does.
  let file;
  try {
    file = await realpath(path.resolve(root, '.' + decodeURIComponent(url.pathname)));
  } catch {
    response.writeHead(404).end();
    return;
  }
  if (!file.startsWith(root + path.sep)) {
    response.writeHead(403).end();
    return;
  }
  try {
    const body = await readFile(file);
    response.writeHead(200, { 'content-type': TYPES[path.extname(file)] ?? 'application/octet-stream' }).end(body);
  } catch {
    response.writeHead(404).end();
  }
}).listen(port, '127.0.0.1', function announce() {
  console.log(`listening on ${this.address().port}`); // port 0 takes a free one; whoever started this reads it here
});
