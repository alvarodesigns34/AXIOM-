import {createHandler} from './handler.js';

Deno.serve(createHandler({get: (name: string) => Deno.env.get(name)}));
