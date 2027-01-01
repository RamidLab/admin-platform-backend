/**
 * 可复用 Playwright 会话工具（通用基线）。
 *
 * 目标：测试脚本只写业务断言，不再重复写启动浏览器、登录（含滑块验证）、截图与结果汇总。
 * 配置：优先读取工作区 `<root>/.ai/local/playwright.config.json`（个人本地层，不入库），
 *       也可用环境变量或参数覆盖；示例见 `.ai/baseline/templates/local/playwright.config.example.json`。
 *
 * 最小用法：
 *   import { createSession } from '<root>/.ai/baseline/tools/playwright/session.mjs';
 *   const s = await createSession({ outDir: '_tmp_ui/pw-demo' });
 *   await s.goto('/fund/compare');
 *   s.check('C1', '对比页可打开', s.page.url().includes('/fund/compare'));
 *   await s.finish();
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
/** 工作区根目录（`.ai/baseline/tools/playwright` 向上四级） */
export const WORKSPACE_ROOT = path.resolve(HERE, '../../../..');
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function readJson(file) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf-8'));
  } catch {
    return null;
  }
}

function parseEnvFile(file) {
  const out = {};
  try {
    for (const line of fs.readFileSync(file, 'utf-8').split(/\r?\n/)) {
      const m = /^\s*([A-Za-z0-9_]+)\s*=\s*(.*)\s*$/.exec(line);
      if (m) out[m[1]] = m[2].replace(/^['"]|['"]$/g, '');
    }
  } catch {
    /* 文件不存在时忽略 */
  }
  return out;
}

/** 读取配置：默认值 < `.ai/local/playwright.config.json` < 环境变量 < 参数 */
export function loadConfig(overrides = {}) {
  const root = path.resolve(overrides.root || process.env.PW_ROOT || WORKSPACE_ROOT);
  const local = readJson(path.join(root, '.ai', 'local', 'playwright.config.json')) || {};
  const env = process.env;
  const cfg = {
    root,
    baseUrl: env.PW_BASE_URL || local.baseUrl || 'http://127.0.0.1:5666',
    apiUrl: env.PW_API_URL || local.apiUrl || 'http://127.0.0.1:8000',
    frontendDir: local.frontendDir || '',
    playwrightModule: env.PW_PLAYWRIGHT_MODULE || local.playwrightModule || '',
    chromiumExecutable: env.PW_CHROMIUM || local.chromiumExecutable || '',
    sessionKey: local.sessionKey || '',
    startPath: local.startPath || '/dashboard',
    viewport: local.viewport || { width: 1700, height: 1050 },
    locale: local.locale || 'zh-CN',
    outDir: local.outDir || '_tmp_ui/pw',
    login: {
      mode: env.PW_LOGIN_MODE || local.login?.mode || 'auto',
      username: env.PW_USERNAME || local.login?.username || '',
      password: env.PW_PASSWORD || local.login?.password || '',
      tenantCode: env.PW_TENANT_CODE ?? local.login?.tenantCode ?? '',
      ...(overrides.login || {}),
    },
  };
  return { ...cfg, ...overrides, login: { ...cfg.login, ...(overrides.login || {}) } };
}

/** 解析前端工程目录：配置项优先，否则在根目录一层内查找含 `apps/web-antd/.env` 的目录 */
export function resolveFrontendDir(cfg) {
  if (cfg.frontendDir) {
    return path.resolve(cfg.root, cfg.frontendDir);
  }
  const direct = cfg.root;
  if (fs.existsSync(path.join(direct, 'apps', 'web-antd', '.env'))) {
    return direct;
  }
  try {
    for (const entry of fs.readdirSync(cfg.root, { withFileTypes: true })) {
      if (!entry.isDirectory() || entry.name.startsWith('.') || entry.name === 'node_modules') {
        continue;
      }
      const dir = path.join(cfg.root, entry.name);
      if (fs.existsSync(path.join(dir, 'apps', 'web-antd', '.env'))) {
        return dir;
      }
    }
  } catch {
    /* 忽略目录不可读 */
  }
  return '';
}

/** 解析 Playwright 模块：配置路径 > 根目录及各一层子目录下的 node_modules */
export async function loadPlaywright(cfg) {
  const candidates = [cfg.playwrightModule].filter(Boolean);
  const tryDirs = [cfg.root, resolveFrontendDir(cfg)].filter(Boolean);
  for (const dir of tryDirs) {
    candidates.push(path.join(dir, 'node_modules', 'playwright', 'index.mjs'));
    candidates.push(path.join(dir, 'node_modules', 'playwright-core', 'index.mjs'));
  }
  try {
    for (const entry of fs.readdirSync(cfg.root, { withFileTypes: true })) {
      if (!entry.isDirectory() || entry.name.startsWith('.') || entry.name === 'node_modules') {
        continue;
      }
      candidates.push(path.join(cfg.root, entry.name, 'node_modules', 'playwright', 'index.mjs'));
    }
  } catch {
    /* 忽略目录不可读 */
  }
  for (const p of candidates) {
    if (fs.existsSync(p)) {
      return import(pathToFileURL(p).href);
    }
  }
  // 退回到裸模块名（由调用方 NODE_PATH 提供）
  return import('playwright');
}

/** 查找本机已安装的 Chromium（Playwright 缓存目录），找不到时交给 Playwright 默认解析 */
export function findChromiumExecutable(cfg) {
  if (cfg.chromiumExecutable) {
    return cfg.chromiumExecutable;
  }
  const bases = [
    process.env.LOCALAPPDATA ? path.join(process.env.LOCALAPPDATA, 'ms-playwright') : '',
    process.env.HOME ? path.join(process.env.HOME, '.cache', 'ms-playwright') : '',
    process.env.USERPROFILE ? path.join(process.env.USERPROFILE, '.cache', 'ms-playwright') : '',
  ].filter(Boolean);
  for (const base of bases) {
    if (!fs.existsSync(base)) {
      continue;
    }
    const dirs = fs
      .readdirSync(base)
      .filter((d) => d.startsWith('chromium-'))
      .sort()
      .reverse();
    for (const d of dirs) {
      for (const rel of ['chrome-win64/chrome.exe', 'chrome-win/chrome.exe', 'chrome-linux/chrome']) {
        const exe = path.join(base, d, rel);
        if (fs.existsSync(exe)) {
          return exe;
        }
      }
    }
  }
  return undefined;
}

/** 推导登录态 sessionStorage 键（`<命名空间>-<版本>-<模式>-core-access`） */
export function detectSessionKey(cfg) {
  if (cfg.sessionKey) {
    return cfg.sessionKey;
  }
  const fe = resolveFrontendDir(cfg);
  if (!fe) {
    throw new Error('无法定位前端工程目录：请在 .ai/local/playwright.config.json 设置 frontendDir 或 sessionKey');
  }
  const env = parseEnvFile(path.join(fe, 'apps', 'web-antd', '.env'));
  const namespace = env.VITE_APP_NAMESPACE;
  if (!namespace) {
    throw new Error('未从 apps/web-antd/.env 读取到 VITE_APP_NAMESPACE：请配置 sessionKey 或 frontendDir');
  }
  const version =
    readJson(path.join(fe, 'apps', 'web-antd', 'package.json'))?.version ||
    readJson(path.join(fe, 'package.json'))?.version ||
    '0.0.0';
  const mode = cfg.sessionKeyMode || 'dev';
  return `${namespace}-${version}-${mode}-core-access`;
}

/** 通过接口获取访问令牌（不经过页面与滑块） */
export async function apiLogin(cfg) {
  const res = await fetch(`${cfg.apiUrl.replace(/\/$/, '')}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      username: cfg.login.username,
      password: cfg.login.password,
      ...(cfg.login.tenantCode ? { tenantCode: cfg.login.tenantCode } : {}),
    }),
  });
  const data = await res.json();
  if (!data?.data?.accessToken) {
    throw new Error(`接口登录失败：code=${data?.code} message=${data?.message}`);
  }
  return data.data.accessToken;
}

/** 真实 UI 登录：填写表单、拖动滑块（若存在）、提交并等待离开登录页 */
export async function uiLogin(page, cfg) {
  await page.goto(`${cfg.baseUrl}/auth/login`, { waitUntil: 'networkidle', timeout: 60000 });
  await page.waitForSelector('input', { timeout: 15000 });
  await sleep(1200);

  const tenantInput = page.locator('input[placeholder*="租户"]').first();
  if (cfg.login.tenantCode && (await tenantInput.count())) {
    await tenantInput.fill(cfg.login.tenantCode);
  }
  await page.locator('input[placeholder*="用户名"]').first().fill(cfg.login.username);
  await page.locator('input[placeholder*="密码"]').first().fill(cfg.login.password);

  // 滑块验证：拖动到轨道最右端
  const handle = page.locator('.cursor-move').first();
  if (await handle.count()) {
    const hb = await handle.boundingBox();
    const track = await handle.evaluate((el) => {
      const r = el.parentElement.getBoundingClientRect();
      return { x: r.x, y: r.y, w: r.width, h: r.height };
    });
    if (hb && track.w > 0) {
      await page.mouse.move(hb.x + hb.width / 2, hb.y + hb.height / 2);
      await page.mouse.down();
      for (let i = 1; i <= 20; i++) {
        await page.mouse.move(
          hb.x + hb.width / 2 + ((track.w - hb.width) * i) / 20,
          hb.y + hb.height / 2,
          { steps: 2 },
        );
        await sleep(15);
      }
      await page.mouse.up();
      await sleep(900);
    }
  }

  await page.locator('button:has-text("登录")').last().click();
  for (let i = 0; i < 30; i++) {
    await sleep(400);
    if (!page.url().includes('/auth/login')) {
      await page.waitForSelector('.tabs-chrome', { timeout: 10000 }).catch(() => {});
      return true;
    }
  }
  return false;
}

/** 令牌登录：先打开登录页写入 sessionStorage，再进入目标页 */
export async function tokenLogin(page, cfg) {
  const token = await apiLogin(cfg);
  const key = detectSessionKey(cfg);
  if (!page.url().includes('/auth/login')) {
    await page.goto(`${cfg.baseUrl}/auth/login`, { waitUntil: 'domcontentloaded' });
  }
  await page.evaluate(
    ({ sessionKey, accessToken }) => {
      sessionStorage.setItem(
        sessionKey,
        JSON.stringify({
          accessToken,
          accessCodes: [],
          deviceIdentifier: null,
          isLockScreen: false,
          lockScreenPassword: null,
        }),
      );
    },
    { sessionKey: key, accessToken: token },
  );
  await page.goto(`${cfg.baseUrl}${cfg.startPath}`, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('.tabs-chrome', { timeout: 15000 }).catch(() => {});
  await sleep(800);
  return true;
}

/**
 * 创建会话并完成登录（默认 auto：优先真实 UI 登录含滑块，失败回退令牌）。
 * @returns 会话对象：page / context / browser / check / shot / goto / finish
 */
export async function createSession(options = {}) {
  const cfg = loadConfig(options);
  const outDir = path.resolve(cfg.root, options.outDir || cfg.outDir);
  fs.mkdirSync(outDir, { recursive: true });

  const { chromium } = await loadPlaywright(cfg);
  const executablePath = findChromiumExecutable(cfg);
  const browser = await chromium.launch({
    headless: options.headless !== false,
    ...(executablePath ? { executablePath } : {}),
  });
  const context = await browser.newContext({
    viewport: options.viewport || cfg.viewport,
    locale: cfg.locale,
  });
  const page = await context.newPage();

  const errors = [];
  page.on('pageerror', (e) => errors.push(`pageerror: ${String(e).slice(0, 300)}`));
  page.on('console', (msg) => {
    if (msg.type() === 'error' && !msg.text().includes('Failed to load resource')) {
      errors.push(`console: ${msg.text().slice(0, 240)}`);
    }
  });

  const results = [];
  const session = {
    page,
    context,
    browser,
    cfg,
    outDir,
    errors,
    results,
    loginMode: null,
    check(id, name, ok, detail) {
      results.push({ id, name, ok: Boolean(ok), detail });
      console.log(
        `${ok ? 'PASS' : 'FAIL'} | ${id} | ${name}${detail === undefined ? '' : ' | ' + JSON.stringify(detail)}`,
      );
      return Boolean(ok);
    },
    async shot(name, target = page) {
      const file = path.join(outDir, name.endsWith('.png') ? name : `${name}.png`);
      try {
        await target.screenshot({ path: file, timeout: 60000, animations: 'disabled' });
        return file;
      } catch (e) {
        console.log('SHOT FAIL', name, String(e).slice(0, 120));
        return null;
      }
    },
    async goto(route, waitMs = 2200) {
      await page.goto(`${cfg.baseUrl}${route}`, { waitUntil: 'domcontentloaded' });
      await sleep(waitMs);
    },
    async login(mode = cfg.login.mode) {
      const preferToken = mode === 'token';
      if (!preferToken) {
        try {
          if (await uiLogin(page, cfg)) {
            session.loginMode = 'ui';
            return 'ui';
          }
        } catch (e) {
          console.log('UI 登录异常，尝试令牌回退：', String(e).slice(0, 160));
        }
        if (mode === 'ui') {
          throw new Error('UI 登录失败（滑块未通过或账号错误）');
        }
      }
      await tokenLogin(page, cfg);
      session.loginMode = 'token';
      return 'token';
    },
    async finish(exit = true) {
      const passed = results.filter((r) => r.ok).length;
      const summary = {
        passed,
        total: results.length,
        ok: passed === results.length,
        loginMode: session.loginMode,
        errors,
        results,
      };
      fs.writeFileSync(path.join(outDir, 'result.json'), JSON.stringify(summary, null, 2), 'utf-8');
      console.log(`\nSUMMARY: ${passed}/${results.length} passed, errors=${errors.length}`);
      await browser.close().catch(() => {});
      if (exit && !summary.ok) {
        process.exitCode = 1;
      }
      return summary;
    },
  };

  if (options.autoLogin !== false) {
    await session.login();
  }
  return session;
}
