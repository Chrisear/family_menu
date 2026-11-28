const assert = require('node:assert/strict');
const {execFileSync, spawn} = require('node:child_process');
const {mkdtemp, mkdir, rm} = require('node:fs/promises');
const {createServer} = require('node:net');
const {tmpdir} = require('node:os');
const path = require('node:path');
const {once} = require('node:events');
const {chromium, webkit, devices} = require('playwright');

const root = path.resolve(__dirname, '..');
const output = path.join(root, '.local', 'ipad-tests');
const python = process.env.MENU_TEST_PYTHON || path.join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const adminPassword = 'test-only-admin';
const familyCode = 'test-only-family';

async function portNumber() {
  const server = createServer().listen(0, '127.0.0.1');
  await once(server, 'listening');
  const port = server.address().port;
  await new Promise(resolve => server.close(resolve));
  return port;
}

async function waitForServer(url, process) {
  for (let attempt = 0; attempt < 70; attempt++) {
    if (process.exitCode !== null) throw new Error('Local API stopped during startup');
    try { if ((await fetch(url + '/api/health')).ok) return; } catch {}
    await new Promise(resolve => setTimeout(resolve,150));
  }
  throw new Error('Local API did not start');
}

async function login(page, role, code, name) {
  await page.getByLabel('进入方式').selectOption(role);
  if (name) await page.getByLabel('昵称').fill(name);
  await page.getByLabel('口令').fill(code);
  await page.getByRole('button',{name:'进入家庭菜单'}).tap();
  await page.getByRole('heading',{name:'今天想吃什么？'}).waitFor();
}

async function navigate(page, name) {
  await page.locator('#nav').getByRole('button',{name,exact:true}).tap();
}

async function layout(page, width) {
  const metrics = await page.evaluate(() => ({
    body:document.documentElement.scrollWidth, screen:window.innerWidth,
    touch:window.receivedTouch, broken:document.querySelectorAll('[data-image-error]').length
      + [...document.images].filter(im => im.complete && !im.naturalWidth).length,
  }));
  assert.equal(metrics.screen,width);
  assert.ok(metrics.body <= width,`Page overflows: ${metrics.body} > ${width}`);
  assert.equal(metrics.touch,true);
  assert.equal(metrics.broken,0);
}

