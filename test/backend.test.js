import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {PGlite} from '@electric-sql/pglite';
import {createHandler} from '../supabase/functions/axiom-vision/handler.js';

const a='11111111-1111-4111-8111-111111111111';
const b='22222222-2222-4222-8222-222222222222';
const operation='33333333-3333-4333-8333-333333333333';
const model='ministral-14b-2512';
const sql=await readFile(new URL('../supabase/migrations/20261202202601_axiom_private_memory.sql',import.meta.url),'utf8');

test('SQL enforces isolation, idempotent pushes and transactional reservation',async t=>{
  const db=new PGlite();
  t.after(()=>db.close());
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create schema auth; grant usage on schema auth to authenticated;
    create table auth.users(id uuid primary key);
    create function auth.uid() returns uuid language sql stable as
    $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;
    insert into auth.users values ('${a}'),('${b}');`);
  await db.exec(sql);
  await db.query('insert into public.axiom_members(user_id,external_enabled,budget_microusd) values($1,true,60000),($2,false,0)',[a,b]);
  await db.exec(`set role authenticated; select set_config('request.jwt.claim.sub','${a}',false)`);
  const request=[{id:'one',operation,base:0,data:{id:'one',label:'taza'}}];
  for (let attempt=0;attempt<2;attempt++) {
    const response=await db.query('select public.axiom_push($1::jsonb) as revision',[JSON.stringify(request)]);
    assert.equal(Number(response.rows[0].revision),1);
  }
  await assert.rejects(db.query('select public.axiom_push($1::jsonb)',[JSON.stringify([{...request[0],operation:crypto.randomUUID()}])]),/conflict/);
  await assert.rejects(db.query('select public.axiom_reserve($1,$2,$3)',[a,'a'.repeat(64),model]),/permission denied/);
  await db.exec(`select set_config('request.jwt.claim.sub','${b}',false)`);
  assert.equal((await db.query('select * from public.axiom_records')).rows.length,0);
  await assert.rejects(db.query('update public.axiom_records set data=null'),/permission denied/);

  await db.exec('reset role; set role service_role');
  const reserve=(owner,hash)=>db.query('select public.axiom_reserve($1,$2,$3) as result',[owner,hash,model]).then(res=>res.rows[0].result);
  const [first,second]=await Promise.all([reserve(a,'a'.repeat(64)),reserve(a,'b'.repeat(64))]);
  assert.deepEqual(new Set([first.status,second.status]),new Set(['allowed','budget']));
  assert.equal((await reserve(b,'a'.repeat(64))).status,'disabled');
  const hash=(first.status==='allowed'?'a':'b').repeat(64);
  assert.equal((await reserve(a,hash)).status,'reserved');
  await db.query('select public.axiom_finish($1,$2,1000,200,$3::jsonb)',[a,hash,'{"hypothesis":"taza"}']);
  await db.query('select public.axiom_finish($1,$2,1000,200,$3::jsonb)',[a,hash,'{"hypothesis":"taza"}']);
  assert.equal((await reserve(a,hash)).status,'cached');
  const balance=await db.query('select reserved_microusd,spent_microusd from public.axiom_members where user_id=$1',[a]);
  assert.deepEqual(Object.values(balance.rows[0]).map(Number),[0,240]);
  const stale='c'.repeat(64);
  assert.equal((await reserve(a,stale)).status,'allowed');
  await db.query("update public.axiom_mistral_usage set created_at=now()-interval '3 minutes' where user_id=$1 and request_hash=$2",[a,stale]);
  assert.equal((await reserve(a,stale)).status,'uncertain');
  const settled=await db.query('select reserved_microusd,spent_microusd from public.axiom_members where user_id=$1',[a]);
  assert.deepEqual(Object.values(settled.rows[0]).map(Number),[0,55240]);
});

test('Edge handler checks origin, auth, consent and the budget before provider traffic',async()=>{
  const vars={
    SUPABASE_URL:'https://test.supabase.co',SUPABASE_ANON_KEY:'test-public',
    SUPABASE_SERVICE_ROLE_KEY:'test-service',MISTRAL_API_KEY:'test-secret',
    AXIOM_MISTRAL_ENABLED:'true',AXIOM_ALLOWED_ORIGINS:'https://axiom.example'
  };
  const picture='data:image/jpeg;base64,'+(await readFile(new URL('./e2e/fixtures/sunflower.jpg',import.meta.url))).toString('base64');
  const body={question:'¿Qué planta es?',mode:'identify',consent:true,image:picture};
  let upstream=0;
  let reservation='budget';
  const fetcher=async url=>{
    if (url.endsWith('/auth/v1/user')) return Response.json({id:a});
    if (url.endsWith('axiom_reserve')) return Response.json({status:reservation});
    if (url.endsWith('axiom_finish')) return new Response(null,{status:204});
    upstream++;
    return Response.json({model:'ministral-8b-2512',usage:{prompt_tokens:800,completion_tokens:40},choices:[
      {message:{content:JSON.stringify({hypothesis:'Girasol',label:'girasol',evidence:'Pétalos amarillos',uncertainty:'',relation:''})}}
    ]});
  };
  const handler=createHandler({get:key=>vars[key],fetcher});
  const call=(payload,authorization='Bearer signed',origin='https://axiom.example')=>handler(new Request('https://edge.example',{
    method:'POST',headers:{origin,authorization},body:JSON.stringify(payload)
  }));
  assert.equal((await call(body,'','https://outside.example')).status,403);
  assert.equal((await call(body,'')).status,401);
  assert.equal((await call({...body,consent:false})).status,400);
  assert.equal((await call(body)).status,429);
  assert.equal(upstream,0);
  reservation='allowed';
  const result=await call(body);
  assert.equal(result.status,200);
  assert.equal((await result.json()).answer.label,'girasol');
  assert.equal(upstream,1);
});
