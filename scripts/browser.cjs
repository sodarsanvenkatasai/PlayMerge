const {chromium} = require('playwright');
const {execFileSync} = require('node:child_process');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const root = 'http://127.0.0.1:'+process.env.PM_PORT;
const errors=[];
async function run(){
  if (!process.env.PM_LOCAL_DB || !process.env.PM_PYTHON) throw Error('Use browser_test.py');
  fs.mkdirSync('.qa',{recursive:true});
  const browser = await chromium.launch({channel:'chrome',headless:true});
  try {
    async function create(width) {
      const p = await browser.newPage({viewport:{width,height:930},baseURL:root});
      p.setDefaultTimeout(6000);
      p.on('pageerror',error=>errors.push(error.message));
      p.on('response',r=>{if (r.status()>=500) errors.push(r.url());});
      p.on('dialog',d=>{errors.push('Unexpected browser dialog');return d.dismiss()});
      return p;
    }
    async function check(p,name) {
      await p.evaluate(async () => {
        await document.fonts.ready;
        await Promise.all(document.getAnimations().filter(item => item.effect.getTiming().duration < 2350)
          .map(item => item.finished.catch(() => {})));
      });
      await p.screenshot({path:'.qa/'+name+'.png',fullPage:true});
      assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),name+' overflows');
    }
    async function login(p,user){
      await p.goto('/accounts/login/');
      await p.fill('#id_username',user);
      await p.fill('#id_password','PitchDemo!42');
      await p.click('button.dark');
      await p.waitForURL('**/me/');
    }
    async function command(p,selector,text){
      await p.click(selector);
      if (['#leave','#cancel','.paid'].includes(selector)) {
        await p.click('.action-check:visible .proceed');
      }
      await p.locator('#notice').filter({hasText:text}).waitFor();
    }
    const captain=await create(1366),a=await create(390),b=await create(1000);
    const recovery=await create(390);
    const address="batsman@example.test";
    const original="Training!5798";
    const updated="NewPitch!125963";
    const letters = () => fs.existsSync(process.env.PM_MAIL_DIR) ? fs.readdirSync(process.env.PM_MAIL_DIR) : [];
    async function enterCode(before) {
      await recovery.waitForSelector('#id_code');
      const files=letters().filter(name=>!before.includes(name));
      assert.equal(files.length,1);
      const note=fs.readFileSync(require('node:path').join(process.env.PM_MAIL_DIR,files[0]),'utf8');
      const pin=note.match(/(?:^|\n)(\d{6})\r?\n/)[1];
      await recovery.fill('#id_code',pin);
      await recovery.click('.login-form button[type=submit]');
    }
    await recovery.goto('/accounts/signup/');
    await recovery.fill('#id_username','mailplayer');
    const emailInput = recovery.locator('#id_recovery_email');
    assert(await emailInput.evaluate(el => el.required && el.validity.valueMissing));
    await emailInput.fill(address);
    assert(await emailInput.evaluate(el => el.validity.valid));
    await recovery.fill('#id_password1',original);
    await recovery.fill('#id_password2',original);
    await recovery.click('.login-form button.dark');
    await enterCode([]);
    await recovery.click('.forgot-link');
    await check(recovery,'forgot-mobile');
    const before=letters();
    await recovery.fill('#id_email',address);
    await recovery.click('.login-form button.dark');
    await recovery.waitForSelector('#id_code');
    await check(recovery,'email-check');
    await enterCode(before);
    await recovery.waitForSelector('#id_new_password1');
    await check(recovery,'reset-mobile');
    await recovery.fill('#id_new_password1',updated);
    await recovery.fill('#id_new_password2',updated);
    await recovery.click('.login-form button.dark');
    await recovery.waitForURL('**/accounts/login/');
    await recovery.fill('#id_username','mailplayer');
    await recovery.fill('#id_password',updated);
    await recovery.click('.login-form button.dark');
    await recovery.waitForURL('**/me/');
    await recovery.goto('/accounts/settings/');
    await recovery.getByText(address,{exact:false}).first().waitFor();
    await recovery.close();
    console.log('Recovery and updated login passed');
    await captain.goto('/matches/');
    await check(captain,'desktop');
    const wide = await create(1676);
    await wide.emulateMedia({reducedMotion:'reduce'});
    await wide.goto('/matches/');
    await wide.evaluate(() => document.fonts.ready);
    for (const [width,height] of [[1676,784],[1920,882],[1920,1080],[2560,1440],[1366,768],[1280,720],[1024,768],[768,1024]]) {
      await wide.setViewportSize({width,height});
      const bounds = await wide.evaluate(() => {
        const rect = sel => document.querySelector(sel).getBoundingClientRect();
        const main = rect('main');
        return {fraction:main.width/innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,
          aligned:['nav','.hero','#results','footer'].every(s=>Math.abs(rect(s).left-main.left)<1 && Math.abs(rect(s).right-main.right)<1),
          firstBottom:rect('.card').bottom};
      });
      assert(bounds.fraction >= .94 && bounds.aligned && bounds.overflow <= 0, JSON.stringify(bounds));
      if (width >= 1280) assert(bounds.firstBottom <= height, 'First match clipped at '+width);
      if (width === 1676) await wide.screenshot({path:'.qa/fit.png'});
      assert.equal(await wide.evaluate(()=>document.getAnimations().length),0);
      if (width >= 1051) {
        const art = await wide.evaluate(() => {
          const box = sel => document.querySelector(sel).getBoundingClientRect();
          return {left:box('.leather > circle').left, title:box('.hero h1').right,
            bottom:box('.leather > circle').bottom, filters:box('#filters').top};
        });
        assert(art.left > art.title && art.bottom < art.filters, 'Ball overlaps at '+width+' '+JSON.stringify(art));
      }
    }
    await wide.setViewportSize({width:1366,height:768});
    await wide.selectOption('#id_players','WOMEN');
    await wide.click('#filters button');
    await wide.waitForURL('**/matches/?*');
    assert.equal(await wide.locator('.card').count(),1);
    assert.match(await wide.locator('.card').innerText(),/Women only/);
    await wide.close();
    await captain.click('.replay');
    await captain.waitForFunction(() => document.querySelector('.leather').getAnimations().length > 0);
    await captain.evaluate(() => {
      for (const a of document.querySelector('.arena').getAnimations({subtree:true})) {
        a.pause();
        a.currentTime = 1470;
      }
    });
    await captain.locator('.arena').screenshot({path:'.qa/wicket.png'});
    await captain.evaluate(() => document.querySelector('.arena').getAnimations({subtree:true}).forEach(a => a.finish()));
    await captain.hover('#results .card:first-child');
    assert(await captain.locator('#results .card:first-child').evaluate(el => !!el.style.getPropertyValue('--light-x')));
    await captain.click('[aria-label="List view"]');
    await captain.waitForSelector('.list-layout');
    await check(captain,'compact');
    await captain.reload();
    await captain.waitForSelector('.list-layout');
    await captain.click('[aria-label="Grid view"]');
    await captain.goto('/accounts/login/');
    assert.deepEqual(await captain.locator('.login-form input:visible').evaluateAll(fields=>fields.map(f=>f.name)),['username','password']);
    await check(captain,'sign-in');
    await captain.click('.reveal');
    assert.equal(await captain.getAttribute('#id_password','type'),'text');
    await captain.click('.reveal');
    assert.equal(await captain.getAttribute('#id_password','type'),'password');
    const small = await create(320);
    await small.emulateMedia({reducedMotion:'reduce'});
    for (const path of ['/matches/','/accounts/login/','/accounts/signup/']) {
      await small.goto(path);
      await small.evaluate(()=>document.fonts.ready);
      assert(await small.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),path+' overflow at 320px');
      assert.equal(await small.evaluate(()=>document.getAnimations().length),0);
    }
    await small.close();
    await a.goto('/accounts/login/');
    await check(a,'sign-in-mobile');
    await a.goto('/accounts/signup/');
    await check(a,'sign-up-mobile');
    await a.goto('/matches/');
    await check(a,'mobile');
    await a.click('.replay');
    await a.waitForFunction(() => document.querySelector('.leather').getAnimations().length > 0);
    await a.emulateMedia({reducedMotion:'reduce'});
    assert(await a.locator('.replay').isHidden());
    await a.emulateMedia({reducedMotion:'no-preference'});
    await a.click('[aria-label="List view"]');
    await a.waitForSelector('.list-layout');
    await check(a,'compact-mobile');
    await a.click('[aria-label="Grid view"]');
    await a.fill('#id_city','Hyderabad');
    await a.selectOption('#id_seats','4');
    await a.click('#filters button');
    await a.waitForURL('**/matches/?*');
    assert.equal(await a.locator('.card').count(),1);
    await a.click('#match-1');
    await a.waitForURL('**/matches/1/');
    await login(captain,'captain');
    await check(captain,'dashboard');
    await captain.goto('/accounts/settings/');
    assert.equal(await captain.locator('main h2').count(),2);
    await captain.getByRole('heading',{name:'Alerts inbox'}).waitFor();
    await check(captain,'settings');
    await captain.goto('/me/alerts/');
    await check(captain,'inbox');
    await captain.goto('/matches/1/host/meetup/');
    await captain.fill('#id_address','Practice arena, gate 11');
    await captain.fill('#id_upi_id','sample@bank');
    await captain.fill('#id_map_pin','17.445,78.391');
    await captain.setInputFiles('#id_proof','.qa/desktop.png');
    await captain.click('#meetup-form button');
    await captain.waitForURL('**/matches/1/host/');
    await check(captain,'host');
    await command(captain,'#invite','Invitations sent');
    for (const [p,user] of [[a,'meera'],[b,'arjun']]) {
      await login(p,user);
      await p.locator('#invitations a').filter({hasText:'Invited'}).click();
      await p.waitForSelector('#cap');
      assert.equal(await p.inputValue('#party-size'),'2');
      await p.check('#cap');
      if(p===a) await check(a,'join');
      await command(p,'#join','confirmed');
      assert(await p.locator('#notice .celebration i').count() > 0);
    }
    await a.goto('/matches/1/');
    await a.waitForSelector('#directions');
    await a.waitForSelector('#proof-link');
    await a.click('#my-contact');
    await a.fill('#id_phone','9123456789');
    await a.check('#id_whatsapp');
    await a.click('[value=save]');
    await a.waitForSelector('#my-contact');
    await captain.goto('/matches/1/host/');
    await captain.getByText('Call +919123456789').waitFor();
    await a.waitForFunction(()=>document.querySelector('#vacancies')?.innerText==='0 open',null,{timeout:16000});
    let releases=0;
    a.on('request', req=>{if(req.method()==='POST' && req.url().endsWith('/leave/')) releases++});
    await a.click('#leave');
    await a.getByText('Leaving will free up all 2 spots',{exact:false}).waitFor();
    await a.locator('section.accent:has(#leave)').screenshot({path:'.qa/keep-booking.png'});
    await a.getByRole('button',{name:'Keep booking'}).click();
    await a.click('#leave');
    await a.keyboard.press('Escape');
    assert(await a.locator('#leave').isVisible());
    assert.equal(releases,0);
    await command(a,'#leave','left');
    assert.equal(releases,1);
    await a.selectOption('#party-size',{label:'2'});
    await a.check('#cap');
    await command(a,'#join','confirmed');
    execFileSync(process.env.PM_PYTHON,['manage.py','demo_settle','1']);
    await a.goto('/matches/1/settlement/');
    assert((await a.getAttribute('#upi-pay','href')).includes('am=400.00'));
    await check(a,'pay');
    await captain.goto('/matches/1/settlement/');
    await check(captain,'ledger');
    await command(captain,'.paid','Receipt recorded');
    await command(captain,'#finish','Match finished');
    await a.goto('/matches/1/reviews/');
    await a.locator('form.panel input[name=score][value="4"]').first().check();
    await a.locator('form.panel textarea').first().fill('Good game');
    await a.locator('form.panel button').first().click();
    await a.getByText('Your review was saved.').waitFor();
    await check(a,'reviews');
    await captain.goto('/matches/new/');
    await captain.fill('#id_area','West');
    await captain.selectOption('#id_audience','WOMEN');
    await captain.fill('#id_women','5');
    assert(await captain.locator('#id_men').evaluate(el=>el.readOnly));
    await captain.fill('#id_venue','Web Test Oval');
    const date=new Date(Date.now()+86400000*5).toISOString().slice(0,10);
    await captain.fill('#id_starts_at',date+'T18:00');
    await captain.fill('#id_ends_at',date+'T20:00');
    await captain.fill('#id_total_inr','2000');
    await captain.fill('#id_address','West Road, Sports Park, entrance 3');
    await captain.fill('#id_map_pin','17.445, 78.391');
    await captain.fill('#id_phone','9876543210');
    await captain.check('#id_whatsapp');
    await check(captain,'private-fields');
    await captain.click('#publish');
    await captain.waitForURL('**/matches/7/');
    await a.goto('/matches/7/');
    await a.getByText('5 women · 0 men · 1 not shared').waitFor();
    await a.check('[data-command=interests] [name=eligibility]');
    await command(a,'#suggest','Request sent');
    await command(a,'[data-command=withdraw] button','withdrawn');
    assert.equal(await a.locator('#meetup').count(),0);
    await a.check('#join-form [name=eligibility]');
    await a.click('#join-form summary');
    await a.fill('#join-form [name=women]','1');
    await check(a,'women-join');
    await a.check('#cap');
    await command(a,'#join','confirmed');
    assert.equal(await a.getAttribute('#call-host','href'),'tel:+919876543210');
    assert.equal(await a.getAttribute('#whatsapp','href'),'https://wa.me/919876543210');
    assert((await a.getAttribute('#map-link','href')).includes('17.445%2C78.391'));
    await a.getByText('6 women · 0 men · 1 not shared').waitFor();
    await a.click('.edit-lineup summary');
    await a.fill('[data-command=lineup] [name=women]','0');
    await command(a,'[data-command=lineup] button','lineup is updated');
    await a.getByText('5 women · 0 men · 2 not shared').waitFor();
    await check(a,'meetup');
    await a.click('#message-host');
    await a.fill('#id_text','Which gate?');
    await a.click('#chat-form button');
    await a.getByText('Which gate?').waitFor();
    await captain.click('#manage');
    await captain.click('.chat-link');
    await captain.getByText('Which gate?').waitFor();
    await captain.fill('#id_text','Gate 3 by the car park.');
    await captain.click('#chat-form button');
    await a.getByText('Gate 3 by the car park.').waitFor({timeout:13000});
    await check(a,'messages');
    await captain.goto('/matches/7/host/');
    await captain.click('#edit-meetup');
    await captain.fill('#id_address','West Road, Sports Park, entrance 4');
    await captain.click('#meetup-form button');
    await captain.waitForURL('**/matches/7/host/');
    await a.goto('/matches/7/');
    await a.getByText('West Road, Sports Park, entrance 4').waitFor();
    await captain.click('details.panel summary');
    await captain.fill('#reason','Rain');
    await command(captain,'#cancel','cancelled');
    await a.reload();
    assert.equal(await a.locator('#meetup').count(),0);
    assert.deepEqual(errors,[]);
    console.log('Browser checks passed. See .qa for screenshots.');
  } finally { await browser.close(); }
}
run().catch(e=>{console.error(e);process.exitCode=1});