async function run() {
  const portrait = devices['iPad Pro 11'];
  const landscape = devices['iPad Pro 11 landscape'];
  const port = await portNumber();
  const url = 'http://127.0.0.1:' + port;
  const dir = await mkdtemp(path.join(tmpdir(),'family-menu-test-'));
  const service = spawn(python, ['-m','menu'], {cwd:root, stdio:['ignore','ignore','inherit'],
    env:{...process.env,MENU_DATA_DIR:dir,MENU_PORT:String(port),MENU_HOST:'127.0.0.1',
      MENU_ADMIN_PASSWORD:adminPassword,MENU_FAMILY_CODE:familyCode,MENU_SECRET_KEY:'local-ipad-test-signing-key'}});
  let browser;
  try {
    await waitForServer(url,service);
    const heic = path.join(dir,'IMG_0001.HEIC');
    execFileSync(python,['-c','from PIL import Image; from pillow_heif import from_pillow; import sys; image = Image.open(sys.argv[1]); image.thumbnail((640,640)); from_pillow(image).save(sys.argv[2])',
      path.join(root,'menu/web/food/tomato-egg.jpg'),heic]);
    await mkdir(output,{recursive:true});
    browser = await (process.env.MENU_TEST_WEBKIT === '1' ? webkit : chromium).launch();
    const engine = browser.browserType().name();
    const member = await browser.newPage(portrait);
    await member.addInitScript(() => document.addEventListener('touchstart',() => { window.receivedTouch = true; },true));
    const errors = [];
    member.on('pageerror',error => errors.push(error.message));
    await member.goto(url);
    await login(member,'member',familyCode,'iPad 家人');
    const dailyDishes = member.getByRole('region',{name:'推荐菜品'});
    const dailySoup = member.getByRole('region',{name:'今日汤品'});
    await dailyDishes.locator('.card').first().waitFor();
    assert.equal(await dailyDishes.locator('.card').count(),4);
    assert.equal(await dailySoup.locator('.card').count(),1);
    await layout(member,834);
    await member.screenshot({path:path.join(output,engine + '-portrait-today.png')});
    await navigate(member,'找菜');
    await member.getByText(/找到 \d+ 道菜/).waitFor({timeout:4000});
    const searchCards = member.locator('#results .card');
    assert.ok(await searchCards.count() >= 300);
    assert.equal(await searchCards.locator('.card-image img').count(), await searchCards.count());
    const firstSearchPhoto = searchCards.locator('.card-image img').first();
    assert.equal(await firstSearchPhoto.evaluate(img => getComputedStyle(img).objectFit),'contain');
    await layout(member,834);
    await member.screenshot({path:path.join(output,engine + '-portrait-search.png')});
    const lastCard = searchCards.last();
    await lastCard.getByRole('button',{name:/ 想吃$/}).scrollIntoViewIfNeeded();
    const searchScroll = await member.evaluate(() => window.scrollY);
    assert.ok(searchScroll > 0);
    await lastCard.getByRole('button',{name:/ 想吃$/}).tap();
    await lastCard.getByRole('button',{name:/ 撤销想吃$/}).waitFor();
    assert.ok(Math.abs(await member.evaluate(() => window.scrollY) - searchScroll) < 2);
    await lastCard.getByRole('button',{name:/ 撤销想吃$/}).tap();
    await lastCard.getByRole('button',{name:/ 想吃$/}).waitFor();
    await member.getByLabel('菜系',{exact:true}).selectOption('江西菜');
    await member.getByRole('button',{name:'南昌拌粉',exact:true}).waitFor({timeout:3000});
    assert.ok(await searchCards.count() >= 5);
    assert.equal(await searchCards.getByRole('button',{name:'东北地三鲜',exact:true}).count(),0);
    await member.getByLabel('食材分类',{exact:true}).selectOption('meat:duck');
    await member.getByRole('button',{name:'赣味啤酒鸭',exact:true}).tap();
    assert.equal(await searchCards.getByRole('button',{name:'南昌拌粉',exact:true}).count(),0);
    const bloodDuck = member.getByRole('dialog');
    await bloodDuck.getByRole('img',{name:'赣味啤酒鸭实拍参考'}).waitFor();
    await bloodDuck.getByRole('button',{name:'关闭',exact:true}).tap();
    await member.getByLabel('菜系',{exact:true}).selectOption('东北菜');
    await member.getByLabel('食材分类',{exact:true}).selectOption('vegetables');
    await member.getByRole('button',{name:'东北地三鲜',exact:true}).tap();
    assert.equal(await searchCards.getByRole('button',{name:'东北锅包肉',exact:true}).count(),0);
    await member.getByRole('button',{name:'查看完整参考图'}).tap();
    await member.getByRole('heading',{name:'东北地三鲜 · 卖家秀'}).waitFor();
    await member.locator('dialog img.full-image').evaluate(img=>img.decode());
    await member.getByRole('button',{name:'关闭',exact:true}).tap();
    await member.getByLabel('菜系',{exact:true}).selectOption('');
    await member.getByLabel('食材分类',{exact:true}).selectOption('');
    await member.getByLabel('搜菜名、食材、口味或做法').fill('番茄');
    await member.getByRole('button',{name:'搜索',exact:true}).tap();
    await member.getByRole('button',{name:'番茄炒蛋 想吃'}).waitFor();
    const searchForm = await member.locator('form[data-form="search"]').elementHandle();
    await member.getByLabel('搜菜名、食材、口味或做法').fill('番茄 临时输入');
    await member.getByRole('button',{name:'番茄炒蛋 想吃'}).tap();
    await member.getByRole('button',{name:'番茄炒蛋 撤销想吃'}).waitFor();
    assert.equal(await searchForm.evaluate(form => form.isConnected), true, '点菜后应保留当前搜索界面');
    assert.equal(await member.getByLabel('搜菜名、食材、口味或做法').inputValue(),'番茄 临时输入');
    assert.equal(await member.locator('#nav [aria-current="page"]').innerText(),'找菜');
    await member.getByRole('button',{name:'番茄炒蛋',exact:true}).tap();
    const dishDetail = member.getByRole('dialog');
    await dishDetail.getByRole('button',{name:'番茄炒蛋 撤销想吃'}).tap();
    await dishDetail.getByRole('button',{name:'番茄炒蛋 想吃'}).waitFor();
    assert.equal(await dishDetail.getByRole('heading',{name:'番茄炒蛋',exact:true}).count(),1);
    await dishDetail.getByRole('button',{name:'关闭',exact:true}).tap();
    const tomatoWish = member.getByRole('button',{name:'番茄炒蛋 想吃'});
    await tomatoWish.waitFor();
    assert.equal(await searchForm.evaluate(form => form.isConnected), true, '撤销后应保留当前搜索界面');
    await tomatoWish.tap();
    await member.getByRole('button',{name:'番茄炒蛋 撤销想吃'}).waitFor();
    await navigate(member,'本周想吃');
    await member.getByText('1 人想吃 · iPad 家人').waitFor();
    const weeklyPhoto = member.getByRole('img',{name:'番茄炒蛋实拍参考'});
    await weeklyPhoto.waitFor({timeout:4000});
    assert.equal(await weeklyPhoto.evaluate(im => getComputedStyle(im).objectFit),'contain');
    assert.equal(await member.getByRole('button',{name:'安排餐次'}).count(),0);
    await layout(member,834);
    await member.screenshot({path:path.join(output,engine + '-portrait-week.png')});
    await member.getByRole('button',{name:'番茄炒蛋',exact:true}).tap();
    await member.getByRole('heading',{name:'卖家秀 · 参考成品'}).waitFor();
    await member.getByRole('heading',{name:'买家秀 · 我家实做'}).waitFor();
    await member.getByRole('button',{name:'查看完整参考图'}).tap({timeout:4000});
    await member.getByRole('heading',{name:'番茄炒蛋 · 卖家秀'}).waitFor();
    await member.locator('dialog img.full-image').evaluate(img=>img.decode());
    await member.getByRole('button',{name:'返回菜谱'}).tap();
    await member.getByRole('heading',{name:'番茄炒蛋',exact:true}).waitFor();
    await member.getByRole('button',{name:'关闭',exact:true}).tap();

    const cook = await browser.newPage(landscape);
    await cook.addInitScript(() => document.addEventListener('touchstart',() => { window.receivedTouch = true; },true));
    cook.on('pageerror',error => errors.push(error.message));
    await cook.goto(url);
    await login(cook,'admin',adminPassword);
    await layout(cook,1194);
    await navigate(cook,'找菜');
    await cook.getByLabel('菜系',{exact:true}).selectOption('山东菜');
    await cook.getByLabel('食材分类',{exact:true}).selectOption('seafood:fish');
    await cook.getByRole('button',{name:'搜索',exact:true}).tap();
    await cook.getByRole('button',{name:'鲁式收汁烧鲅鱼',exact:true}).waitFor();
    await layout(cook,1194);
    await navigate(cook,'本周想吃');
    await cook.getByRole('button',{name:'安排餐次'}).tap();
    await cook.getByRole('dialog').getByRole('heading',{name:'安排餐次'}).waitFor();
    await cook.getByLabel('餐次',{exact:true}).selectOption('sat-dinner');
    await cook.getByLabel('份数',{exact:true}).fill('4');
    await cook.getByRole('button',{name:'保存安排'}).tap();
    await cook.getByText('4 人份').waitFor();
    const planPhoto = cook.getByRole('img',{name:'番茄炒蛋实拍参考'});
    await planPhoto.waitFor({timeout:4000});
    assert.equal(await planPhoto.evaluate(im => getComputedStyle(im).objectFit),'contain');
    await cook.getByRole('checkbox',{name:'番茄 · 4 个'}).tap();
    assert.equal(await cook.getByRole('checkbox',{name:'番茄 · 4 个'}).isChecked(),true);
    await layout(cook,1194);
    await cook.screenshot({path:path.join(output,engine + '-landscape-plan.png')});
    await cook.getByRole('button',{name:'做完了'}).tap();
    await cook.getByLabel('做法心得').fill('这次少放糖，家人说刚好。');
    await cook.locator('input[name=photo]').setInputFiles(heic);
    await cook.getByRole('button',{name:'保存实做记录'}).tap();
    await cook.getByRole('heading',{name:'实做相册',exact:true}).waitFor();
    await cook.getByRole('img',{name:'我家实做'}).waitFor();
    await cook.waitForFunction(() => document.querySelector('.photo-frame img')?.naturalWidth > 0);
    await cook.getByRole('button',{name:'查看番茄炒蛋的实做照片'}).tap();
    await cook.getByRole('heading',{name:'番茄炒蛋 · 买家秀'}).waitFor();
    await cook.getByRole('button',{name:'关闭',exact:true}).tap();
    await cook.getByRole('button',{name:'保存评价'}).tap();
    await cook.getByText('掌勺人 5 星').waitFor();
    await layout(cook,1194);
    await cook.screenshot({path:path.join(output,engine + '-landscape-memories.png')});
    await cook.reload();
    await cook.getByRole('heading',{name:'今天想吃什么？'}).waitFor();
    await navigate(cook,'实做相册');
    await cook.getByText('这次少放糖，家人说刚好。',{exact:false}).waitFor();
    await cook.getByRole('img',{name:'我家实做'}).waitFor();
    await navigate(cook,'找菜');
    await cook.getByLabel('我家做过').check();
    await cook.getByRole('button',{name:'搜索',exact:true}).tap();
    await cook.getByRole('button',{name:'番茄炒蛋',exact:true}).tap();
    await cook.getByRole('heading',{name:'卖家秀 · 参考成品'}).waitFor();
    await cook.getByRole('heading',{name:'买家秀 · 我家实做'}).waitFor();
    await cook.screenshot({path:path.join(output,engine + '-landscape-comparison.png')});
    assert.deepEqual(errors,[]);
    console.log(`PASS iPad Pro 11 834×1194 / 1194×834 · ${engine} · touch, search, wishes, plan, shopping, HEIC photo, rating, reload, comparison`);
    console.log(output);
  } finally {
    if (browser) await browser.close();
    if (service.exitCode === null && service.pid) {
      const exited = once(service,'exit');
      service.kill();
      await exited;
    }
    if (path.dirname(dir) === path.resolve(tmpdir()) && path.basename(dir).startsWith('family-menu-test-')) {
      await rm(dir,{recursive:true,force:true,maxRetries:3});
    }
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
