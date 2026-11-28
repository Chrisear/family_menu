const $ = (selector) => document.querySelector(selector);
const main = $('#main');
const modal = $('#dialog');
const body = $('#dialog-body');
const slots = {'sat-lunch':'周六午餐', 'sat-dinner':'周六晚餐', 'sun-lunch':'周日午餐', 'sun-dinner':'周日晚餐'};
const courseLabels = {vegetable:'蔬菜', protein:'蛋白质菜', soup:'汤'};
const state = { page:'today', scope:'local', filters:{}, recipes:{}, cuisines:[], cuisineStyles:[], foodCategories:[], foodTypes:{}, weekData:null, activeWeek:'', mine:false };
let toastTimer;
let searchWishRefresh = Promise.resolve();
let searchRequest = 0;

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[char]));
}
function selected(a, b) { return String(a) === String(b) ? ' selected' : ''; }
function button(label, action, props = '', style = '') {
  return `<button type="button" class="button ${style}" data-action="${action}" ${props}>${label}</button>`;
}
function heading(title, description = '', kicker = '') {
  return `<div class="heading">${kicker ? `<p class="kicker">${esc(kicker)}</p>` : ''}
    <h1>${title}</h1>${description ? `<p class="muted">${description}</p>` : ''}</div>`;
}
function blank(message) { return `<p class="panel empty">${esc(message)}</p>`; }
function id(value) { return `data-id="${esc(value)}"`; }
function image(url, alt, extra = '') { return `<img src="${esc(url)}" alt="${esc(alt)}" ${extra}>`; }
function link(url, name) {
  return url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(name)}</a>` : '';
}
function formatDate(day) {
  return new Intl.DateTimeFormat('zh-CN', {month:'long', day:'numeric', weekday:'long', timeZone:'Asia/Shanghai'})
    .format(new Date(day + 'T12:00:00+08:00'));
}
function weekLabel(week) {
  const end = new Date(week + 'T12:00:00+08:00');
  end.setUTCDate(end.getUTCDate() + 6);
  return week + ' ～ ' + end.toISOString().slice(0,10);
}
function notify(message) {
  if (modal.open) {
    $('#dialog-status').textContent = message;
    return;
  }
  $('#toast').textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('#toast').textContent = ''; }, 3800);
}
async function api(path, method = 'GET', data) {
  const json = data !== undefined && !(data instanceof FormData);
  const response = await fetch('/api/' + path, {
    method, headers: json ? {'Content-Type':'application/json'} : {},
    body: json ? JSON.stringify(data) : data,
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || '操作失败，请稍后重试');
  return result;
}
function keep(recipes) {
  for (const recipe of recipes) state.recipes[recipe.id] = recipe;
  return recipes;
}
function voteStatus(recipe) {
  return state.weekData?.wishes.find(wish => wish.recipe.id === recipe.id);
}
function wishControl(recipe) {
  const wish = voteStatus(recipe);
  if (recipe.external && !wish && !state.localIds?.has(recipe.id)) {
    return {text:'加入本周想吃', action:'save-external', style:'primary'};
  }
  const mine = Boolean(wish?.mine);
  return {text:mine ? '✓ 已选' : '＋ 想吃', action:'wish', style:mine ? 'selected' : 'primary',
    pressed:String(mine), label:recipe.name + (mine ? ' 撤销想吃' : ' 想吃')};
}
function wishButton(recipe) {
  const control = wishControl(recipe);
  const accessibility = control.label ? ` aria-pressed="${control.pressed}" aria-label="${esc(control.label)}"` : '';
  return button(control.text,control.action,id(recipe.id) + accessibility,control.style);
}
function photo(recipe, attributes = '') {
  return recipe.reference
    ? image(recipe.reference.image, recipe.name + '实拍参考', attributes)
    : recipe.made_photo ? image(recipe.made_photo, recipe.name + '我家实做', attributes) : '';
}
function dishThumbnail(recipe) {
  const content = photo(recipe);
  return content ? `<button class="dish-thumb" type="button" data-action="recipe" ${id(recipe.id)}
    aria-label="查看${esc(recipe.name)}的照片">${content}</button>` : '';
}
function metadata(recipe) {
  return esc([recipe.cuisine, recipe.method, recipe.tastes.join(' / '), recipe.minutes ? recipe.minutes + ' 分钟' : '', recipe.difficulty].filter(Boolean).join(' · '));
}
function cuisineChoices(value, emptyLabel) {
  const option = cuisine => `<option value="${esc(cuisine)}"${selected(value,cuisine)}>${esc(cuisine)}</option>`;
  const regional = state.cuisines.filter(cuisine => !state.cuisineStyles.includes(cuisine));
  return `<option value="">${emptyLabel}</option><optgroup label="中式地方菜">${regional.map(option).join('')}</optgroup>
    <optgroup label="家常与其他风味">${state.cuisineStyles.map(option).join('')}</optgroup>`;
}
function card(recipe) {
  const wish = voteStatus(recipe);
  const attributes = 'loading="lazy" decoding="async"';
  const visual = photo(recipe, attributes);
  const label = recipe.reference ? '卖家秀 · 实拍' : '买家秀 · 我家实做';
  const scale = recipe.reference?.preview_scale;
  const preview = typeof scale === 'number' && scale >= 1 && scale <= 1.4 ? `style="--preview-scale:${scale}"` : '';
  return `<article class="card">
    <button class="card-image" data-action="recipe" ${id(recipe.id)} ${preview} aria-label="查看${esc(recipe.name)}">${visual}</button>
    <div class="card-content">
      ${label ? `<p class="image-label">${[courseLabels[recipe.course],label].filter(Boolean).join(' · ')}</p>` : ''}
      <button class="title-button" data-action="recipe" ${id(recipe.id)}>${esc(recipe.name)}</button>
      <p class="muted small">${metadata(recipe)}</p>
      ${recipe.reasons ? `<p class="reason small">${esc(recipe.reasons.join(' · '))}</p>` : ''}
      ${recipe.made ? `<p class="muted small">${recipe.made_photo ? image(recipe.made_photo, '我家实做', 'class="mini-photo"') : ''} 我家做过 ${recipe.made} 次</p>` : ''}
      <div class="card-actions"><span class="small muted">${wish ? wish.votes + ' 人想吃' : ''}</span>${wishButton(recipe)}</div>
    </div></article>`;
}
function login() {
  main.innerHTML = `<div class="login">${image('/assets/food/tomato-egg.jpg', '番茄炒蛋', 'class="login-photo"')}
    <div class="login-copy"><p class="kicker">江苏无锡 · 家庭菜单</p><h1>家里吃什么</h1>
    <p class="muted">平时点想吃的菜，周末一起开饭。</p>
    <form data-form="login"><label>进入方式<select name="role"><option value="member">家人</option><option value="admin">掌勺人</option></select></label>
      <label data-name>昵称<input name="name" maxlength="24" placeholder="例如：妈妈" autocomplete="username" required></label>
      <label>口令<input name="code" type="password" autocomplete="current-password" aria-describedby="access-hint" required></label>
      <p id="access-hint" class="small muted">在运行家庭菜单的电脑上执行 <code>project.bat access</code>，复制所选身份对应的完整口令。</p>
      <button class="button primary">进入家庭菜单</button>
    </form><p class="small muted">封面摄影：${link('https://www.pexels.com/photo/delicious-chinese-tomato-and-egg-stir-fry-29529570/', '木 灬 / Pexels')}</p></div></div>`;
}
async function loadWeek() {
  const data = await api('week' + (state.activeWeek ? '?week=' + encodeURIComponent(state.activeWeek) : ''));
  state.weekData = data;
  state.currentWeek = data.current;
  keep(data.wishes.map(wish => wish.recipe));
  keep(data.plan.map(item => item.detail));
  state.localIds ||= new Set();
  for (const wish of data.wishes) state.localIds.add(wish.recipe.id);
  for (const item of data.plan) state.localIds.add(item.recipe);
}
async function refreshAfterWish(recipeId) {
  if (state.page !== 'search') {
    await render();
    if (modal.open) await recipeDialog(recipeId);
    return;
  }
  // Keep successive picks in order when several buttons are tapped before a response arrives.
  const refresh = searchWishRefresh.catch(() => {}).then(async () => {
    if (state.page !== 'search') return;
    await loadWeek();
    if (state.page !== 'search') return;
    const recipe = state.recipes[recipeId];
    const control = wishControl(recipe);
    const wish = voteStatus(recipe);
    for (const node of document.querySelectorAll('#results button[data-id], #dialog button[data-id]')) {
      if (node.dataset.id !== recipeId || !['wish','save-external'].includes(node.dataset.action)) continue;
      node.textContent = control.text;
      node.dataset.action = control.action;
      node.classList.toggle('selected',control.style === 'selected');
      node.classList.toggle('primary',control.style === 'primary');
      if (control.label) {
        node.setAttribute('aria-label',control.label);
        node.setAttribute('aria-pressed',control.pressed);
      }
      const count = node.closest('.card-actions')?.querySelector('span');
      if (count) count.textContent = wish ? wish.votes + ' 人想吃' : '';
    }
  });
  searchWishRefresh = refresh;
  await refresh;
}
async function renderToday(refresh) {
  const {day, recipes, missing, notice} = await api('today', refresh ? 'POST' : 'GET');
  keep(recipes);
  state.localIds ||= new Set();
  for (const recipe of recipes) state.localIds.add(recipe.id);
  const dishes = recipes.filter(recipe => recipe.course !== 'soup');
  const soup = recipes.find(recipe => recipe.course === 'soup');
  const unavailable = Object.entries(missing).map(([course, count]) => `${count} 道${courseLabels[course]}`).join('、');
  main.innerHTML = heading('今天想吃什么？', '两道蔬菜、两道蛋白质菜和一道汤，本周菜品和主食材不重复。', '江苏无锡 · ' + formatDate(day))
    + `<div class="split section-bar"><h2>今日四菜一汤</h2>
       <div class="toggle">${button('换一批', 'refresh')}${button('找菜', 'navigate', 'data-target="search"')}</div></div>`
    + (notice ? `<p class="panel reason" role="status">${esc(notice)}</p>` : '')
    + (unavailable ? blank('符合忌口和本周去重条件的候选不足，缺少 ' + unavailable + '。') : '')
    + (dishes.length ? `<section class="meal-course meal-dishes" aria-label="推荐菜品"><div class="grid">${dishes.map(card).join('')}</div></section>` : '')
    + (soup ? `<section class="meal-course" aria-labelledby="soup-heading"><h2 id="soup-heading">今日汤品</h2>
          <div class="grid soup-grid">${card(soup)}</div></section>` : '');
}
function renderSearch() {
  const remote = state.scope === 'remote';
  const filters = state.filters;
  const option = (value, label) => `<option value="${esc(value)}"${selected(filters.category,value)}>${esc(label)}</option>`;
  const categories = state.foodCategories.map(({id: value, label}) => {
    const types = state.foodTypes[value];
    return types ? `<optgroup label="${esc(label)}">${option(value,label + '（全部）')}
      ${types.map(type => option(value + ':' + type.id,type.label)).join('')}</optgroup>` : option(value,label);
  }).join('');
  const controls = `<form class="filters${remote ? ' remote-filters' : ''}" data-form="search">
    <label class="query">${remote ? '联网搜索' : '搜菜名、食材、口味或做法'}<input name="q" type="search" value="${esc(filters.q)}" placeholder="${remote ? '例如：宫保鸡丁、tofu' : '例如：番茄、清淡、慢炖'}"></label>
    ${remote ? '' : `<label>菜系<select name="cuisine" aria-label="菜系">${cuisineChoices(filters.cuisine,'全部菜系')}</select></label>
      <label>食材分类<select name="category" aria-label="食材分类"><option value="">全部分类</option>${categories}</select></label>
      <label>耗时<select name="minutes"><option value="">不限</option>${[20,30,60].map(n => `<option value="${n}"${selected(filters.minutes,n)}>${n} 分钟内</option>`).join('')}</select></label>
      <label>难度<select name="difficulty"><option value="">不限</option>${['简单','进阶'].map(n => `<option${selected(filters.difficulty,n)}>${n}</option>`).join('')}</select></label>
      <label class="checkline"><input name="made" type="checkbox" value="1" ${filters.made ? 'checked' : ''}>我家做过</label>`}
    <button class="button primary">搜索</button></form>`;
  main.innerHTML = heading('找菜') + `<div class="toggle">
    ${button('家庭菜谱','scope','data-target="local"',remote ? '' : 'selected')}
    ${button('发现新菜','scope','data-target="remote"',remote ? 'selected' : '')}</div>`
    + controls + '<div id="results" class="search-results" aria-live="polite"></div>';
  return renderSearchResults();
}
function searchWithFilters(fields) {
  state.filters = Object.fromEntries(Object.entries(fields).map(([name,value]) => [name,value.trim()])
    .filter(([,value]) => value));
  return renderSearchResults();
}
async function renderSearchResults() {
  const request = ++searchRequest;
  const remote = state.scope === 'remote';
  const filters = state.filters;
  const results = $('#results');
  if (remote && !filters.q) {
    results.innerHTML = blank('输入菜名或食材，查找 TheMealDB 社区菜谱。海外菜谱的中文关键词覆盖有限。');
    return;
  }
  results.innerHTML = '<p class="empty">正在找菜…</p>';
  try {
    const data = remote ? (await api('discover?q=' + encodeURIComponent(filters.q))).recipes
      : await api('recipes?' + new URLSearchParams(filters));
    if (request !== searchRequest || !results.isConnected) return;
    if (!remote) {
      state.localIds ||= new Set();
      for (const recipe of data) state.localIds.add(recipe.id);
    }
    keep(data);
    if (!data.length) {
      results.innerHTML = blank('没有找到符合条件且带实拍的菜谱。');
      return;
    }
    results.innerHTML = `<p class="muted small">找到 ${data.length} 道菜</p>
      <div class="grid">${data.map(card).join('')}</div>`;
  } catch (error) {
    if (request === searchRequest && results.isConnected) results.innerHTML = blank(error.message);
  }
}
function historyPicker(data) {
  return data.history.length
    ? `<label class="small">查看周次 <select id="history"><option value="">本周</option>${data.history.map(week =>
      `<option value="${week}"${selected(data.week,week)}>${weekLabel(week)}</option>`).join('')}</select></label>`
    : '';
}
function renderWeek() {
  const data = state.weekData;
  const active = data.week === data.current;
  const wishes = data.wishes.filter(wish => !state.mine || wish.mine);
  main.innerHTML = heading('本周想吃', weekLabel(data.week)) + `<div class="split section-bar">
    ${button(state.mine ? '显示全部' : '只看我的', 'mine', '', state.mine ? 'selected' : '')}
    ${historyPicker(data)}</div>` + (wishes.length ? `<div class="panel list">${wishes.map(wish => {
      const planned = data.plan.filter(item => item.recipe === wish.recipe.id).map(item => slots[item.slot]).join('、');
      const thumbnail = dishThumbnail(wish.recipe);
      return `<article class="row dish-row${thumbnail ? '' : ' no-dish-image'}">${thumbnail}<div><button class="title-button" data-action="recipe" ${id(wish.recipe.id)}>${esc(wish.recipe.name)}</button>
        <p class="small muted">${wish.votes} 人想吃 · ${esc(wish.members.join('、'))}${planned ? ' · 已安排' + planned : ''}</p></div>
        ${active ? `<div class="toggle dish-actions">${wishButton(wish.recipe)}${admin() ? button('安排餐次','schedule',id(wish.recipe.id)) : ''}</div>` : ''}</article>`;
    }).join('')}</div>` : blank(state.mine ? '这一周你还没有点菜。' : '这一周还没有人点菜。'));
}
function admin() { return state.user?.role === 'admin'; }
function renderPlan() {
  const data = state.weekData;
  const edit = admin() && data.week === data.current;
  main.innerHTML = heading('周末安排', weekLabel(data.week)) + `<div class="split section-bar">
    ${edit ? button('从菜谱添加', 'choose-plan', '', 'primary') : ''}${historyPicker(data)}</div>
    <div class="plan-grid">${Object.entries(slots).map(([slot,label]) => `<section class="panel slot"><h2>${label}</h2>
      ${data.plan.filter(item => item.slot === slot).map(item => {
        const thumbnail = dishThumbnail(item.detail);
        return `<div class="row dish-row${thumbnail ? '' : ' no-dish-image'}">
        ${thumbnail}
        <div><button class="title-button" data-action="recipe" ${id(item.recipe)}>${esc(item.detail.name)}</button>
        <p class="small muted">${item.servings} 人份${item.record ? ' · 已做' : ''}</p></div>
        ${edit ? `<div class="toggle dish-actions">${item.record ? button('补照片', 'add-photo', id(item.record)) :
          button('调整','edit-plan',id(item.id)) + button('做完了','cook',id(item.id),'primary')}</div>` : ''}</div>`;
      }).join('') ||
          '<p class="muted">待安排</p>'}</section>`).join('')}</div>
    <section class="panel shopping"><h2>采购清单</h2>${data.shopping.length ?
      data.shopping.map(item => `<div class="row"><label class="checkline"><input type="checkbox" data-shopping="${esc(item.key)}"
        ${item.checked ? 'checked' : ''} ${edit ? '' : 'disabled'}>${esc(item.name)} · ${item.amount === null ? '' : esc(Math.round(item.amount*100)/100) + ' '}${esc(item.unit)}</label>
        <span class="small muted">${esc(item.recipes.join('、'))}</span></div>`).join('') : '<p class="muted">安排餐次后生成。</p>'}</section>`;
}
function recordView(record, returnRecipe = '') {
  return `<article class="record"><div class="split"><div><h3>${esc(record.detail.name)}</h3>
    <p class="muted small">${esc(record.cooked.slice(0,10))}${record.note ? ' · ' + esc(record.note) : ''}</p></div>
    ${admin() ? button('补照片','add-photo',id(record.id)) : ''}</div>
    ${record.photos.length ? `<div class="photo-grid">${record.photos.map(p =>
      `<div><button type="button" class="photo-frame" data-action="view-cooked-photo"
        data-full="${esc(p.full)}" data-name="${esc(record.detail.name)}" ${id(returnRecipe)}
        aria-label="查看${esc(record.detail.name)}的实做照片">${image(p.thumb,'我家实做')}</button>
      ${admin() ? button('删除照片','delete-photo',id(p.id),'danger') : ''}</div>`).join('')}</div>` :
      '<p class="muted small">还没上传照片。</p>'}
    ${record.ratings.length ? `<p class="muted small">${esc(record.ratings.map(r => r.name + ' ' + r.stars + ' 星').join(' · '))}</p>` : ''}
    <form data-form="rating" ${id(record.id)}><div class="toggle"><select name="stars" aria-label="星级评价">
      ${[5,4,3,2,1].map(n => `<option value="${n}">${n} 星</option>`).join('')}</select>
      <button class="button">保存评价</button></div></form></article>`;
}
async function renderMemories() {
  const records = await api('records');
  main.innerHTML = heading('实做相册', '从第一次下厨开始，留住每一次的味道。')
    + (records.length ? `<div class="panel">${records.map(record => recordView(record)).join('')}</div>` : blank('还没有实做记录。到周末安排里，把做好的菜标记完成。'));
}
function header() {
  $('#nav').hidden = !state.user;
  for (const node of $('#nav').querySelectorAll('[data-page]')) {
    if (node.dataset.page === state.page) node.setAttribute('aria-current','page');
    else node.removeAttribute('aria-current');
  }
  $('#member').innerHTML = state.user ? `<span class="member-name">${esc(state.user.name)}</span>
    ${admin() ? '<button class="text-button" data-action="settings">设置</button>' : ''}
    <button class="text-button" data-action="logout">退出</button>` : '';
}
async function render(refresh = false) {
  header();
  if (!state.user) { login(); return; }
  await loadWeek();
  if (state.page === 'today') await renderToday(refresh);
  if (state.page === 'search') await renderSearch();
  if (state.page === 'week') renderWeek();
  if (state.page === 'plan') renderPlan();
  if (state.page === 'memories') await renderMemories();
}
function show(title, content) {
  body.innerHTML = `<h2 id="dialog-title">${esc(title)}</h2>${content}<p id="dialog-status" role="status" class="reason"></p>`;
  if (!modal.open) modal.showModal();
}
async function recipeDialog(recipeId) {
  const recipe = state.recipes[recipeId];
  if (!recipe) return;
  const records = voteStatus(recipe) || !recipe.external || state.localIds?.has(recipe.id)
    ? await api('records?recipe=' + encodeURIComponent(recipeId)) : [];
  const ingredients = recipe.ingredients.map(item => `<li>${esc(item.name)} · ${item.amount ?? ''} ${esc(item.unit)}</li>`).join('');
  show(recipe.name, `<p class="muted">${metadata(recipe)}${recipe.servings && !recipe.external ? ' · ' + recipe.servings + ' 人份' : ''}</p>
    <div class="toggle">${state.weekData.week === state.currentWeek ? wishButton(recipe) : ''}
      ${admin() && state.weekData.week === state.currentWeek && (!recipe.external || state.localIds?.has(recipe.id)) ? button('安排餐次','schedule',id(recipe.id)) : ''}
      ${admin() && recipe.external && state.localIds?.has(recipe.id) ? button('核对菜谱','review-recipe',id(recipe.id)) : ''}</div>
    <div class="compare${recipe.reference ? '' : ' single-photo'}">
      ${recipe.reference ? `<section><h3>卖家秀 · 参考成品</h3>
        <button type="button" class="recipe-photo" data-action="view-reference-photo" ${id(recipe.id)}
          aria-label="查看完整参考图">${photo(recipe)}<span class="photo-open-label" aria-hidden="true">查看大图</span></button>
      <p class="small">${link(recipe.reference.page,recipe.reference.author)} · ${link(recipe.reference.license,'图片使用说明')}</p>
      ${recipe.reference.note ? `<p class="small muted">${esc(recipe.reference.note)}</p>` : ''}</section>` : ''}
      <section><h3>买家秀 · 我家实做</h3>${records.length ? records.map(record => recordView(record, recipeId)).join('') : '<p class="muted">我家还没做过。</p>'}</section></div>
    ${recipe.source ? `<p class="small">${link(recipe.source, recipe.source_name + (recipe.external ? ' 原菜谱' : ' 菜谱参考'))}</p>` : ''}
    ${recipe.menu_source ? `<p class="small">${link(recipe.menu_source.page,'菜馆出处 · ' + recipe.menu_source.name)}</p>` : ''}
    ${recipe.external ? `<p class="muted">${recipe.complete ? '食材已核对。请按原网页用量和步骤制作。' : '请核对原料与用量。核对后可加入每日推荐。'}</p>` : ''}
    <h3>食材</h3><ul>${ingredients}</ul>${recipe.steps.length ? `<h3>做法</h3><ol>${recipe.steps.map(step => `<li>${esc(step)}</li>`).join('')}</ol>` : ''}`);
}
function photoDialog(name, url, kind, returnRecipe, reference) {
  show(name + ' · ' + kind, `<div class="photo-view">
    ${image(url, name + ' · ' + kind, 'class="full-image"')}
    <div class="split photo-view-actions">
      ${returnRecipe ? button('返回菜谱','recipe',id(returnRecipe)) : button('返回相册','close')}
      ${reference ? link(reference.page, '照片来源 · ' + reference.author) : ''}</div>
    ${reference?.note ? `<p class="muted small">${esc(reference.note)}</p>` : ''}</div>`);
  modal.scrollTop = 0;
}
function schedule(recipe, item) {
  const choices = Object.entries(slots).map(([value,label]) => `<option value="${value}"${selected(item?.slot,value)}>${label}</option>`).join('');
  show(item ? '调整餐次' : '安排餐次', `<p>${esc(recipe.name)}</p><form data-form="plan" ${id(recipe.id)} data-item="${item?.id ?? ''}">
    <label>餐次<select name="slot" aria-label="餐次">${choices}</select></label>
    <label>份数<input name="servings" type="number" min="1" max="30" value="${item?.servings ?? recipe.servings}" required></label>
    <div class="toggle"><button class="button primary">保存安排</button>${item ? button('移出菜单','remove-plan',id(item.id),'danger') : ''}</div></form>`);
}
function photoInput(required = false) {
  return `<label>${required ? '选择照片' : '上传实做照片（可稍后补）'}<input name="photo" type="file" accept="image/*,.heic,.heif" ${required ? 'required' : ''}></label>`;
}
async function showSettings() {
  const config = await api('settings');
  show('家庭设置', `<form data-form="settings">
    <label>家庭忌口与过敏食材<input name="excluded" value="${esc(config.excluded.join('、'))}" placeholder="例如：花生、虾"></label>
    <label>口味偏好<input name="preferences" value="${esc(config.preferences.join('、'))}" placeholder="例如：清淡、酸甜"></label>
    <p class="small muted">用顿号或逗号分隔。已登记食材会从推荐中排除。</p>
    <details><summary>无锡时令食材设置</summary>${Object.entries(config.seasons).map(([month,items]) =>
      `<label>${month} 月<input name="month-${month}" value="${esc(items.join('、'))}"></label>`).join('')}</details>
    <button class="button primary">保存设置</button></form>`);
}
async function navigate(page) {
  if (!state.user) return;
  state.page = page;
  state.activeWeek = '';
  if (modal.open) modal.close();
  await render();
  main.focus({preventScroll:true});
  window.scrollTo(0,0);
}
async function act(name, value, node) {
  const current = {week: state.currentWeek};
  switch (name) {
    case 'close': modal.close(); break;
    case 'navigate': await navigate(node.dataset.target); break;
    case 'recipe': await recipeDialog(value); break;
    case 'view-reference-photo': {
      const recipe = state.recipes[value];
      if (recipe?.reference) photoDialog(recipe.name,recipe.reference.image,'卖家秀',value,recipe.reference);
      break;
    }
    case 'view-cooked-photo':
      photoDialog(node.dataset.name,node.dataset.full,'买家秀',value);
      break;
    case 'refresh': await render(true); break;
    case 'scope': state.scope = node.dataset.target; state.filters = {}; await render(); break;
    case 'mine': state.mine = !state.mine; renderWeek(); break;
    case 'wish':
      await api('wishes/' + encodeURIComponent(value), voteStatus(state.recipes[value])?.mine ? 'DELETE' : 'PUT', current);
      await refreshAfterWish(value);
      break;
    case 'save-external': {
      const recipe = await api('discover','POST',{...current,id:value});
      keep([recipe]);
      state.localIds ||= new Set();
      state.localIds.add(value);
      await refreshAfterWish(value);
      break;
    }
    case 'schedule': schedule(state.recipes[value]); break;
    case 'review-recipe': {
      const recipe = state.recipes[value];
      show('核对菜谱', `<p>确认食材与做法后，这道菜可以进入每日推荐。</p>
        <form data-form="review-recipe" ${id(recipe.id)}>
          <label>主食材<input required name="main" value="${esc(recipe.main)}"></label>
          <label>做法<input required name="method" value="${recipe.method === '参见原菜谱' ? '' : esc(recipe.method)}" placeholder="例如：凉拌"></label>
          <label>口味<input name="tastes" value="${esc(recipe.tastes.join('、'))}" placeholder="例如：清淡、咸鲜"></label>
          <label>菜系<select name="cuisine">${cuisineChoices(recipe.cuisine,'未分类')}</select></label>
          <label>食材名称，每行一个<textarea required name="ingredients" rows="6">${esc(recipe.ingredients.map(item => item.name).join('\n'))}</textarea></label>
          <button class="button primary">保存核对结果</button></form>`);
      break;
    }
    case 'choose-plan': {
      const recipes = keep(await api('recipes'));
      show('从菜谱添加', `<form data-form="select-plan"><label>菜名<select name="recipe">
        ${recipes.map(recipe => `<option value="${esc(recipe.id)}">${esc(recipe.name)}</option>`).join('')}</select></label>
        <button class="button primary">选餐次</button></form>`);
      break;
    }
    case 'edit-plan': {
      const item = state.weekData.plan.find(item => item.id === Number(value));
      schedule(item.detail,item);
      break;
    }
    case 'remove-plan':
      await api('plan/' + value,'DELETE'); modal.close(); await render(); break;
    case 'cook':
      show('记录这次做菜', `<form data-form="cook" ${id(value)}><label>做法心得<textarea name="note" rows="3" maxlength="1500" placeholder="这次味道如何？"></textarea></label>
        ${photoInput()}<button class="button primary">保存实做记录</button></form>`);
      break;
    case 'add-photo':
      show('上传实做照片', `<form data-form="photo" ${id(value)}>${photoInput(true)}<button class="button primary">上传照片</button></form>`);
      break;
    case 'delete-photo':
      if (window.confirm('删除这张实做照片？')) { await api('photos/' + value,'DELETE'); if (modal.open) modal.close(); await render(); }
      break;
    case 'settings': await showSettings(); break;
    case 'logout':
      await api('logout','POST'); state.user = null; state.page = 'today'; await render(); break;
  }
}
document.addEventListener('click', async event => {
  const node = event.target.closest('button[data-action],button[data-page]');
  if (!node || node.disabled) return;
  node.disabled = true;
  try {
    if (node.dataset.page) await navigate(node.dataset.page);
    else await act(node.dataset.action, node.dataset.id, node);
  } catch (error) { notify(error.message); }
  finally { node.disabled = false; }
});
document.addEventListener('change', async event => {
  const node = event.target;
  try {
    if (node.form?.dataset.form === 'search' && node.matches('select, input[type="checkbox"]')) {
      await searchWithFilters(Object.fromEntries(new FormData(node.form)));
      return;
    }
    if (node.name === 'role') {
      const name = node.form.elements.name;
      name.required = node.value === 'member';
      name.closest('label').hidden = !name.required;
    }
    if (node.id === 'history') { state.activeWeek = node.value; await render(); }
    if (node.dataset.shopping) {
      node.disabled = true;
      try {
        await api('shopping','PUT',{week:state.currentWeek,key:node.dataset.shopping,checked:node.checked});
      } catch (error) { node.checked = !node.checked; throw error; }
      finally { node.disabled = false; }
    }
  } catch (error) { notify(error.message); }
});
function tags(text) { return text.split(/[、,，\n]/).map(word => word.trim()).filter(Boolean); }
async function upload(record, file) {
  const form = new FormData();
  form.set('photo',file);
  await api('records/' + record + '/photos','POST',form);
}
document.addEventListener('submit', async event => {
  const form = event.target;
  if (!form.dataset.form) return;
  event.preventDefault();
  const submit = form.querySelector('button:not([type="button"])');
  if (submit?.disabled) return;
  if (submit) submit.disabled = true;
  const fields = Object.fromEntries(new FormData(form));
  const value = form.dataset.id;
  try {
    switch (form.dataset.form) {
      case 'login':
        state.user = (await api('login','POST',fields)).user;
        await navigate('today'); break;
      case 'search':
        await searchWithFilters(fields); break;
      case 'select-plan': schedule(state.recipes[fields.recipe]); break;
      case 'review-recipe':
        keep([await api('recipes/' + value,'PATCH',{main:fields.main,method:fields.method,
          tastes:tags(fields.tastes),cuisine:fields.cuisine,
          ingredients:fields.ingredients.split(/\r?\n/).map(word => word.trim()).filter(Boolean)})]);
        await render();
        await recipeDialog(value);
        notify('菜谱已核对');
        break;
      case 'plan':
        await api(form.dataset.item ? 'plan/' + form.dataset.item : 'plan', form.dataset.item ? 'PATCH' : 'POST',
          {week:state.currentWeek,recipe_id:value,slot:fields.slot,servings:Number(fields.servings)});
        modal.close();
        await navigate('plan');
        notify('周末安排已保存');
        break;
      case 'cook': {
        const record = await api('plan/' + value + '/cook','POST',{note:fields.note});
        if (fields.photo?.size) {
          try { await upload(record.id,fields.photo); }
          catch (error) {
            await render();
            show('制作已记录，照片待补', `<p class="reason">${esc(error.message)}</p><form data-form="photo" ${id(record.id)}>${photoInput(true)}<button class="button primary">重新上传</button></form>`);
            break;
          }
        }
        modal.close();
        await navigate('memories');
        notify('实做记录已保存');
        break;
      }
      case 'photo':
        await upload(value,fields.photo);
        modal.close();
        await navigate('memories');
        notify('照片已保存');
        break;
      case 'rating':
        await api('records/' + value + '/rating','PUT',{stars:Number(fields.stars)});
        if (modal.open) modal.close();
        await render();
        notify('评价已保存'); break;
      case 'settings': {
        const seasons = Object.fromEntries(Object.entries(fields).filter(([key]) => key.startsWith('month-'))
          .map(([key,v]) => [key.slice(6),tags(v)]));
        await api('settings','PUT',{excluded:tags(fields.excluded),preferences:tags(fields.preferences),seasons});
        modal.close(); await render(); notify('家庭设置已保存'); break;
      }
    }
  } catch (error) { notify(error.message); }
  finally { if (submit) submit.disabled = false; }
});
document.addEventListener('error', event => {
  if (event.target instanceof HTMLImageElement) {
    const placeholder = document.createElement('span');
    placeholder.className = 'placeholder';
    placeholder.dataset.imageError = '';
    placeholder.textContent = '图片暂不可用';
    event.target.replaceWith(placeholder);
  }
}, true);

api('session').then(data => {
  state.user = data.user;
  state.cuisines = data.cuisines || [];
  state.cuisineStyles = data.cuisine_styles || [];
  state.foodCategories = data.food_categories || [];
  state.foodTypes = data.food_types || {};
  return render();
})
  .catch(error => { main.innerHTML = blank(error.message); });
