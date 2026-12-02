// Serves design/ (the three working prototypes) for the screenshot check, as validation/test_prototype.py does.
import { createServer } from 'node:http';
import { readFile, realpath } from 'node:fs/promises';
import path from 'node:path';

const root = await realpath(path.resolve(import.meta.dirname, '../../design'));
const port = Number(process.argv[2] ?? 4174);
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
}).listen(port, '127.0.0.1');
