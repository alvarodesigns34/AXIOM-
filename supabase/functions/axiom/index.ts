import {createHandler} from './handler.js';

const handler = createHandler({get: (key: string) => Deno.env.get(key)});
Deno.serve(handler);
