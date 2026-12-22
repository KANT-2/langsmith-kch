import assert from 'node:assert/strict';
import { chromium } from 'playwright';
const local = (value) => {
  const url = new URL(value);
  assert.ok(url.protocol === 'http:' && ['localhost','127.0.0.1','[::1]'].includes(url.hostname), 'Loopback HTTP only');
  assert.equal(url.pathname, '/');
  return url.origin;
};
const web = local(process.env.QA_WEB ?? 'http://127.0.0.1:3971');
const api = local(process.env.QA_API ?? 'http://127.0.0.1:8971');
const common = process.env.QA_BUNDLED_CHROMIUM === '1' ? (await import('@sparticuz/chromium')).default : null;
const browser = await chromium.launch(common ? {executablePath:await common.executablePath(),args:common.args} : {});
try {
  const ctx = await browser.newContext({viewport:{width:390,height:844}});
  const errors = [];
  await ctx.route('**/*', (route) => [web,api].includes(new URL(route.request().url()).origin) ? route.continue() : route.abort());
  const p = await ctx.newPage();
  p.setDefaultTimeout(15000);
  p.on('pageerror', error => errors.push(String(error)));
  assert.equal((await p.goto(web)).status(),200);
  await p.getByRole('link',{name:/받은 소식 확인하기/}).click();
  await p.waitForURL('**/notices');
  const submit = p.getByRole('button',{name:'내 이용권과 대조하기'});
  await submit.waitFor();
  assert.ok(await submit.isDisabled(),'Empty notice must not submit');
  await p.getByRole('button',{name:'연습용 공지 채우기'}).click();
  const result = p.waitForResponse(r => r.url()===api+'/api/notices' && r.request().method()==='POST');
  await submit.click();
  const accepted = await result;
  assert.equal(accepted.status(),202);
  const {case_id} = await accepted.json();
  await p.waitForURL(url => url.pathname==='/cases/'+case_id);
  await p.getByText('192만 원',{exact:true}).first().waitFor();
  await p.getByText('160만 원',{exact:true}).first().waitFor();
  await p.getByText('검증된 근거 인용이 아직 연결되지 않았어요.').waitFor();
  const checkLayout = async () => {
    for(const width of [320,390,1440]) {
      await p.setViewportSize({width,height:844});
      assert.equal(await p.getByRole('main').count(),1); assert.equal(await p.getByRole('heading',{level:1}).count(),1); const render=await p.evaluate(()=>({doc:document.documentElement.scrollWidth,client:document.documentElement.clientWidth,lang:document.documentElement.lang,main:document.querySelectorAll('main').length,headings:document.querySelectorAll('h1').length}));
      assert.ok(render.doc<=render.client, `${p.url()} overflows at ${width} px: ${JSON.stringify(render)}`);
      assert.equal(render.lang,'ko');;
    }
    await p.setViewportSize({width:390,height:844});
  };
  await checkLayout();
  await p.getByRole('button',{name:'요청서 검토하기'}).click();
  await p.getByRole('button',{name:'내용 확인 후 모의 발송하기'}).first().click();
  const dialog = p.getByRole('dialog'); await dialog.waitFor();
  for(let i=0;i<8;i++){await p.keyboard.press('Tab'); assert.ok(await dialog.evaluate(e=>e.contains(document.activeElement)));}
  const guard=p.waitForResponse(r=>r.url().startsWith(api+'/api/drafts/')&&r.url().endsWith('/approve')&&r.request().method()==='POST');
  await dialog.getByRole('button',{name:'승인하고 모의 발송함에 저장'}).click();
  const rejected=await guard; assert.equal(rejected.status(),409); assert.equal((await rejected.json()).error,'incomplete');
  const outbox=await ctx.request.get(api+'/api/outbox'); assert.equal(outbox.status(),200); assert.deepEqual(await outbox.json(),[]);
  await p.goto(web+'/records');
  const all=p.getByRole('tab',{name:'전체 기록'}), mocks=p.getByRole('tab',{name:/모의 발송함/});
  await all.focus(); await p.keyboard.press('ArrowRight'); assert.equal(await mocks.getAttribute('aria-selected'),'true'); assert.ok(await mocks.evaluate(e=>e===document.activeElement));
  await p.getByText('모의 발송함에 저장된 요청서가 없어요.').waitFor();
  await p.keyboard.press('Home'); assert.ok(await all.evaluate(e=>e===document.activeElement));
  await p.keyboard.press('End'); assert.ok(await mocks.evaluate(e=>e===document.activeElement));
  await checkLayout();
  assert.deepEqual(errors,[]);
  console.log(JSON.stringify({tier:'local-real-http-keyless-memory',case_id,notice:202,approval:409,outbox:0,viewportWidths:[320,390,1440],surfaces:['case','records'],keyboard:['approval-focus-trap','records-arrow-home-end'],pageErrors:errors},null,2));
} finally { await browser.close(); }
