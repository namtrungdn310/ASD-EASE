import { readFile, mkdir, writeFile } from 'node:fs/promises';
import { Resvg } from '@resvg/resvg-js';

const directory = new URL('../public/icons/', import.meta.url);
const mark = await readFile(new URL('../public/brand/asd-ease-mark.svg', import.meta.url), 'utf8');
const inner = mark.slice(mark.indexOf('>') + 1, mark.lastIndexOf('</svg>'));
const viewBox = mark.match(/viewBox="([^"]+)"/)[1];
const icon = `<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512"><rect width="512" height="512" fill="white"/><svg x="96" y="96" width="320" height="320" viewBox="${viewBox}">${inner}</svg></svg>`;
await mkdir(directory, { recursive: true });
for (const size of [192, 512]) {
  await writeFile(new URL(`pwa-${size}.png`, directory), new Resvg(icon, { fitTo: { mode: 'width', value: size } }).render().asPng());
}
