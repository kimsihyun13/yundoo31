(() => {
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
  const $ = (id) => document.getElementById(id);
  const state = { guildId: '', data: null, servers: [] };
  const fmt = (value) => Number(value || 0).toLocaleString('ko-KR');
  let toastTimer;

  $('logout-csrf').value = csrf;

  function toast(message, isError = false) {
    const node = $('toast');
    node.textContent = message;
    node.style.background = isError ? '#f1c1c1' : '#d2f0d7';
    node.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => node.classList.remove('show'), 2600);
  }

  async function api(url, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (options.method && options.method !== 'GET') headers['X-CSRF-Token'] = csrf;
    const response = await fetch(url, { credentials: 'same-origin', ...options, headers });
    if (response.status === 401) {
      location.href = '/login';
      throw new Error('로그인이 필요해.');
    }
    const payload = await response.json().catch(() => ({}));
    if (!response.ok || payload.ok === false) throw new Error(payload.error || '요청을 처리하지 못했어.');
    return payload;
  }

  function setNav(view) {
    document.querySelectorAll('.nav-item').forEach((item) => item.classList.toggle('active', item.dataset.view === view));
    document.querySelectorAll('.view').forEach((section) => section.classList.toggle('active', section.id === `view-${view}`));
    const titles = { overview: '대시보드', filter: '금지어 관리', users: '감지 통계', settings: '서버 설정' };
    $('page-title').textContent = titles[view] || '대시보드';
  }

  document.querySelectorAll('.nav-item').forEach((item) => item.addEventListener('click', (event) => {
    event.preventDefault();
    setNav(item.dataset.view);
  }));

  function renderChannels(channels, selected) {
    const options = ['<option value="">설정 안 함</option>', ...channels.map((channel) =>
      `<option value="${escapeAttr(channel.id)}"># ${escapeHtml(channel.name)}</option>`
    )].join('');
    $('welcome-channel').innerHTML = options;
    $('log-channel').innerHTML = options;
    $('welcome-channel').value = selected.welcome_channel_id || '';
    $('log-channel').value = selected.log_channel_id || '';
  }

  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
  }
  function escapeAttr(value) { return escapeHtml(value); }

  function renderTopUsers(users, targetId) {
    const target = $(targetId);
    if (!users.length) { target.innerHTML = '<div class="empty-state">아직 감지 기록이 없어.</div>'; return; }
    target.innerHTML = `<table class="data-table"><thead><tr><th>사용자</th><th>메시지</th><th>단어 일치</th></tr></thead><tbody>${users.map((user, i) => `
      <tr><td>${i + 1}. ${escapeHtml(user.name)}<div class="muted small">${escapeHtml(user.user_id)}</div></td><td>${fmt(user.messages)}</td><td class="number-cell">${fmt(user.matches)}</td></tr>`).join('')}</tbody></table>`;
  }

  function renderTerms(terms) {
    $('term-count').textContent = `${terms.length}개`;
    if (!terms.length) { $('term-list').innerHTML = '<div class="empty-state">등록된 금지어가 없어. 위에서 첫 단어를 추가해 봐.</div>'; return; }
    $('term-list').innerHTML = terms.map((term) => `
      <div class="term-item"><span class="term-name">${escapeHtml(term.term)}</span><span class="term-hits">${fmt(term.hits)}회 감지</span><button class="remove-button" type="button" data-remove-term="${escapeAttr(term.term)}">삭제</button></div>`).join('');
    $('term-list').querySelectorAll('[data-remove-term]').forEach((button) => button.addEventListener('click', async () => {
      if (!confirm(`'${button.dataset.removeTerm}' 항목을 삭제할까?`)) return;
      try {
        await api('/api/terms', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ guild_id: state.guildId, action: 'remove', term: button.dataset.removeTerm }) });
        toast('금지어를 삭제했어.'); await loadOverview();
      } catch (error) { toast(error.message, true); }
    }));
  }

  function renderDaily(rows) {
    const target = $('daily-chart');
    if (!rows.length || rows.every((row) => !row.messages && !row.matches)) { target.innerHTML = '<div class="empty-state">최근 7일간 감지 기록이 없어.</div>'; return; }
    const max = Math.max(1, ...rows.flatMap((row) => [row.messages, row.matches]));
    target.innerHTML = rows.map((row) => {
      const a = Math.max(row.messages ? 4 : 2, row.messages / max * 100);
      const b = Math.max(row.matches ? 4 : 2, row.matches / max * 100);
      return `<div class="bar-group"><div class="bar-pair"><div class="bar messages" style="height:${a}%" title="감지 메시지 ${fmt(row.messages)}"></div><div class="bar matches" style="height:${b}%" title="단어 일치 ${fmt(row.matches)}"></div></div><div class="bar-label">${escapeHtml(row.day.slice(5))}</div></div>`;
    }).join('');
  }

  function renderEvents(events) {
    const target = $('recent-events');
    if (!events.length) { target.innerHTML = '<div class="empty-state">아직 기록된 감지가 없어.</div>'; return; }
    target.innerHTML = `<table class="data-table"><thead><tr><th>사용자</th><th>채널</th><th>단어 일치</th><th>감지 단어</th><th>시간</th></tr></thead><tbody>${events.map((event) => `
      <tr><td>${escapeHtml(event.name)}<div class="muted small">${escapeHtml(event.user_id)}</div></td><td># ${escapeHtml(event.channel)}</td><td class="number-cell">${fmt(event.matches)}</td><td>${escapeHtml((event.terms || []).join(', '))}</td><td>${escapeHtml(new Date(event.created_at).toLocaleString('ko-KR'))}</td></tr>`).join('')}</tbody></table>`;
  }

  async function loadServers() {
    const result = await api('/api/servers');
    state.servers = result.servers;
    $('sidebar-status-dot').classList.toggle('online', result.bot_ready);
    $('sidebar-status-text').textContent = result.bot_ready ? '연두 온라인' : '연두 연결 중';
    if (!state.servers.length) {
      $('server-picker').innerHTML = '<option value="">연두가 참여 중인 서버가 없어</option>';
      return;
    }
    $('server-picker').innerHTML = state.servers.map((server) => `<option value="${escapeAttr(server.id)}">${escapeHtml(server.name)}</option>`).join('');
    if (!state.guildId || !state.servers.some((server) => server.id === state.guildId)) state.guildId = state.servers[0].id;
    $('server-picker').value = state.guildId;
  }

  async function loadOverview() {
    if (!state.guildId) return;
    const data = await api(`/api/overview?guild_id=${encodeURIComponent(state.guildId)}`);
    state.data = data;
    $('selected-guild-name').textContent = data.guild.name;
    $('stat-messages').textContent = fmt(data.stats.messages);
    $('stat-matches').textContent = fmt(data.stats.matches);
    $('stat-users').textContent = fmt(data.stats.users);
    $('stat-terms').textContent = fmt(data.stats.terms);
    $('filter-enabled').checked = data.settings.filter_enabled;
    renderTopUsers(data.top_users, 'top-users');
    renderTopUsers(data.top_users, 'all-users');
    renderDaily(data.daily);
    renderEvents(data.events);
    renderTerms(data.terms);
    renderChannels(data.channels, data.settings);
    $('sidebar-status-dot').classList.toggle('online', data.bot.ready);
    $('sidebar-status-text').textContent = data.bot.ready ? `연두 온라인 · ${data.bot.latency_ms ?? '?'}ms` : '연두 연결 중';
  }

  $('server-picker').addEventListener('change', async (event) => {
    state.guildId = event.target.value;
    try { await loadOverview(); } catch (error) { toast(error.message, true); }
  });
  $('refresh-button').addEventListener('click', async () => {
    try { await loadServers(); await loadOverview(); toast('최신 정보를 불러왔어.'); }
    catch (error) { toast(error.message, true); }
  });

  $('add-term-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const term = $('new-term').value.trim();
    if (!term) return;
    try {
      await api('/api/terms', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ guild_id: state.guildId, action: 'add', term }) });
      $('new-term').value = '';
      toast('금지어를 추가했어.'); await loadOverview();
    } catch (error) { toast(error.message, true); }
  });

  $('filter-enabled').addEventListener('change', async () => {
    try {
      await api('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ guild_id: state.guildId, filter_enabled: $('filter-enabled').checked, welcome_channel_id: $('welcome-channel').value, log_channel_id: $('log-channel').value }) });
      toast('감지 설정을 저장했어.');
    } catch (error) { $('filter-enabled').checked = ! $('filter-enabled').checked; toast(error.message, true); }
  });

  $('save-settings').addEventListener('click', async () => {
    try {
      const result = await api('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ guild_id: state.guildId, filter_enabled: $('filter-enabled').checked, welcome_channel_id: $('welcome-channel').value, log_channel_id: $('log-channel').value }) });
      $('settings-message').textContent = result.message;
      toast('서버 설정을 저장했어.');
    } catch (error) { $('settings-message').textContent = error.message; toast(error.message, true); }
  });

  $('user-lookup-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const id = $('user-id-input').value.trim();
    const target = $('user-result');
    try {
      const result = await api(`/api/user?guild_id=${encodeURIComponent(state.guildId)}&user_id=${encodeURIComponent(id)}`);
      const user = result.user;
      target.classList.remove('empty-state');
      target.innerHTML = `<div><strong>${escapeHtml(user.name)}</strong><div class="muted small">${escapeHtml(user.id)}</div></div>
        <div class="user-summary"><div class="mini-stat"><span>감지 메시지</span><strong>${fmt(user.messages)}</strong></div><div class="mini-stat"><span>단어 일치 횟수</span><strong>${fmt(user.matches)}</strong></div><div class="mini-stat"><span>등록된 단어</span><strong>${user.terms.length}개</strong></div></div>
        <div class="muted small" style="margin-top:12px">첫 감지: ${user.first_seen ? escapeHtml(new Date(user.first_seen).toLocaleString('ko-KR')) : '기록 없음'} · 마지막 감지: ${user.last_seen ? escapeHtml(new Date(user.last_seen).toLocaleString('ko-KR')) : '기록 없음'}</div>
        <div class="term-list" style="margin-top:13px">${user.terms.length ? user.terms.map((term) => `<div class="term-item"><span class="term-name">${escapeHtml(term.term)}</span><span class="term-hits">${fmt(term.hits)}회</span></div>`).join('') : '<div class="empty-state">단어별 기록이 없어.</div>'}</div>`;
    } catch (error) { target.classList.add('empty-state'); target.textContent = error.message; }
  });

  async function init() {
    try { await loadServers(); await loadOverview(); }
    catch (error) { toast(error.message, true); }
  }
  init();
})();
