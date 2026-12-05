// dsh-mu SMB 客户端插件（v0.3.0，随 smb 扩展安装）
//
// 右侧引导区一格「SMB 共享」：显示 \\<host>\workspace，点开可开通/改密码/停用。
// 账号 = 当前用户自己的 SMB 账号（平台用户 1:1），密码存在 Samba 的 tdbsam 里。
// 宿主要求 client 模块返回 { inject, apply }。
window.__ModuleLoader__.load({
  id: '@dsh-mu/dsh-client-smb',
  factory: (require) => {
    const react = require('react');
    const jsx = require('react/jsx-runtime');

    // 走扩展自己的站点：/smb/ 由网关代理到扩展的 unix socket，并注入身份头
    const api = async (payload) => {
      const action = payload.action || 'status';
      const path = action === 'status' ? '/ext/smb/u/status'
        : action === 'disable' ? '/ext/smb/u/disable'
        : action === 'passwd' ? '/ext/smb/u/passwd' : '/ext/smb/u/enable';
      const init = { method: action === 'status' ? 'GET' : 'POST',
                     credentials: 'same-origin',
                     headers: { 'content-type': 'application/json' } };
      if (action !== 'status') init.body = JSON.stringify({ password: payload.password });
      const res = await fetch(path, init);
      const text = await res.text();
      let doc = {};
      try { doc = JSON.parse(text); } catch (e) { doc = { raw: text }; }
      if (!res.ok) throw new Error(doc.error || doc.detail || ('HTTP ' + res.status));
      return doc;
    };

    // 同步复制：必须在点击的同一个"用户手势"里调用。
    // 之前是先 await fetch 再复制，手势已经失效 → navigator.clipboard 被拒；
    // 某些浏览器连 execCommand 也会因此失败。所以这里同步优先，clipboard 只做兜底。
    const copyTextSync = (text) => {
      let ok = false;
      try {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.cssText = 'position:fixed;top:0;left:-9999px;opacity:0';
        document.body.appendChild(ta);
        ta.select();
        ta.setSelectionRange(0, text.length);
        ok = !!(document.execCommand && document.execCommand('copy'));
        ta.remove();
      } catch (e) { ok = false; }
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).catch(() => {});
        }
      } catch (e) { /* ignore */ }
      return ok;
    };

    const toast = (msg) => {
      const el = document.createElement('div');
      el.textContent = msg;
      el.style.cssText = 'position:fixed;left:50%;bottom:40px;transform:translateX(-50%);'
        + 'padding:10px 16px;border-radius:10px;background:rgba(20,24,32,.92);color:#e6e8eb;'
        + 'font:13px/1.4 system-ui;z-index:2147483000;box-shadow:0 8px 30px rgba(0,0,0,.4)';
      document.body.appendChild(el);
      setTimeout(() => el.remove(), 2400);
    };

    const openOverlay = () => {
      const host = document.createElement('div');
      host.style.cssText = 'position:fixed;inset:0;z-index:2147482000;display:flex;'
        + 'align-items:center;justify-content:center;background:rgba(0,0,0,.45)';
      const box = document.createElement('div');
      box.style.cssText = 'width:min(520px,92vw);background:#171a21;color:#e6e8eb;'
        + 'border:1px solid #262b36;border-radius:14px;padding:20px 22px;'
        + 'font:14px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif';
      host.appendChild(box);
      host.addEventListener('click', (ev) => { if (ev.target === host) host.remove(); });
      document.body.appendChild(host);
      return { host, box, close: () => host.remove() };
    };

    const field = (label, type) => {
      const wrap = document.createElement('label');
      wrap.style.cssText = 'display:block;margin:10px 0';
      const span = document.createElement('span');
      span.textContent = label;
      span.style.cssText = 'display:block;font-size:12px;color:#9aa4b2;margin-bottom:4px';
      const input = document.createElement('input');
      input.type = type || 'password';
      input.autocomplete = 'new-password';
      input.style.cssText = 'width:100%;box-sizing:border-box;padding:8px 10px;border-radius:8px;'
        + 'border:1px solid #2b3240;background:#11141a;color:#e6e8eb;font-size:13px';
      wrap.appendChild(span);
      wrap.appendChild(input);
      return { wrap, input };
    };

    const button = (label, primary, onClick) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = label;
      b.style.cssText = 'padding:8px 14px;border-radius:9px;font-size:13px;cursor:pointer;'
        + (primary ? 'background:#3b82f6;border:1px solid #3b82f6;color:#fff'
                   : 'background:#1f2430;border:1px solid #2b3240;color:#d5dae2');
      b.addEventListener('click', onClick);
      return b;
    };

    // 打开 DSH 设置里的「SMB 共享」：先点账号菜单里的“设置”，再点左栏的“SMB 共享”
    const openSettingsSmb = () => {
      const clickByText = (text) => {
        for (const el of document.querySelectorAll('[role="menuitem"], button, li, a, div')) {
          // 不要点到我们自己的卡片（标题也叫 "SMB 共享"）→ 会无限开关设置 ✗
          if (el.closest && el.closest('[data-dsh-mu-smb]')) continue;
          if ((el.textContent || '').trim().startsWith(text)) { el.click(); return true; }
        }
        return false;
      };
      try {
        // DSH 的设置快捷键：Ctrl + Alt + ,
        document.dispatchEvent(new KeyboardEvent('keydown', {
          key: ',', code: 'Comma', ctrlKey: true, altKey: true, bubbles: true,
        }));
      } catch (e) { /* ignore */ }
      setTimeout(() => {
        if (!clickByText('SMB 共享')) {
          // 兜底：先点开账号菜单里的「设置」，再点左栏
          clickByText('设置');
          setTimeout(() => {
            if (!clickByText('SMB 共享')) toast('请打开 设置 → SMB 共享 完成开通');
          }, 350);
        }
      }, 400);
    };

    // 优先克隆原生引导区的入口格（与"工作区文件/新建终端"完全同款）；
    // 找不到原型时退回一张简洁卡片（不再模仿，风格差异明显）。
    // 文件面板头部动作（官方插槽 sidebar.right.tab.files.actions）
    const MAP_KEY = 'dshmu.smb.map.v1';
    const loadMap = () => {
      try {
        const raw = JSON.parse(localStorage.getItem(MAP_KEY) || '{}');
        return raw && typeof raw === 'object' ? raw : {};
      } catch (e) { return {}; }
    };
    const saveMap = (m) => {
      try { localStorage.setItem(MAP_KEY, JSON.stringify(m || {})); } catch (e) { /* ignore */ }
    };
    // 归一化本机根：W: / W:\dir / /Volumes/work；非法返回 ''
    const normLocal = (v) => {
      const s = String(v || '').trim();
      if (!s) return '';
      if (/^[A-Za-z]:$/.test(s)) return s[0].toUpperCase() + ':';
      if (/^[A-Za-z]:[\\/]/.test(s)) {
        return s[0].toUpperCase() + ':' + s.slice(2).replace(/[\\/]+$/, '');
      }
      if (s.startsWith('/')) return s.replace(/\/+$/, '');
      return '';
    };
    const jailUnder = (p, root) => {
      const r = String(root || '').replace(/\/+$/, '');
      return !!r && (p === r || p.startsWith(r + '/'));
    };
    const jailRel = (p, root) => {
      const r = String(root || '').replace(/\/+$/, '');
      return p === r ? '' : p.slice(r.length + 1);
    };
    const joinLocal = (root, rel) => {
      const posix = root.startsWith('/');
      const sep = posix ? '/' : '\\';
      if (!rel) return root + (posix ? '/' : '\\');
      const parts = String(rel).split('/').filter(Boolean);
      return root + sep + parts.join(sep);
    };
    const joinJail = (root, sub) => {
      const r = String(root || '').replace(/\/+$/, '');
      const s = String(sub || '').replace(/^\/+/, '');
      return s ? r + '/' + s : r;
    };
    // 解析：返回 {text, kind} kind = 'local' | 'unc' | ''
    // 当前对话工作区路径（jail 空间）：读 DSH 文件面板显示的 /home/dsh/... 文本。
    // 读不到就返回空，调用方退回"共享根"显示，绝不猜。
    const currentJailPath = () => {
      try {
        // 允许中文/空格等任意非特殊字符的段（此前只认 ASCII，中文目录一律被判成"不是路径"）
        const isPath = (s) => /^\/(home\/dsh|mnt|srv|opt|var\/lib\/dsh-mu)(\/[^\/\s"'<>|:*?]+)*$/.test(s);
        const leaves = [];
        for (const el of document.querySelectorAll('span,div,code,a,button,li')) {
          if (el.closest('[data-dsh-mu-smb]') || el.closest('[data-dsh-mu-smb-btn]')) continue;
          if (el.children.length) continue;
          const text = (el.textContent || '').trim();
          if (text.length > 160 || !isPath(text)) continue;
          const r = el.getBoundingClientRect();
          if (!r.width && !r.height) continue;
          leaves.push([r.top, text]);
        }
        if (leaves.length) {
          leaves.sort((a, b) => a[0] - b[0]);
          window.__DSHMU_SMB_PATH = leaves[0][1];
          return leaves[0][1];
        }
        const cands = [];
        for (const el of document.querySelectorAll('div,section')) {
          if (el.closest('[data-dsh-mu-smb]') || el.closest('[data-dsh-mu-smb-btn]')) continue;
          const text = (el.textContent || '').trim();
          if (!text || text.length > 120 || !isPath(text)) continue;
          cands.push(text);
        }
        cands.sort((a, b) => a.length - b.length);
        window.__DSHMU_SMB_PATH = cands[0] || '';
        return cands[0] || '';
      } catch (e) { return ''; }
    };
    const resolveShare = (shares, map, name, sub) => {
      const host = window.location.hostname;
      const s = (shares || []).find((x) => x.name === name);
      if (!s || !s.jail_path) return { text: '', kind: '' };
      const P = joinJail(s.jail_path, sub);
      const own = normLocal(map[s.name]);
      if (own) return { text: joinLocal(own, jailRel(P, s.jail_path)), kind: 'local' };
      let best = null;
      for (const c of shares || []) {
        if (!c.jail_path) continue;
        if (!jailUnder(P, c.jail_path)) continue;
        if (!best || c.jail_path.length > best.jail_path.length) best = c;
      }
      if (!best) return { text: '', kind: '' };
      const rel = jailRel(P, best.jail_path);
      const local = normLocal(map[best.name]);
      if (local) return { text: joinLocal(local, rel), kind: 'local' };
      return { text: '\\\\' + host + '\\' + best.name + (rel ? '\\' + rel.split('/').join('\\') : ''), kind: 'unc' };
    };

    function SmbPathAction(props) {
      const { useState, useEffect } = react;
      const [enabled, setEnabled] = useState(false);
      const [dir, setDir] = useState('');
      const [target, setTarget] = useState('');

      useEffect(() => {
        let alive = true;
        (async () => {
          const cur = (props && (props.cwd || props.path || props.directory)) || currentJailPath();
          if (alive) setDir(cur || '');
          try {
            const st = await api({ action: 'status' });
            if (alive) setEnabled(!!st.enabled);
          } catch (e) { /* ignore */ }
          try {
            const d = await fetch('/ext/smb/u/shares', { credentials: 'same-origin' }).then((r) => r.json());
            const shares = (d && d.shares) || [];
            let best = null;
            for (const s of shares) {
              if (!s.jail_path || !cur || !jailUnder(cur, s.jail_path)) continue;
              if (!best || s.jail_path.length > best.jail_path.length) best = s;
            }
            const r = best ? resolveShare(shares, loadMap(), best.name, jailRel(cur, best.jail_path)) : { text: '' };
            if (alive) setTarget(r.text || '');
          } catch (e) { /* ignore */ }
        })();
        return () => { alive = false; };
      }, []);

      const onClick = async (ev) => {
        ev.stopPropagation();
        const btn = ev.currentTarget;

        // 1) 用户手势内先复制（同步）。复制失败不影响按钮状态。
        if (!enabled) { openSettingsSmb(); return; }
        if (target) {
          const ok = copyTextSync(target);
          btn.title = ok ? '已复制：' + target : '已复制（若未生效请用右键/手动复制）：' + target;
          setTimeout(() => { btn.title = '复制 SMB 路径：' + target; }, 1600);
        } else {
          btn.title = dir ? '该目录不在任何共享内' : '无法获取当前目录（先打开文件面板）';
        }

        // 2) 后台刷新开通状态与路径：**只有拿到非空值才更新**，
        //    避免一次探测失败就把本来正确的 target 清空（图标变灰、提示变成"不在共享内"）。
        try {
          const st = await api({ action: 'status' });
          setEnabled(!!st.enabled);
          if (!st.enabled) { openSettingsSmb(); return; }
          const cur = (props && (props.cwd || props.path || props.directory)) || currentJailPath() || dir;
          const d = await fetch('/ext/smb/u/shares', { credentials: 'same-origin' }).then((r) => r.json());
          const shares = (d && d.shares) || [];
          let best = null;
          for (const s of shares) {
            if (!s.jail_path || !cur || !jailUnder(cur, s.jail_path)) continue;
            if (!best || s.jail_path.length > best.jail_path.length) best = s;
          }
          const r = best ? resolveShare(shares, loadMap(), best.name, jailRel(cur, best.jail_path)) : { text: '' };
          if (r.text) setTarget(r.text);
        } catch (e) { /* 取不到就保留旧值 */ }
      };

      const title = !enabled
        ? '未开通 · 点击去设置'
        : (!target ? (dir ? '该目录不在任何共享内' : '无法获取当前目录（先打开文件面板）')
                   : '复制 SMB 路径：' + target);
      return jsx.jsx('button', {
        type: 'button',
        'data-dsh-mu-smb-btn': '1',
        title,
        onClick,
        style: { display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                 width: 26, height: 26, padding: 0, border: 0, borderRadius: 6,
                 background: 'transparent', color: 'inherit',
                 opacity: (enabled && target) ? 0.85 : 0.45,
                 cursor: 'pointer' },
        children: jsx.jsxs('svg', {
          viewBox: '0 0 24 24', width: 16, height: 16, fill: 'none',
          stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round',
          strokeLinejoin: 'round', 'aria-hidden': 'true', children: [
            jsx.jsx('path', { d: 'M3 6.5A1.5 1.5 0 0 1 4.5 5h4l1.6 1.8h9.4A1.5 1.5 0 0 1 21 8.3v8.2A1.5 1.5 0 0 1 19.5 18H4.5A1.5 1.5 0 0 1 3 16.5z' }),
            jsx.jsx('path', { d: 'M9 20.5h6' }),
            jsx.jsx('path', { d: 'M12 18v2.5' }),
          ],
        }),
      });
    }

    function MuSmbSection() {
      const { useState, useEffect, useCallback } = react;
      const [st, setSt] = useState({ loading: true, error: '', enabled: false, url: '', shares: [] });
      const [pw, setPw] = useState('');
      const [pw2, setPw2] = useState('');
      const [msg, setMsg] = useState('');
      const [busy, setBusy] = useState(false);
      const [map, setMap] = useState(loadMap());

      const load = useCallback(async () => {
        try {
          const d = await api({ action: 'status' });
          let shares = [];
          try {
            const s = await fetch('/ext/smb/u/shares', { credentials: 'same-origin' })
              .then((r) => r.json());
            shares = (s && s.shares) || [];
          } catch (e) { shares = []; }
          setSt({ loading: false, error: '', enabled: !!d.enabled,
                  url: d.workspace_url || '', shares });
        } catch (e) {
          setSt({ loading: false, error: e.message, enabled: false, url: '' });
        }
      }, []);
      useEffect(() => { load(); }, [load]);

      const submit = async (action) => {
        if (action !== 'disable') {
          if (pw.length < 6) { setMsg('密码至少 6 位'); return; }
          if (pw !== pw2) { setMsg('两次输入不一致'); return; }
        }
        setBusy(true); setMsg('');
        try {
          const res = await api({ action, password: action === 'disable' ? undefined : pw });
          setMsg((res.message || '已保存') + '（Windows 需清除旧凭据才会重新提示密码）');
          setPw(''); setPw2('');
          await load();
        } catch (e) {
          setMsg('失败：' + e.message);
        } finally { setBusy(false); }
      };

      const wrap = { padding: '16px 18px', maxWidth: 640, lineHeight: 1.8 };
      const cap = { fontSize: 12.5, color: 'var(--dsw-alias-label-caption, #8b939d)', margin: '0 0 14px' };
      const group = { border: '1px solid var(--dsw-alias-border-l2, #e6e8eb)', borderRadius: 10,
                      padding: '12px 14px', marginBottom: 12 };
      const gtitle = { fontSize: 12.5, opacity: 0.75, marginBottom: 10 };
      const line = { display: 'flex', gap: 12, alignItems: 'center', marginBottom: 8 };
      const label = { width: 74, flex: 'none', fontSize: 13, opacity: 0.75 };
      const inputS = { flex: 1, minWidth: 0, padding: '7px 10px', borderRadius: 8,
                       border: '1px solid var(--dsw-alias-border-default, #d0d4da)',
                       background: 'transparent', color: 'inherit', fontSize: 13 };
      const btnP = { padding: '7px 14px', borderRadius: 8, border: '1px solid #3b82f6',
                     background: '#3b82f6', color: '#fff', fontSize: 13, cursor: 'pointer' };
      const btnS = { padding: '7px 14px', borderRadius: 8,
                     border: '1px solid var(--dsw-alias-border-default, #d0d4da)',
                     background: 'transparent', color: 'inherit', fontSize: 13, cursor: 'pointer' };

      if (st.loading) return jsx.jsx('div', { style: wrap, children: '读取 SMB 状态…' });
      if (st.error) {
        return jsx.jsxs('div', { style: wrap, children: [
          jsx.jsx('h2', { style: { margin: '0 0 8px', fontSize: 15 }, children: 'SMB 共享' }),
          jsx.jsx('div', { style: { opacity: 0.8 }, children: '读不到扩展状态：' + st.error }),
        ] });
      }
      return jsx.jsxs('div', { style: wrap, children: [
        jsx.jsx('h2', { style: { margin: '0 0 4px', fontSize: 15 }, children: 'SMB 共享' }),
        jsx.jsx('p', { style: cap, children: '用 Windows 资源管理器直接打开你的工作区（无需安装客户端）' }),
        jsx.jsxs('div', { style: group, children: [
          jsx.jsx('div', { style: gtitle, children: '共享' }),
          (st.shares.length ? st.shares : []).map((s) => jsx.jsxs('div',
            { style: { ...line, marginBottom: 10 }, key: s.name, children: [
              jsx.jsx('span', { style: label, children: s.name }),
              jsx.jsx('code', { style: { flex: 1, minWidth: 0, fontSize: 12,
                                         opacity: s.jail_path ? 0.85 : 0.45,
                                         wordBreak: 'break-all' },
                                title: s.jail_path ? 'jail 内路径' : '该共享没有挂进 jail，DSH 侧不可达',
                                children: s.jail_path || '—（未挂进 jail）' }),
              jsx.jsx('input', { type: 'text', value: map[s.name] || '',
                                 style: { ...inputS, flex: '0 0 150px' },
                                 placeholder: '本机路径，如 W:',
                                 title: '只保存在本浏览器；不影响共享本身',
                                 onChange: (e) => {
                                   const next = { ...map, [s.name]: e.target.value };
                                   setMap(next); saveMap(next);
                                 } }),
            ] }, s.name)),
        ] }),
        jsx.jsxs('div', { style: group, children: [
          jsx.jsx('div', { style: gtitle, children: '状态' }),
          jsx.jsxs('div', { style: line, children: [
            jsx.jsx('span', { style: label, children: '当前状态' }),
            jsx.jsx('span', { style: { flex: 1 }, children: st.enabled ? '已开通' : '未开通' }),
            st.enabled ? jsx.jsx('button', { type: 'button', disabled: busy, style: btnS,
                                             onClick: () => submit('disable'),
                                             children: '停用账号' }) : null,
          ] }),
        ] }),
        jsx.jsxs('div', { style: group, children: [
          jsx.jsx('div', { style: gtitle, children: st.enabled ? '设置密码' : '开通并设置密码' }),
          jsx.jsxs('div', { style: line, children: [
            jsx.jsx('span', { style: label, children: '密码' }),
            jsx.jsx('input', { type: 'password', value: pw, style: inputS,
                               placeholder: '至少 6 位', onChange: (e) => setPw(e.target.value) }),
          ] }),
          jsx.jsxs('div', { style: line, children: [
            jsx.jsx('span', { style: label, children: '确认' }),
            jsx.jsx('input', { type: 'password', value: pw2, style: inputS,
                               placeholder: '再输一次', onChange: (e) => setPw2(e.target.value) }),
          ] }),
          jsx.jsxs('div', { style: { ...line, marginBottom: 0 }, children: [
            jsx.jsx('span', { style: label, children: '' }),
            jsx.jsx('button', { type: 'button', disabled: busy, style: btnP,
                                onClick: () => submit(st.enabled ? 'passwd' : 'enable'),
                                children: st.enabled ? '更新密码' : '开通 SMB 共享' }),
          ] }),
        ] }),
        msg ? jsx.jsx('div', { style: { fontSize: 12.5, marginTop: 4, opacity: 0.85 }, children: msg }) : null,
      ] });
    }

    const apply = (ctx) => {
      try {
        if (ctx && ctx.slots && typeof ctx.slots.inject === 'function') {
          ctx.slots.inject('settings.section', () => ctx.slots.register({
            name: 'settings.section',
            id: 'mu-smb',
            order: 12,
            label: () => 'SMB 共享',
          }, MuSmbSection), 'dsh-mu: smb section');
        }
      } catch (e) { /* 设置页注册失败不影响引导区卡片 */ }
      try {
        if (ctx && ctx.slots && typeof ctx.slots.inject === 'function') {
          ctx.slots.inject('sidebar.right.tab.files.actions', () => ctx.slots.register({
            name: 'sidebar.right.tab.files.actions',
            id: 'dsh-mu-smb-copy-path',
            order: 90,
            label: () => '复制 SMB 路径',
          }, SmbPathAction), 'dsh-mu: smb copy path action');
        }
      } catch (e) { window.__DSHMU_SMB_ACT_ERROR = String(e); }
    };

    return { inject: ['slots'], apply };
  },
});
