// ===============================
// 1. 导航栏平滑滚动
// ===============================
const navItems = document.querySelectorAll(".nav-item");
navItems.forEach(item => {
    item.addEventListener("click", () => {
        // 先清掉所有 active，给被点击的加上（视觉反馈）
        navItems.forEach(btn => btn.classList.remove("active"));
        item.classList.add("active");

        const targetId = item.dataset.target;
        const targetSection = document.getElementById(targetId);
        if (targetSection) {
            targetSection.scrollIntoView({ behavior: "smooth", block: "start" });
        }

        // ★ 跳转动画结束后，自动回归原色
        setTimeout(() => {
            item.classList.remove("active");
        }, 500);
    });
});

// ===============================
// 2. 交易时间判断（A股）
// ===============================
function isTradingTime() {
    const now = new Date();
    const day = now.getDay();
    if (day === 0 || day === 6) return false;
    const hours = now.getHours();
    const minutes = now.getMinutes();
    const time = hours * 100 + minutes;
    return (time >= 930 && time <= 1130) || (time >= 1300 && time <= 1500);
}

// ===============================
// 3. 指数配置 & 默认数据
// ===============================
const INDEX_CONFIG = [
    { name: '上证指数', secid: 'sh000001' },
    { name: '深证成指', secid: 'sz399001' },
    { name: '创业板指数', secid: 'sz399006' },
    { name: '科创50',         secid: 'sh000688' },   // ★ 新增
    { name: '北证50',         secid: 'bj899050' },   // ★ 新增
    { name: '恒生指数', secid: 'rt_hkHSI' },
    { name: '纳斯达克指数', secid: 'gb_ixic' },
    { name: '道琼斯工业指数', secid: 'gb_dji' }      // ★ 新增
];  // 注：「数据库」已撤销，独立为导航栏板块（见 index.html #database）

const DEFAULT_VALUES = {
    '上证指数': 3940.55,
    '深证成指': 13703.21,
    '创业板指数': 3359.72,
    '科创50':         958.42,      // ★ 新增，占位值，代理通了会被覆盖
    '北证50':         1085.36,     // ★ 新增
    '恒生指数': 25317.18,
    '纳斯达克指数': 18562.34,
    '道琼斯工业指数': 42632.18     // ★ 新增
};

// ===============================
// 4. 缓存管理（localStorage）
// ===============================
const CACHE_KEY_DATA = 'sufe_cache_data';
const CACHE_KEY_HISTORY = 'sufe_cache_history';

function getCachedData() {
    try {
        const raw = localStorage.getItem(CACHE_KEY_DATA);
        if (!raw) return null;
        const parsed = JSON.parse(raw);
        // ★ 兼容旧缓存：过滤已撤销的「数据库」占位项
        return Array.isArray(parsed) ? parsed.filter(item => item.name !== '数据库') : parsed;
    } catch { return null; }
}
function setCachedData(data) {
    try { localStorage.setItem(CACHE_KEY_DATA, JSON.stringify(data)); } catch {}
}
function getCachedHistory() {
    try {
        const raw = localStorage.getItem(CACHE_KEY_HISTORY);
        return raw ? JSON.parse(raw) : null;
    } catch { return null; }
}
function setCachedHistory(history) {
    try { localStorage.setItem(CACHE_KEY_HISTORY, JSON.stringify(history)); } catch {}
}

// ===============================
// 5. 全局状态
// ===============================
let cachedData = getCachedData();
let cachedHistory = getCachedHistory();
let currentSelectedStock = '上证指数';
let isFirstLoad = true;
let updating = false;
let lastNonTradingFetch = 0; // 用于控制非交易时段的请求频率

// ===============================
// 6. 首次加载：立即返回缓存或默认数据
// ===============================
async function fetchRealTimeData() {
    if (isFirstLoad) {
        isFirstLoad = false;
        let data = cachedData;
        if (!data) {
            data = INDEX_CONFIG.map(cfg => ({
                name: cfg.name,
                value: DEFAULT_VALUES[cfg.name].toFixed(2),
                direction: '上涨',
                change: '+0.00%'
            }));
        }
        return data;
    }
    return cachedData || INDEX_CONFIG.map(cfg => ({
        name: cfg.name,
        value: DEFAULT_VALUES[cfg.name].toFixed(2),
        direction: '上涨',
        change: '+0.00%'
    }));
}

// ===============================
// 7. 后台更新（无交易时间限制）
// ===============================
async function updateDataInBackground() {
    if (updating) return;
    updating = true;
    try {
        const newData = await fetchDataAndUpdateCache();
        if (newData) {
            updateDashboard(newData);
        }
    } catch (e) {
        console.warn('后台更新失败', e);
    }
    updating = false;
}

// ===============================
// 8. 核心：从代理获取真实K线数据（每个指数独立）
// ===============================
async function fetchDataAndUpdateCache() {
    try {
        const results = await Promise.all(INDEX_CONFIG.map(async (cfg) => {
            // ★ 没有 secid 的占位项，直接返回空数据
            if (!cfg.secid) {
                return {
                    name: cfg.name,
                    value: '—',
                    direction: '',
                    change: '—',
                    history: []
                };
            }

            // 端口已统一为 8000，全部同源请求即可（东财/新浪兜底由服务端路由）
            const url = `/api/kline?secid=${cfg.secid}`;
            try {
                const response = await fetch(url);
                const result = await response.json();
                if (result && result.data && result.data.klines && result.data.klines.length >= 2) {
                    const klines = result.data.klines;
                    // 解析所有K线：格式 "日期时间,开盘,收盘,最高,最低,成交量"
                    const history = klines.map(k => {
                        const parts = k.split(',');
                        // 用 replace 修复日期格式，避免部分浏览器解析失败
                        const timeStr = parts[0].replace(/-/g, '/');
                        const time = new Date(timeStr).getTime();
                        const price = parseFloat(parts[2]); // 收盘价
                        const volume = parseFloat(parts[5]) || 0; // 成交量（折线图下方柱状图用）
                        return { time, price, volume };
                    }).filter(p => !isNaN(p.time) && !isNaN(p.price));

                    // 计算涨跌幅：找到今天最后一条和之前最后一条
                    const todayStr = new Date().toDateString();
                    let todayClose = null;
                    let prevClose = null;
                    for (let i = history.length - 1; i >= 0; i--) {
                        const d = new Date(history[i].time).toDateString();
                        if (d === todayStr && todayClose === null) {
                            todayClose = history[i].price;
                        } else if (d !== todayStr) {
                            prevClose = history[i].price;
                            break;
                        }
                    }
                    // 如果今天没数据（周末/节假日），用最后两条
                    if (todayClose === null || prevClose === null) {
                        todayClose = history[history.length - 1].price;
                        prevClose = history[history.length - 2].price;
                    }
                    const price = todayClose;
                    const changePercent = prevClose ? ((price - prevClose) / prevClose) * 100 : 0;

                    return {
                        name: cfg.name,
                        value: price.toFixed(2),
                        direction: changePercent >= 0 ? '上涨' : '下跌',
                        change: (changePercent >= 0 ? '+' : '') + changePercent.toFixed(2) + '%',
                        history: history
                    };
                } else {
                    throw new Error('K线数据不足');
                }
            } catch (e) {
                console.warn(`${cfg.name} 真实数据获取失败，使用缓存`, e);
                const fallback = cachedData ? cachedData.find(d => d.name === cfg.name) : null;
                if (fallback) {
                    return { ...fallback, history: cachedHistory ? cachedHistory[cfg.name] : [] };
                }
                return {
                    name: cfg.name,
                    value: DEFAULT_VALUES[cfg.name].toFixed(2),
                    direction: '上涨',
                    change: '+0.00%',
                    history: []
                };
            }
        }));

        // 分离数据和历史
        const newData = results.map(({ name, value, direction, change }) => ({ name, value, direction, change }));
        const newHistory = {};
        results.forEach(({ name, history }) => {
            newHistory[name] = history && history.length > 0 ? history : [];
        });

        // 按配置排序
        const orderMap = {};
        INDEX_CONFIG.forEach((cfg, idx) => { orderMap[cfg.name] = idx; });
        newData.sort((a, b) => orderMap[a.name] - orderMap[b.name]);

        // 更新全局缓存
        cachedData = newData;
        cachedHistory = newHistory;
        setCachedData(newData);
        setCachedHistory(newHistory);

        console.log('✅ 真实K线数据更新成功');
        return newData;

    } catch (error) {
        console.warn('整体请求失败，使用缓存', error);
        return cachedData || null;
    }
}

// ===============================
// 9. 图表初始化
// ===============================
let chartInstance = null;

/** 成交量格式化：股/手 → 亿/万（模仿专业网站） */
function formatVolume(v) {
    if (!v || v <= 0) return '—';
    if (v >= 1e8) return (v / 1e8).toFixed(2) + '亿';
    if (v >= 1e4) return (v / 1e4).toFixed(2) + '万';
    return String(Math.round(v));
}

function initChart() {
    const ctx = document.getElementById('stockChart').getContext('2d');
    chartInstance = new Chart(ctx, {
        type: 'line',
        data: {
            labels: [],
            datasets: [{
                label: currentSelectedStock,
                data: [],
                borderWidth: 2.5,
                pointRadius: 0,
                pointHoverRadius: 5,
                fill: true,
                tension: 0.2,
                segment: {
                    borderColor: ctx => {
                        const p0 = ctx.p0.parsed.y;
                        const p1 = ctx.p1.parsed.y;
                        return p1 >= p0 ? '#891D25' : '#2E7D32';
                    },
                    backgroundColor: ctx => {
                        const p0 = ctx.p0.parsed.y;
                        const p1 = ctx.p1.parsed.y;
                        return p1 >= p0 ? 'rgba(137,29,37,0.15)' : 'rgba(46,125,50,0.15)';
                    }
                }
            }, {
                // ★ 成交量柱状图（压在底部，模仿专业网站下半区）
                type: 'bar',
                label: '成交量',
                data: [],
                yAxisID: 'yVol',
                order: 2,
                barPercentage: 0.62,
                categoryPercentage: 1.0,
                borderWidth: 0,
                // 涨红跌绿：与前一根收盘价比较
                backgroundColor: ctx => {
                    const i = ctx.dataIndex;
                    const prices = ctx.chart.data.datasets[0].data;
                    if (i <= 0 || !prices || prices[i] == null || prices[i - 1] == null) {
                        return 'rgba(160,160,160,0.45)';
                    }
                    return prices[i] >= prices[i - 1]
                        ? 'rgba(137,29,37,0.7)' : 'rgba(46,125,50,0.7)';
                }
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: { duration: 300 },
            interaction: { intersect: false, mode: 'index' },
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: function(context) {
                            if (context.dataset.type === 'bar') {
                                return '成交量 ' + formatVolume(context.parsed.y);
                            }
                            return '收盘 ' + context.parsed.y.toFixed(2);
                        }
                    }
                }
            },
            scales: {
                y: {
                    beginAtZero: false,
                    grid: { color: 'rgba(0,0,0,0.06)' },
                    ticks: {
                        font: { family: 'Times New Roman' },
                        callback: value => value.toFixed(0)
                    }
                },
                // ★ 成交量轴：隐藏刻度与网格，仅靠 max 压缩柱子高度
                yVol: {
                    display: false,
                    beginAtZero: true,
                    grid: { display: false }
                },
                x: {
                    grid: { display: false },
                    ticks: {
                        autoSkip: true,
                        maxTicksLimit: 9,
                        maxRotation: 0,
                        font: { size: 10, family: 'Times New Roman' }
                    }
                }
            }
        }
    });
}

// ===============================
// 10. 更新图表（真实K线历史 · 支持五日/单日切换）
// ===============================
let chartRange = 'day5';   // 'day5' = 近五个交易日（默认） | 'day1' = 最近一个交易日

/** 按 chartRange 截取历史数据（基于交易日分组） */
function sliceHistoryByRange(history) {
    if (!history || !history.length) return [];
    const days = [];
    const seen = new Set();
    history.forEach(p => {
        const key = new Date(p.time).toDateString();
        if (!seen.has(key)) { seen.add(key); days.push(key); }
    });
    const keep = new Set(chartRange === 'day1' ? days.slice(-1) : days.slice(-5));
    return history.filter(p => keep.has(new Date(p.time).toDateString()));
}

function updateChart(stockName) {
    const stockData = cachedData ? cachedData.find(d => d.name === stockName) : null;
    if (stockData) {
        document.getElementById('currentStockName').textContent = stockName;
        document.getElementById('currentStockPrice').textContent = stockData.value;
        const changeClass = stockData.direction === '上涨' ? 'text-up' : 'text-down';
        document.getElementById('currentStockChange').innerHTML =
            `<span class="${changeClass}">${stockData.change}</span>`;
    }

    if (!chartInstance) return;

    const history = cachedHistory ? cachedHistory[stockName] : null;

    if (history && history.length > 0) {
        const picked = sliceHistoryByRange(history);
        const labels = picked.map(p => {
            const d = new Date(p.time);
            const hh = String(d.getHours()).padStart(2, '0');
            const mm = String(d.getMinutes()).padStart(2, '0');
            // 单日：只标时间；五日：标「月/日 时:分」，横轴日期时间一目了然
            return chartRange === 'day1'
                ? `${hh}:${mm}`
                : `${d.getMonth() + 1}/${d.getDate()} ${hh}:${mm}`;
        });
        chartInstance.data.labels = labels;
        chartInstance.data.datasets[0].label = stockName;
        chartInstance.data.datasets[0].data = picked.map(p => p.price);
        // ★ 成交量：动态量轴上限 = 峰值×4，让柱子只占图表下方约 1/4（专业网站样式）
        const vols = picked.map(p => p.volume || 0);
        chartInstance.data.datasets[1].data = vols;
        const volMax = Math.max(...vols, 1);
        chartInstance.options.scales.yVol.max = volMax * 4;
        chartInstance.options.scales.x.ticks.maxTicksLimit = chartRange === 'day1' ? 10 : 9;
        chartInstance.update();
    } else {
        // ★ 关键：没有数据就清空，避免显示上一个指数的残留
        chartInstance.data.labels = [];
        chartInstance.data.datasets[0].label = stockName;
        chartInstance.data.datasets[0].data = [];
        chartInstance.data.datasets[1].data = [];
        chartInstance.update();
    }
}

// ===============================
// 11. 更新所有UI
// ===============================
function updateDashboard(dataArray) {
    if (!dataArray) return;

    // A. 滚动文字
    let scrollText = '';
    dataArray.forEach(item => {
        const changeClass = item.direction === '上涨' ? 'text-up' : 'text-down';
        scrollText += `${item.name} ${item.value} <span class="${changeClass}">${item.change}</span> ｜ `;
    });
    const textSpan = document.getElementById('finance-scroll-text');
    const cloneSpan = document.getElementById('finance-scroll-text-clone');
    textSpan.innerHTML = scrollText;
    cloneSpan.innerHTML = scrollText;

    const track = document.getElementById('finance-scroll-track');
    track.style.animation = 'none';
    void track.offsetHeight;   // 强制回流，保证动画从头开始
    const contentWidth = textSpan.scrollWidth;
    // ★ 修复：时长必须写进 animation 简写里。
    //   先设 animationDuration 再设 animation 简写会被重置为 0s（简写省略的值回退到初始值），
    //   0s + infinite = 每次迭代零长度 → 滚动栏看起来"永远不动"。
    const duration = Math.min(Math.max(contentWidth / 60, 18), 60);
    track.style.animation = `scrollMove ${duration}s linear infinite`;

    // B. 右侧紧凑指数栏（点击切换图表）
    const sideList = document.getElementById('stockSideList');
    if (sideList) {
        sideList.innerHTML = dataArray.map(item => {
            const cls = item.direction === '上涨' ? 'text-up'
                      : (item.direction === '下跌' ? 'text-down' : 'text-dim');
            const active = item.name === currentSelectedStock ? ' active' : '';
            return `
            <button class="side-item${active}" data-stock="${item.name}">
                <span class="si-name">${item.name}</span>
                <span class="si-right">
                    <span class="si-price ${cls}">${item.value}</span>
                    <span class="si-change ${cls}">${item.change}</span>
                </span>
            </button>`;
        }).join('');
    }

    // C. 图表
    updateChart(currentSelectedStock);
}

// ===============================
// 12. 市场交互（指数侧栏切换 + 五日/单日竖排切换）
// ===============================
function selectStock(name) {
    currentSelectedStock = name;
    // 侧栏高亮即时跟随（无需等下一次数据刷新）
    document.querySelectorAll('.side-item').forEach(btn =>
        btn.classList.toggle('active', btn.dataset.stock === name));
    if (cachedData) updateChart(name);
}

function setupMarketControls() {
    // 右侧紧凑指数栏：点击切换图表
    const side = document.getElementById('stockSideList');
    if (side) {
        side.addEventListener('click', e => {
            const btn = e.target.closest('.side-item');
            if (!btn || !btn.dataset.stock) return;
            selectStock(btn.dataset.stock);
        });
    }

    // 图表左侧竖排「五日 / 单日」切换
    const rail = document.getElementById('chartRangeRail');
    if (rail) {
        rail.addEventListener('click', e => {
            const btn = e.target.closest('.range-btn');
            if (!btn || btn.classList.contains('active')) return;
            rail.querySelectorAll('.range-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            chartRange = btn.dataset.range === 'day1' ? 'day1' : 'day5';
            updateChart(currentSelectedStock);
        });
    }
}

// ===============================
// 13. 启动循环（首次立即拉一次真实数据，交易时间每10秒，非交易时间每5分钟）
// ===============================
function startRealtimeLoop() {
    // 立即显示缓存
    fetchRealTimeData().then(data => {
        updateDashboard(data);
    });

    // 页面打开后立刻请求一次真实数据（解决首次打开需要等待的问题）
    setTimeout(() => updateDataInBackground(), 200);

    // 定时轮询
    setInterval(() => {
        if (isTradingTime()) {
            updateDataInBackground();
        } else {
            // 非交易时间：每5分钟刷新一次（为了获取最新收盘价变化）
            const now = Date.now();
            if (now - lastNonTradingFetch > 5 * 60 * 1000) {
                lastNonTradingFetch = now;
                updateDataInBackground();
            }
        }
    }, 10000);
}


// 14. 新闻数据库（固定可跳转版 · 仅作离线兜底）
// --------------------------------------------------------------
// 字段：{ title, url, source }
//   title   新闻标题
//   url     点击跳转地址（新窗口打开）
//   source  来源机构（显示在标题末尾，灰色小字）
//
// ★ 2026-09-25 甲方反馈「新闻延后（有的还是二五年的）」——
//   根因就是这份静态兜底里写死了 2025 年的标题，而接口没接通时它会一直挂着。
//   处理：① 兜底条目一律去掉具体年份，改成"常青"表述，不再自曝陈旧；
//         ② 运行期由 /api/news 覆盖为当日实时新闻（见 loadNewsFromApi）；
//         ③ 接口不可用时，兜底条目指向该栏目的官方实时入口，用户点进去仍是新的。
const newsDatabase = {
    domestic: {
        economy: [
            { title: '国家统计局：最新国民经济运行数据发布',
              url: 'https://www.stats.gov.cn/sj/zxfb/',
              source: '国家统计局' },
            { title: '中国人民银行：货币政策执行情况与下阶段取向',
              url: 'http://www.pbc.gov.cn/',
              source: '中国人民银行' },
            { title: '财政部：积极财政政策持续提质增效',
              url: 'http://www.mof.gov.cn/',
              source: '财政部' }
        ],
        policy: [
            { title: '中国人民银行：存款准备金率与政策利率调整动态',
              url: 'http://www.pbc.gov.cn/',
              source: '中国人民银行' },
            { title: '金融监管总局：推动中长期资金入市最新举措',
              url: 'https://www.nfra.gov.cn/',
              source: '金融监管总局' },
            { title: '财政部：减税降费政策清单动态更新',
              url: 'http://www.mof.gov.cn/',
              source: '财政部' }
        ],
        market: [
            { title: 'A股三大指数收盘与两市成交额数据',
              url: 'https://finance.eastmoney.com/',
              source: '东方财富' },
            { title: '沪深港通资金流向实时数据',
              url: 'https://data.eastmoney.com/hsgt/index.html',
              source: '东方财富' },
            { title: '科创板与创业板市场最新动态',
              url: 'https://stock.eastmoney.com/',
              source: '东方财富' }
        ]
    },
    international: {
        'international-economy': [
            { title: 'IMF《世界经济展望》：全球增长预测更新',
              url: 'https://www.imf.org/en/Publications/WEO',
              source: 'IMF' },
            { title: '美国非农就业数据与失业率最新发布',
              url: 'https://www.bls.gov/news.release/empsit.nr0.htm',
              source: 'U.S. BLS' },
            { title: '欧元区CPI与通胀走势数据',
              url: 'https://ec.europa.eu/eurostat',
              source: 'Eurostat' }
        ],
        'financial-markets': [
            { title: '美联储议息会议决议与点阵图',
              url: 'https://www.federalreserve.gov/',
              source: 'Federal Reserve' },
            { title: '国际金价与大宗商品行情',
              url: 'https://www.reuters.com/markets/commodities/',
              source: 'Reuters' },
            { title: '美元指数与主要货币汇率走势',
              url: 'https://www.reuters.com/markets/currencies/',
              source: 'Reuters' }
        ],
        'global-policy': [
            { title: 'G20财长与央行行长会议议题',
              url: 'https://g20.org/',
              source: 'G20' },
            { title: '欧盟贸易政策与反补贴调查动态',
              url: 'https://ec.europa.eu/',
              source: 'European Commission' },
            { title: 'OPEC+产量政策会议决议',
              url: 'https://www.opec.org/',
              source: 'OPEC' }
        ]
    }
};

// ★ 静态兜底不满足时，指向「该栏目的实时信息源」——用户点进去看到的一定是最新的
const NEWS_LIVE_HOME = {
    domestic: 'https://finance.eastmoney.com/',
    international: 'https://finance.sina.com.cn/7x24/'
};

function renderNews(type, category) {
    const list = type === 'domestic'
        ? document.getElementById('domestic-news')
        : document.getElementById('international-news');
    if (!list) return;

    const dataArray = newsDatabase[type]?.[category] || [];
    if (dataArray.length === 0) {
        list.innerHTML = '<li class="news-empty">暂无相关新闻</li>';
        return;
    }

    list.innerHTML = dataArray.map(item => {
        const title  = typeof item === 'string' ? item  : (item.title  || '');
        const url    = typeof item === 'string' ? ''    : (item.url    || '');
        const source = typeof item === 'string' ? ''    : (item.source || '');
        const ctime  = typeof item === 'string' ? ''    : (item.ctime  || '');

        const safeTitle  = escapeHtmlText(title);
        const timeHtml   = ctime ? `<span class="news-time">${formatNewsTime(ctime)}</span>` : '';
        const sourceHtml = source ? `<span class="news-source">· ${escapeHtmlText(source)}</span>` : '';

        if (url) {
            return `<li>
                ${timeHtml}<a href="${url}" target="_blank" rel="noopener noreferrer">${safeTitle}</a>
                ${sourceHtml}
            </li>`;
        }
        return `<li>${timeHtml}${safeTitle}${sourceHtml}</li>`;
    }).join('');
}

// 标题/来源转义（避免接口返回内容破坏 DOM）
function escapeHtmlText(s) {
    return String(s == null ? '' : s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;')
        .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

// 「2026-09-25 16:10:09」→ 今天显示「16:10」，非今天显示「09-25 16:10」
function formatNewsTime(ctime) {
    const m = String(ctime).match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/);
    if (!m) return String(ctime).slice(0, 16);
    const now = new Date();
    const sameDay = (+m[1] === now.getFullYear() && +m[2] === (now.getMonth() + 1)
                     && +m[3] === now.getDate());
    return sameDay ? `${m[4]}:${m[5]}` : `${m[2]}-${m[3]} ${m[4]}:${m[5]}`;
}

// ================================
// 14.5 实时新闻加载（接口优先，失败回落静态兜底）
// ================================
let currentDomesticTab = 'economy';
let currentInternationalTab = 'international-economy';

// ★ 明显非财经噪声（旧后端可能返回，前端兜一层）
const OFF_TOPIC_KW = /月饼|中秋|团圆|出行提示|客流|旅游|景区|天气|台风|暴雨|高考|招聘会|养老|养生|美食|体育|奥运|演唱会|电影|明星|选秀/;

// 后端 categories 桶名（economy/policy/market）→ 前端 newsDatabase 选项卡键
const NEWS_BUCKET_TO_TAB = {
    domestic:      { economy: 'economy',               policy: 'policy',         market: 'market' },
    international: { economy: 'international-economy', policy: 'global-policy',  market: 'financial-markets' }
};

// 噪声过滤：只剔明显非财经条目（后端已按来源分好，白名单会误杀真财经标题）
function noiseFilter(arr) {
    const items = (arr || []).filter(n => n && n.title);
    if (!items.length) return items;
    const picked = items.filter(n => !OFF_TOPIC_KW.test(n.title));
    return picked.length ? picked : items;
}

// ★ 新后端：json.categories.{domestic|international}.{economy|policy|market}
//   三个选项卡各用各的**互斥桶**（后端按标题关键词分好），切换选项卡内容真正不同
function applyCategorized(json) {
    const cats = json && json.categories;
    if (!cats) return false;
    let any = false;
    for (const type of ['domestic', 'international']) {
        const buckets = cats[type];
        const tabMap = NEWS_BUCKET_TO_TAB[type];
        let sideGot = false;
        if (buckets) {
            for (const bk of ['economy', 'policy', 'market']) {
                const items = noiseFilter(buckets[bk]).slice(0, 6);
                if (items.length) {
                    newsDatabase[type][tabMap[bk]] = items;
                    sideGot = true;
                }
            }
        }
        // 该侧分桶全空（或后端没给这一侧）→ 退回平铺数组，三栏同源
        if (!sideGot) sideGot = applyFlat(type, json[type]);
        any = any || sideGot;
    }
    return any;
}

// 旧后端兼容：只有平铺数组 → 三个选项卡同源（至少是当日实时数据）
function applyFlat(type, arr) {
    const items = noiseFilter(arr);
    if (!items.length) return false;
    const slice = items.slice(0, 6);
    for (const tab of Object.values(NEWS_BUCKET_TO_TAB[type])) {
        newsDatabase[type][tab] = slice;
    }
    return true;
}

// 在资讯栏标题旁标出「更新于 HH:MM」，让时效性肉眼可见
function markNewsUpdated(ts) {
    if (!ts) return;
    // ★ 不能走 toISOString（会按 UTC 位移，东八区少 8 小时）——
    //   直接用本地时间字段拼，才是用户看到的墙上时间
    const d = new Date(ts * 1000);
    const p2 = n => String(n).padStart(2, '0');
    const hm = `${p2(d.getHours())}:${p2(d.getMinutes())}`;
    document.querySelectorAll('.news-column').forEach(col => {
        const t = col.querySelector('.outside-title');
        if (!t) return;
        let tag = t.querySelector('.news-updated');
        if (!tag) {
            tag = document.createElement('span');
            tag.className = 'news-updated';
            t.appendChild(tag);
        }
        tag.textContent = '更新于 ' + hm;
    });
}

async function loadNewsFromApi() {
    try {
        const res = await fetch('/api/news', { cache: 'no-store' });
        if (!res.ok) throw new Error('HTTP ' + res.status);
        const json = await res.json();

        // ★ 优先用分桶数据（三选项卡内容各异）；旧后端只有平铺数组时三栏同源
        let got = applyCategorized(json);
        if (!got) {
            got = applyFlat('domestic', json.domestic) ||
                  applyFlat('international', json.international);
        }

        if (got) {
            renderNews('domestic', currentDomesticTab);
            renderNews('international', currentInternationalTab);
            markNewsUpdated(json.ts);
            console.log('✅ 实时新闻已加载', json.source || '');
        } else {
            console.warn('实时新闻为空，保留静态兜底');
        }
    } catch (e) {
        // 静默失败，页面继续显示静态兜底（不带年份的常青条目）
        console.warn('实时新闻获取失败，保留静态数据', e);
    }
}
document.querySelectorAll('.news-tabs').forEach(tabsContainer => {
    const type = tabsContainer.dataset.newsType;
    tabsContainer.querySelectorAll('.tab').forEach(tab => {
        tab.addEventListener('click', function() {
            tabsContainer.querySelectorAll('.tab').forEach(btn => btn.classList.remove('active'));
            this.classList.add('active');
            if (type === 'domestic') currentDomesticTab = this.dataset.category;
            else currentInternationalTab = this.dataset.category;
            renderNews(type, this.dataset.category);
        });
    });
});
renderNews('domestic', 'economy');
renderNews('international', 'international-economy');
// 异步拉实时新闻覆盖静态兜底；再定时刷新，长时间停留也能保持新鲜
loadNewsFromApi();
setInterval(loadNewsFromApi, 120000);

// ===============================
// 15. 职业发展
// ===============================
const jobData = [
    { id:1, title:'投行分析师', company:'中金公司', location:'上海', salary:'30-50K·16薪', category:'investment', tags:['IPO','并购'], link:'https://www.zhipin.com/web/geek/job?query=%E6%8A%95%E8%A1%8C%E5%88%86%E6%9E%90%E5%B8%88&city=101020100' },
    { id:2, title:'风险控制经理', company:'平安银行', location:'深圳', salary:'25-40K·15薪', category:'risk', tags:['信用风险','模型验证'], link:'https://www.zhipin.com/web/geek/job?query=%E9%A3%8E%E9%99%A9%E6%8E%A7%E5%88%B6%E7%BB%8F%E7%90%86&city=101280600' },
    { id:3, title:'量化研究员', company:'幻方量化', location:'北京', salary:'40-70K·14薪', category:'quant', tags:['Python','机器学习'], link:'https://www.zhipin.com/web/geek/job?query=%E9%87%8F%E5%8C%96%E7%A0%94%E7%A9%B6%E5%91%98&city=101010100' },
    { id:4, title:'行业研究员', company:'中信证券', location:'上海', salary:'20-35K·16薪', category:'research', tags:['TMT','消费'], link:'https://www.zhipin.com/web/geek/job?query=%E8%A1%8C%E4%B8%9A%E7%A0%94%E7%A9%B6%E5%91%98&city=101020100' },
    { id:5, title:'金融科技产品经理', company:'蚂蚁集团', location:'杭州', salary:'35-60K·15薪', category:'fintech', tags:['区块链','支付'], link:'https://www.zhipin.com/web/geek/job?query=%E9%87%91%E8%9E%8D%E7%A7%91%E6%8A%80%E4%BA%A7%E5%93%81%E7%BB%8F%E7%90%86&city=101210100' },
    { id:6, title:'投行助理', company:'华泰证券', location:'北京', salary:'18-30K·14薪', category:'investment', tags:['债券','ABS'], link:'https://www.zhipin.com/web/geek/job?query=%E6%8A%95%E8%A1%8C%E5%8A%A9%E7%90%86&city=101010100' },
    { id:7, title:'量化开发工程师', company:'九坤投资', location:'深圳', salary:'45-75K·14薪', category:'quant', tags:['C++','高频交易'], link:'https://www.zhipin.com/web/geek/job?query=%E9%87%8F%E5%8C%96%E5%BC%80%E5%8F%91%E5%B7%A5%E7%A8%8B%E5%B8%88&city=101280600' },
    { id:8, title:'风控建模专家', company:'京东数科', location:'北京', salary:'30-55K·15薪', category:'risk', tags:['评分卡','反欺诈'], link:'https://www.zhipin.com/web/geek/job?query=%E9%A3%8E%E6%8E%A7%E5%BB%BA%E6%A8%A1&city=101010100' },
    { id:9, title:'行业研究助理', company:'广发证券', location:'广州', salary:'15-25K·14薪', category:'research', tags:['汽车','新能源'], link:'https://www.zhipin.com/web/geek/job?query=%E8%A1%8C%E4%B8%9A%E7%A0%94%E7%A9%B6%E5%8A%A9%E7%90%86&city=101280100' },
    { id:10, title:'金融科技开发', company:'腾讯金融科技', location:'深圳', salary:'40-65K·16薪', category:'fintech', tags:['分布式','微服务'], link:'https://www.zhipin.com/web/geek/job?query=%E9%87%91%E8%9E%8D%E7%A7%91%E6%8A%80%E5%BC%80%E5%8F%91&city=101280600' }
];

function renderJobs(category = 'all') {
    const container = document.getElementById('job-list');
    const filtered = category === 'all' ? jobData : jobData.filter(job => job.category === category);
    if (filtered.length === 0) {
        container.innerHTML = '<div style="text-align:center;padding:40px;color:#999;">暂无该类别职位</div>';
        return;
    }
    let html = '';
    filtered.forEach(job => {
        html += `
        <div class="job-item" onclick="if('${job.link}' && '${job.link}' !== '#'){window.open('${job.link}', '_blank');}" style="cursor:pointer;">
            <div class="job-info">
                <div class="job-title">${job.title}</div>
                <div class="job-company">${job.company}</div>
                <div class="job-meta">
                    <span>📍 ${job.location}</span>
                    <span>📅 ${job.tags.join('、')}</span>
                </div>
            </div>
            <div class="job-salary">${job.salary}</div>
        </div>
        `;
    });
    container.innerHTML = html;
}

document.querySelectorAll('.filter-btn').forEach(btn => {
    btn.addEventListener('click', function() {
        document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
        this.classList.add('active');
        renderJobs(this.dataset.category);
    });
});

// ===============================
// 16. 初始化
// ===============================
document.addEventListener('DOMContentLoaded', function() {
    initChart();
    setupMarketControls();
    startRealtimeLoop();
    loadNewsFromApi();
    if (document.getElementById('job-list')) {
        renderJobs('all');
    }
});
// ===============================
// 书籍数据（共 32 本 · 数组顺序 = 书架顺序）
// ===============================
// 字段说明：
//   titleCn    中文书名
//   titleEn    英文书名
//   author     作者（中文名 / 英文名）
//   tags       标签数组，如 ['宏观经济学', '教材']
//   intro      中文简介
//   introEn    英文简介
//   cover      封面路径。写 '' 表示这本就是没有封面图，改用「编号 + 书名」占位。
//              ⚠️ 2026-09-23 重排书架后改成**逐本显式指定**——否则封面路径跟着 id 走，
//              一重排封面就整体错位。
//              ✅ 2026-09-24 起 32 本全部有封面（原先缺封面的 4 本由
//              scripts/fetch_book_covers.py 从豆瓣取真实封面补齐，见该脚本 COVERS 字典）。
//   textbookId 对应 data/media/textbooks.json 里的 id；配了它，详情弹窗里才会
//              出现「📖 阅读原文」按钮。
// 省略 cover 时仍会按 assets/books/<两位 id>.png 自动补全（兜底，以后加新书可用）。
// ===============================

const BOOK_COVER_DIR = 'assets/books/';
const BOOK_COVER_EXT = '.png';     // ← 扩展名改成 .png（若改成 .jpg 只需改这里）

const BOOKS = [
/* 01 */ { id: 1,  titleCn: '经济变迁的演化理论', titleEn: 'An Evolutionary Theory of Economic Change', author: 'Richard R. Nelson, Sidney G. Winter', tags: ['技术创新与经济增长', '英文原版 · PDF'], intro: '演化经济学的奠基之作，用惯例、搜寻、选择解释技术与产业如何变迁。', introEn: '', textbookId: 'nelson-winter-1982', cover: BOOK_COVER_DIR + 'tb-nelson-winter-1982.jpg' },
/* 02 */ { id: 2,  titleCn: '黑箱之内：技术与经济学', titleEn: 'Inside the Black Box: Technology and Economics', author: 'Nathan Rosenberg', tags: ['技术创新与经济增长', '英文原版 · PDF'], intro: '把技术当作内生变量，讲清创新如何发生、为何不以最优方式发生。', introEn: '', textbookId: 'rosenberg-1982', cover: BOOK_COVER_DIR + 'tb-rosenberg-1982.jpg' },
/* 03 */ { id: 3,  titleCn: '财富的杠杆：技术创造力与经济进步', titleEn: 'The Lever of Riches: Technological Creativity and Economic Progress', author: 'Joel Mokyr', tags: ['技术创新与经济增长', '英文原版 · EPUB'], intro: '跨越千年的技术史，回答为什么有的文明持续创新、有的停滞。', introEn: '', textbookId: 'mokyr-1990', cover: BOOK_COVER_DIR + 'tb-mokyr-1990.jpg' },
/* 04 */ { id: 4,  titleCn: '雅典娜的礼物：知识经济的起源', titleEn: 'The Gifts of Athena: Historical Origins of the Knowledge Economy', author: 'Joel Mokyr', tags: ['技术创新与经济增长', '英文原版 · PDF'], intro: '提出「有用知识」与「工业启蒙」，解释知识存量如何转化为增长。', introEn: '', textbookId: 'mokyr-2002', cover: BOOK_COVER_DIR + 'tb-mokyr-2002.jpg' },
/* 05 */ { id: 5, titleCn: '流动的文化', titleEn: 'Cultures in Motion', author: 'Daniel T. Rodgers, Bhavani Raman, Helmut Reimitz (eds.)', tags: ['技术创新与经济增长', '英文原版 · PDF'], intro: '从文化流动的视角看观念与制度如何在空间之间传播、杂交与变形。', introEn: '', textbookId: 'rodgers-2014', cover: BOOK_COVER_DIR + 'tb-rodgers-2014.jpg' },
/* 06 */ { id: 6, titleCn: '技术革命与金融资本', titleEn: 'Technological Revolutions and Financial Capital: The Dynamics of Bubbles and Golden Ages', author: 'Carlota Perez', tags: ['技术创新与经济增长', '英文原版 · EPUB'], intro: '技术革命—金融泡沫—黄金时代的周期框架，理解产业与资本市场的共振。', introEn: '', textbookId: 'perez-2002', cover: BOOK_COVER_DIR + 'tb-perez-2002.jpg' },
/* 07 */ { id: 7, titleCn: '增长经济学', titleEn: 'The Economics of Growth', author: 'Philippe Aghion, Peter Howitt', tags: ['技术创新与经济增长', '英文原版 · PDF'], intro: '把熊彼特式创新写进增长模型，系统讲清创新、竞争与增长的关系。', introEn: '', textbookId: 'aghion-howitt-2009', cover: BOOK_COVER_DIR + 'tb-aghion-howitt-2009.jpg' },
/* 08 */ { id: 8, titleCn: '美国增长的起落', titleEn: 'The Rise and Fall of American Growth: The U.S. Standard of Living since the Civil War', author: 'Robert J. Gordon', tags: ['技术创新与经济增长', '英文原版 · EPUB'], intro: '用 1870 年以来的生活细节论证：20 世纪那段特殊高增长难以重现。', introEn: '', textbookId: 'gordon-2016', cover: BOOK_COVER_DIR + 'tb-gordon-2016.jpg' },
/* 09 */ { id: 9, titleCn: '技术陷阱', titleEn: 'The Technology Trap: Capital, Labor, and Power in the Age of Automation', author: 'Carl Benedikt Frey', tags: ['技术创新与经济增长', '英文原版 · PDF'], intro: '从工业革命看自动化与就业，讲清技术进步为何会先带来阵痛。', introEn: '', textbookId: 'frey-2019', cover: BOOK_COVER_DIR + 'tb-frey-2019.jpg' },
/* 10 */ { id: 10, titleCn: '第二次机器革命（法文版）', titleEn: 'Le Deuxième Âge de la machine (The Second Machine Age)', author: 'Erik Brynjolfsson, Andrew McAfee', tags: ['技术创新与经济增长', '法文版 · EPUB'], intro: '数字化技术如何重塑生产率、就业与收入分配（法文译本，正文为法文）。', introEn: '', textbookId: 'brynjolfsson-2014-fr', cover: BOOK_COVER_DIR + 'tb-brynjolfsson-2014-fr.jpg' },
/* 11 */ { id: 11, titleCn: '人工智能经济学', titleEn: 'The Economics of Artificial Intelligence: An Agenda', author: 'Ajay Agrawal, Joshua Gans, Avi Goldfarb (eds.)', tags: ['技术创新与经济增长', '英文原版 · PDF'], intro: 'AI 作为「预测成本下降」的技术，对劳动、竞争与政策意味着什么。', introEn: '', textbookId: 'agrawal-2019', cover: BOOK_COVER_DIR + 'tb-agrawal-2019.jpg' },
/* 12 */ { id: 12, titleCn: '权力与进步', titleEn: 'Power and Progress: Our Thousand-Year Struggle Over Technology and Prosperity', author: 'Daron Acemoglu, Simon Johnson', tags: ['技术创新与经济增长', '英文原版 · EPUB'], intro: '技术本身不保证共享繁荣，取决于权力结构与社会选择。', introEn: '', textbookId: 'acemoglu-2023', cover: BOOK_COVER_DIR + 'tb-acemoglu-2023.jpg' },
/* 13 */ { id: 13, titleCn: '创造性破坏的力量', titleEn: 'The Power of Creative Destruction: Economic Upheaval and the Wealth of Nations', author: 'Philippe Aghion, Céline Antonin, Simon Bunel', tags: ['技术创新与经济增长', '英文原版 · EPUB'], intro: '用「创造性破坏」串起增长、不平等、竞争政策与社会流动。', introEn: '', textbookId: 'aghion-2021', cover: BOOK_COVER_DIR + 'tb-aghion-2021.jpg' },
/* 14 */ { id: 14, titleCn: '把饼做大', titleEn: 'Grow the Pie: How Great Companies Deliver Both Purpose and Profit', author: 'Alex Edmans', tags: ['公司治理与战略', '英文原版 · PDF'], intro: '用实证回应「企业目的 vs 股东利润」之争：长期价值来自做大价值总量。', introEn: '', textbookId: 'edmans-2020', cover: BOOK_COVER_DIR + 'tb-edmans-2020.jpg' },
/* 15 */ { id: 15, titleCn: '战略管理：利益相关者方法', titleEn: 'Strategic Management: A Stakeholder Approach', author: 'R. Edward Freeman', tags: ['公司治理与战略', '英文原版 · PDF'], intro: '利益相关者理论的源头，重构了「企业为谁而经营」的框架。', introEn: '', textbookId: 'freeman-1984', cover: BOOK_COVER_DIR + 'tb-freeman-1984.jpg' },
/* 16 */ { id: 16, titleCn: '应用兼并与收购', titleEn: 'Applied Mergers and Acquisitions', author: 'Robert F. Bruner', tags: ['并购重组', '英文原版 · PDF'], intro: '并购实务的系统教程：估值、交易结构、谈判、整合与失败教训。', introEn: '', textbookId: 'bruner-2004', cover: BOOK_COVER_DIR + 'tb-bruner-2004.jpg' },
/* 17 */ { id: 17, titleCn: '兼并与收购及公司重组', titleEn: 'Mergers, Acquisitions, and Corporate Restructurings', author: 'Patrick A. Gaughan', tags: ['并购重组', '英文原版 · PDF'], intro: '并购与重组的全景教材：法律、监管、会计、估值与实证证据。', introEn: '', textbookId: 'gaughan-ma', cover: BOOK_COVER_DIR + 'tb-gaughan-ma.jpg' },
/* 18 */ { id: 18, titleCn: '接管、重组与公司治理', titleEn: 'Takeovers, Restructuring, and Corporate Governance', author: 'J. Fred Weston, Mark L. Mitchell, J. Harold Mulherin', tags: ['并购重组', '英文原版 · PDF'], intro: '从公司治理视角讲接管与重组，是美国并购研究的经典参考。', introEn: '', textbookId: 'weston-takeovers', cover: BOOK_COVER_DIR + 'tb-weston-takeovers.jpg' },
/* 19 */ { id: 19, titleCn: '兼并与收购及其他重组活动', titleEn: 'Mergers, Acquisitions, and Other Restructuring Activities', author: 'Donald M. DePamphilis', tags: ['并购重组', '英文原版 · PDF'], intro: '以流程为主线讲并购全生命周期，案例与实务工具最全的一本。', introEn: '', textbookId: 'depamphilis-ma', cover: BOOK_COVER_DIR + 'tb-depamphilis-ma.jpg' },
/* 20 */ { id: 20, titleCn: '融资、并购与公司控制（第2版）', titleEn: '', author: '周春生', tags: ['并购重组', '中文版 · EPUB'], intro: '中文教材视角：融资决策、并购交易与公司控制权安排的中国实践。', introEn: '', textbookId: 'zhousheng-rongzi-binggou', cover: BOOK_COVER_DIR + 'tb-zhousheng-rongzi-binggou.jpg' },
/* 21 */ { id: 21, titleCn: '有限理性模型：经济分析与公共政策', titleEn: 'Models of Bounded Rationality: Economic Analysis and Public Policy', author: 'Herbert A. Simon', tags: ['思想与决策基础', '英文原版 · PDF'], intro: '有限理性与满意化决策的论文集，行为经济学与组织理论的源头之一。', introEn: '', textbookId: 'simon-bounded-rationality', cover: BOOK_COVER_DIR + 'tb-simon-bounded-rationality.jpg' },
/* 22 */ { id: 22, titleCn: '凯利资本增长投资准则：理论与实践', titleEn: 'The Kelly Capital Growth Investment Criterion: Theory and Practice', author: 'Leonard C. MacLean, Edward O. Thorp, William T. Ziemba (eds.)', tags: ['投资与资产管理', '英文原版 · EPUB'], intro: '把凯利公式从赌局推广到长期资产配置，讲清对数最优与下注比例的取舍。', introEn: '', textbookId: 'kelly-capital-growth', cover: BOOK_COVER_DIR + 'tb-kelly-capital-growth.jpg' },
/* 23 */ { id: 23, titleCn: '资产定价中的机器学习', titleEn: 'Machine Learning in Asset Pricing', author: 'Stefan Nagel', tags: ['投资与资产管理', '英文原版 · PDF'], intro: '用机器学习方法做资产定价的实证入门：如何避免过拟合与「伪因子」。', introEn: '', textbookId: 'nagel-ml-asset-pricing', cover: BOOK_COVER_DIR + 'tb-nagel-ml-asset-pricing.jpg' },
/* 24 */ { id: 24, titleCn: '面向资产管理者的机器学习', titleEn: 'Machine Learning for Asset Managers', author: 'Marcos M. López de Prado', tags: ['投资与资产管理', '英文原版 · PDF'], intro: '面向从业者的精简读本：特征提取、聚类、去噪与组合构建的实操方法。', introEn: '', textbookId: 'lopezdeprado-ml-asset-managers', cover: BOOK_COVER_DIR + 'tb-lopezdeprado-ml-asset-managers.jpg' },
/* 25 */ { id: 25, titleCn: '第二次机器革命', titleEn: 'The Second Machine Age: Work, Progress, and Prosperity in a Time of Brilliant Technologies', author: 'Erik Brynjolfsson, Andrew McAfee', tags: ['技术创新与经济增长', '英文原版 · PDF'], intro: '英文原版（书架里另有一本法文译本）：数字化技术如何重塑生产率、就业与收入分配。', introEn: '', textbookId: 'second-machine-age-en', cover: BOOK_COVER_DIR + 'tb-second-machine-age-en.jpg' },
/* 26 */ { id: 26, titleCn: '企业、契约与财务结构', titleEn: 'Firms, Contracts, and Financial Structure', author: 'Oliver Hart', tags: ['公司治理与战略', '英文原版 · PDF'], intro: '不完全契约与剩余控制权的经典专著，公司治理与资本结构理论的基石。', introEn: '', textbookId: 'hart-1995-firms', cover: BOOK_COVER_DIR + 'tb-hart-1995-firms.jpg' },
/* 27 */ { id: 27, titleCn: '个人主义与经济秩序', titleEn: 'Individualism and Economic Order', author: 'F. A. Hayek', tags: ['思想与决策基础', '英文原版 · PDF'], intro: '分散知识、自发秩序与市场过程的经典文集，奥地利学派的方法论宣言。', introEn: '', textbookId: 'hayek-individualism', cover: BOOK_COVER_DIR + 'tb-hayek-individualism.jpg' },
/* 28 */ { id: 28, titleCn: '控制论革命者：智利阿连德时期的技术与政治', titleEn: 'Cybernetic Revolutionaries: Technology and Politics in Allende\'s Chile', author: 'Eden Medina', tags: ['技术创新与经济增长', '英文原版 · EPUB'], intro: '以 Cybersyn 项目为切口，讲技术设计与政治制度如何相互塑造。', introEn: '', textbookId: 'medina-cybernetic-revolutionaries', cover: BOOK_COVER_DIR + 'tb-medina-cybernetic-revolutionaries.jpg' },
/* 29 */ { id: 29, titleCn: '信息为何增长：从原子到经济的秩序演化', titleEn: 'Why Information Grows: The Evolution of Order, from Atoms to Economies', author: 'César Hidalgo', tags: ['技术创新与经济增长', '英文原版 · EPUB'], intro: '用「信息/知识如何被固化进物质」解释经济增长与产业复杂度。', introEn: '', textbookId: 'hidalgo-why-information-grows', cover: BOOK_COVER_DIR + 'tb-hidalgo-why-information-grows.jpg' },
/* 30 */ { id: 30, titleCn: '信息规则：网络经济的策略指导', titleEn: 'Information Rules: A Strategic Guide to the Network Economy', author: 'Carl Shapiro, Hal R. Varian', tags: ['技术创新与经济增长', '英文原版 · PDF'], intro: '信息产品的定价、锁定与标准竞争——网络经济学的奠基读物。', introEn: '', textbookId: 'shapiro-varian-information-rules', cover: BOOK_COVER_DIR + 'tb-shapiro-varian-information-rules.jpg' },
/* 31 */ { id: 31, titleCn: 'GDP：一段简史', titleEn: 'GDP: A Brief but Affectionate History', author: 'Diane Coyle', tags: ['思想与决策基础', '英文原版 · PDF'], intro: 'GDP 这个指标怎么来的、量到了什么、又漏掉了什么。', introEn: '', textbookId: 'coyle-gdp', cover: BOOK_COVER_DIR + 'tb-coyle-gdp.jpg' },
/* 32 */ { id: 32, titleCn: '科学革命的结构（50 周年纪念版）', titleEn: 'The Structure of Scientific Revolutions', author: 'Thomas S. Kuhn', tags: ['思想与决策基础', '英文原版 · PDF'], intro: '范式、常规科学与科学革命——研究方法的元问题，也是「知识图谱」的思想背景。', introEn: '', textbookId: 'kuhn-scientific-revolutions', cover: BOOK_COVER_DIR + 'tb-kuhn-scientific-revolutions.jpg' }
];

// 自动补全封面路径（只补「没写 cover」的；写了空串表示这本就是没有封面图，别覆盖，
// 注意这里必须用 === undefined —— `if (!b.cover)` 会把 '' 也当成没写）
BOOKS.forEach(b => {
    if (b.cover === undefined) {
        b.cover = BOOK_COVER_DIR + String(b.id).padStart(2, '0') + BOOK_COVER_EXT;
    }
});

// ---------- 渲染书架 ----------
function renderBookshelf() {
    const row1 = document.getElementById('bookshelfRow1');
    const row2 = document.getElementById('bookshelfRow2');
    if (!row1 || !row2) return;

    const half = Math.ceil(BOOKS.length / 2);
    const rows = [BOOKS.slice(0, half), BOOKS.slice(half)];

    [row1, row2].forEach((rowEl, idx) => {
        rowEl.innerHTML = rows[idx].map(book => {
            const no = String(book.id).padStart(2, '0');
            const hasTitle = !!book.titleCn;
            const label = hasTitle ? book.titleCn : '待补充';
            const hoverText = hasTitle
                ? book.titleCn
                : `第 ${book.id} 本 · 待补充`;
            // 没有封面图（cover 为空）时干脆不输出 img，免得白打一个 404
            const coverImg = book.cover
                ? `<img src="${book.cover}" alt="${label}" loading="lazy" draggable="false"
                        onerror="this.style.display='none';">`
                : '';

            return `
            <div class="book-item" data-id="${book.id}">
                <div class="book-cover">
                    <!-- 占位文字写在前面，img 写在后面，谁后写谁在上层 -->
                    <span class="cover-fallback">
                        <span class="fb-no">${no}</span>
                        <span class="fb-label">${label}</span>
                    </span>
                    ${coverImg}
                </div>
                <span class="book-name">${hoverText}</span>
            </div>
            `;
        }).join('');
    });
}
// ===============================
// 18. 课程书架 · 独立初始化（兜底）
// ===============================
(function initBookshelfModule() {
    function run() {
        // 只在存在书架时才执行
        if (!document.getElementById('bookshelf')) return;

        if (typeof renderBookshelf === 'function') renderBookshelf();
        if (typeof initBookshelfScroll === 'function') initBookshelfScroll();

        // 详情页关闭事件
        const mask = document.getElementById('bookDetailMask');
        const closeBtn = document.getElementById('detailClose');

        if (closeBtn) closeBtn.addEventListener('click', closeBookDetail);
        if (mask) {
            mask.addEventListener('click', function (e) {
                if (e.target === mask) closeBookDetail();
            });
        }
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') closeBookDetail();
        });
    }

    // 若 DOM 还在加载，等加载完再跑；否则立刻跑
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', run);
    } else {
        run();
    }
})();
// ===============================
// 17.5 课程书架 · 滚动与详情函数
// ===============================

function initBookshelfScroll() {
    const shelf = document.getElementById('bookshelf');
    const track = document.getElementById('bookshelfTrack');
    if (!shelf || !track) return;

    if (shelf.dataset.scrollInited === '1') return;
    shelf.dataset.scrollInited = '1';

    let target = 0;
    let current = 0;
    let maxScroll = 0;
    let rafId = null;

    let isDragging = false;
    let dragStartX = 0;
    let dragStartTarget = 0;
    let movedDistance = 0;
    let pointerDownTarget = null;   // 记录按下的目标，供 pointerup 判断

    function computeMax() {
        maxScroll = Math.max(0, track.scrollWidth - shelf.clientWidth);
    }
    function apply() {
        track.style.transform = `translate3d(${-current}px, 0, 0)`;
    }
    function tick() {
        const diff = target - current;
        if (Math.abs(diff) < 0.4) { current = target; apply(); rafId = null; return; }
        current += diff * 0.14;
        apply();
        rafId = requestAnimationFrame(tick);
    }
    function requestTick() { if (rafId === null) rafId = requestAnimationFrame(tick); }
    function setTarget(v) { target = Math.max(0, Math.min(maxScroll, v)); requestTick(); }

    // 滚轮 → 水平滚动
    shelf.addEventListener('wheel', function (e) {
        if (maxScroll <= 0) return;
        e.preventDefault();
        const unit = e.deltaMode === 1 ? 18 : 1;
        const dx = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
        setTarget(target + dx * unit * 1.5);
    }, { passive: false });

    // pointerdown：只记录起点，不捕获指针
    shelf.addEventListener('pointerdown', function (e) {
        if (e.button !== 0 && e.button !== 1) return;
        isDragging = true;
        movedDistance = 0;
        dragStartX = e.clientX;
        dragStartTarget = target;
        pointerDownTarget = e.target;    // 记下按下的位置
        shelf.classList.add('dragging');
    });

    // pointermove / pointerup 绑到 document
    document.addEventListener('pointermove', function (e) {
        if (!isDragging) return;
        const dx = e.clientX - dragStartX;
        movedDistance = Math.max(movedDistance, Math.abs(dx));
        setTarget(dragStartTarget - dx);
    });

    document.addEventListener('pointerup', function (e) {
        if (!isDragging) return;
        isDragging = false;
        shelf.classList.remove('dragging');

        // 位移小于 6px → 判定为点击
        if (movedDistance <= 6 && pointerDownTarget) {
            const item = pointerDownTarget.closest ? pointerDownTarget.closest('.book-item') : null;
            if (item) openBookDetail(item.dataset.id);
        }
        pointerDownTarget = null;
    });

    document.addEventListener('pointercancel', function () {
        if (!isDragging) return;
        isDragging = false;
        shelf.classList.remove('dragging');
        pointerDownTarget = null;
    });

    window.addEventListener('resize', function () {
        computeMax();
        target = Math.min(target, maxScroll);
        current = Math.min(current, maxScroll);
        apply();
    });
    window.addEventListener('load', computeMax);

    computeMax();
    apply();
    console.log('✅ 书架滚动已初始化，maxScroll =', maxScroll);
}

function openBookDetail(id) {
    const book = BOOKS.find(b => b.id === Number(id));
    if (!book) return;

    const mask = document.getElementById('bookDetailMask');
    const cover = document.getElementById('detailCover');
    const fallback = document.getElementById('detailCoverFallback');

    fallback.textContent = book.titleCn || ('第 ' + book.id + ' 本 · 待补充');
    if (book.cover) {
        cover.style.visibility = 'hidden';
        // ★ 封面加载成功后必须把「垫底书名」收起来：它 position:absolute 铺满整个封面框、
        //   且是给酒红底配的白字，压在封面图上会在深色图形处露出半截中文，看着像叠字乱码。
        fallback.style.display = '';
        cover.onload = function () { this.style.visibility = 'visible'; fallback.style.display = 'none'; };
        cover.onerror = function () { this.style.visibility = 'hidden'; fallback.style.display = ''; };
        cover.src = book.cover;
        // 同一本书反复打开时 src 没变（命中缓存），个别内核不再派发 load —— 补一次同步判断
        if (cover.complete && cover.naturalWidth > 0) {
            cover.style.visibility = 'visible';
            fallback.style.display = 'none';
        }
    } else {
        // 没有封面图：连 src 都不给，免得浏览器去请求空地址
        cover.removeAttribute('src');
        cover.style.visibility = 'hidden';
        fallback.style.display = '';
    }

    document.getElementById('detailTitleCn').textContent = book.titleCn || ('第 ' + book.id + ' 本 · 待补充');
    document.getElementById('detailTitleEn').textContent = book.titleEn || '';
    document.getElementById('detailAuthor').textContent = book.author ? ('作者：' + book.author) : '作者：待补充';

    const tagsEl = document.getElementById('detailTags');
    tagsEl.innerHTML = (book.tags && book.tags.length)
        ? book.tags.map(t => `<span>${t}</span>`).join('')
        : '';

    // ★ 收藏 + 笔记操作条
    let actionsEl = document.getElementById('detailActions');
    if (!actionsEl) {
        actionsEl = document.createElement('div');
        actionsEl.id = 'detailActions';
        actionsEl.className = 'detail-actions';
        tagsEl.after(actionsEl);
    }
    if (window.ProfileUI) {
        actionsEl.innerHTML =
            window.ProfileUI.favoriteBtnHTML('book', book.id,
                { variant: 'text' }) +
            window.ProfileUI.noteBtnHTML('book', book.id,
                { variant: 'text' });
        window.ProfileUI.bindAll(actionsEl);
        actionsEl.querySelectorAll('[data-pui-id]').forEach(b => {
            b.dataset.puiTitle = book.titleCn || ('第 ' + book.id + ' 本');
        });
    }

    document.getElementById('detailIntro').textContent = book.intro || '（中文简介待补充）';
    document.getElementById('detailIntroEn').textContent = book.introEn || '';

    // ★ 电子版阅读入口（2026-09-23）：只有配了 textbookId 的书才显示
    renderDetailReadEntry(book, actionsEl);

    mask.classList.add('show');
    document.body.style.overflow = 'hidden';
    setTimeout(() => renderBookGraph(book.id), 60);
}

// ===============================
// 17.5 书籍详情 · 电子版阅读入口
// --------------------------------------------------------------
// 电子版清单在后端 data/media/textbooks.json（由 scripts/import_textbooks.py 生成），
// 正文由 /assets/textbooks/ 提供；点「阅读原文」调 js/textbook-reader.js 的 TextbookReader.open()。
// 想给某本书挂上电子版：在该书 BOOKS 条目里加 textbookId: '清单里的 id' 即可。
// 没有 textbookId 的书统一显示一句「电子版暂未上传」——否则用户会以为按钮漏了
// （例如第 1–5 本只有知识图谱/视频，没有电子书文件）。
// ===============================
function renderDetailReadEntry(book, anchorEl) {
    let el = document.getElementById('detailRead');
    if (!el) {
        el = document.createElement('div');
        el.id = 'detailRead';
        el.className = 'detail-read';
        const anchor = anchorEl || document.getElementById('detailTags');
        if (anchor) anchor.after(el); else return;
    }

    const tid = book.textbookId;
    if (!tid || !window.TextbookReader) {
        el.hidden = false;
        el.innerHTML = '<span class="detail-read-none">电子版暂未上传</span>' +
            '<span class="detail-read-hint">上传后这里会出现「📖 阅读原文」</span>';
        return;
    }

    el.hidden = false;
    el.innerHTML =
        '<button type="button" class="detail-read-btn" id="detailReadBtn">📖 阅读原文</button>' +
        '<span class="detail-read-hint">电子版已在服务器上，直接在这里打开（PDF / EPUB），不用下载</span>';
    el.querySelector('#detailReadBtn').addEventListener('click', function () {
        window.TextbookReader.open(tid);
    });
}
// ===============================
// 17.6 书籍详情 · 知识图谱（宏观章层小图）
// --------------------------------------------------------------
// 对接后端时，只需改 fetchBookGraph() 一个函数。
// 期望返回格式（与 backend/controller/schemas.GraphData 一致）：
//   {
//     nodes: [{ id, label, type, ... }],   // 字段契约见《字段.md》：label/type
//     edges: [{ source, target, relation }]
//   }
// ===============================

// ★ 页面由后端 :8000 单端口托管（同源），用相对路径即可
const BOOK_GRAPH_API = '/api/graph/book';

// ★ 节点七色配色：红橙黄绿青蓝紫，按节点 id 哈希稳定分配（与 galaxy.js 规则一致）
const NODE_COLORS = ['#c0392b', '#e67e22', '#f0b400', '#27ae60', '#16a085', '#2980b9', '#8e44ad'];
function nodeColorOf(node) {
    let h = 0;
    const s = String(node.id || '');
    for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
    return NODE_COLORS[h % NODE_COLORS.length];
}

// ★ 字段契约统一：后端 type 值域为 concept/chapter/section/formula（《字段.md》，Agent 层依赖），
//   前端样式类为 center/primary/secondary —— 此处做一层映射，不改后端契约。
const TYPE_TO_CLS = { chapter: 'center', section: 'primary', concept: 'secondary', formula: 'secondary' };
function bgClassOf(d) {
    if (d.type === 'center' || d.type === 'primary' || d.type === 'secondary') return d.type; // 兼容示例数据
    return TYPE_TO_CLS[d.type] || 'secondary';
}

let _bgSim = null;
let _bgSvgSel = null;
let _bgRoot = null;
let _bgInited = false;
let _bgAutoFit = false;      // ★ 新增：布局过程中让视图自动跟随节点包围盒（自适应缩放）
let _bgUserZoomed = false;   // ★ 新增：用户手动缩放过就不再自动改视图（尊重用户操作）

// ---------- 1. 数据层：本地示例图谱（未命名） ----------
function _bgSeededRandom(seed) {
    let s = (seed || 1) * 9301 + 49297;
    return function () {
        s = (s * 9301 + 49297) % 233280;
        return s / 233280;
    };
}

function buildSampleBookGraph(bookId) {
    const rand = _bgSeededRandom(bookId);

    const primaryCount   = 5 + Math.floor(rand() * 3);   // 5 ~ 7
    const secondaryCount = 3 + Math.floor(rand() * 4);   // 3 ~ 6

    const nodes = [];
    const edges = [];

    // 中心：当前书籍（name 留空，等后端注入）
    nodes.push({ id: '__book__', type: 'chapter',  role: 'center',    label: '', r: 26 });
    // 一级邻居
    const primaryIds = [];
    for (let i = 0; i < primaryCount; i++) {
        const id = 'p' + i;
        primaryIds.push(id);
        nodes.push({ id,            type: 'concept',  role: 'primary',   label: '', r: 13 });
        edges.push({ source: '__book__', target: id, relation: '' });
    }

    // 二级邻居
    for (let i = 0; i < secondaryCount; i++) {
        const id = 's' + i;
        nodes.push({ id,            type: 'concept',  role: 'secondary', label: '', r: 8 });
        const parent = primaryIds[Math.floor(rand() * primaryIds.length)];
        edges.push({ source: parent, target: id, relation: '' });
    }

    // 一级之间的横向连接（网状感）
    const crossCount = Math.floor(primaryCount / 2);
    let added = 0, guard = 0;
    while (added < crossCount && guard++ < 40) {
        const a = primaryIds[Math.floor(rand() * primaryIds.length)];
        const b = primaryIds[Math.floor(rand() * primaryIds.length)];
        if (a !== b) {
            edges.push({ source: a, target: b, relation: '', weak: true });
            added++;
        }
    }

    return { nodes, edges };
}

// ---------- 2. 数据层：真实接口 ----------
async function fetchBookGraph(bookId) {
    // ★ 已接后端 /api/graph/book/{bookId}（返回该书的宏观章层小图）
    try {
        const res  = await fetch(`${BOOK_GRAPH_API}/${bookId}`);
        if (!res.ok) throw new Error('HTTP ' + res.status);
        const json = await res.json();
        if (json.code !== 0) throw new Error(json.message || '后端错误');
        const g = json.data || {};
        // 后端契约字段为 label/type；补齐渲染层所需的 name/role/r
        return {
            nodes: (g.nodes || []).map(n => ({
                ...n,
                name: n.label || n.name || '',
                role: bgClassOf(n),
                r: n.type === 'chapter' ? 20 : (n.type === 'section' ? 13 : 9),
            })),
            edges: g.edges || [],
        };
    } catch (e) {
        console.warn('[BookGraph] 接口失败，降级为示例数据', e);
        return buildSampleBookGraph(bookId);
    }
}

// ---------- 3. 渲染层 ----------
let _bgZoomBehavior = null;      // ★ 新增：保存 zoom 行为
let _bgLastSize = { w: 0, h: 0 }; // ★ 新增：用于 resize 时保持视图中心

function _bgEnsureSvg() {
    const svgEl = document.getElementById('bookGraphSvg');
    if (!svgEl || typeof d3 === 'undefined') return false;

    if (!_bgInited) {
        _bgSvgSel = d3.select(svgEl);
        _bgSvgSel.selectAll('*').remove();
        _bgRoot = _bgSvgSel.append('g').attr('class', 'bg-root');
        _bgRoot.append('g').attr('class', 'bg-links');
        _bgRoot.append('g').attr('class', 'bg-nodes');

        // ★ 新增：缩放行为
        _bgZoomBehavior = d3.zoom()
            .scaleExtent([0.4, 3])          // 缩放范围 40% ~ 300%
            .on('zoom', (evt) => {
                if (_bgRoot) _bgRoot.attr('transform', evt.transform);
            })
            // ★ 新增：用户手动缩放/平移后，停止自动适配（程序化 transform 的 sourceEvent 为 null）
            .on('start', (evt) => {
                if (evt.sourceEvent) { _bgAutoFit = false; _bgUserZoomed = true; }
            })
            // ★ 关键：拖节点时不触发缩放/平移
            .filter((evt) => {
                if (evt.type === 'dblclick') return false;
                const t = evt.target;
                return !(t && t.closest && t.closest('.bg-node'));
            });

        _bgSvgSel.call(_bgZoomBehavior)
            // 双击空白：重置视图
            .on('dblclick.zoom', null)
            .on('dblclick.reset', () => {
                const { w, h } = _bgLastSize;
                _bgSvgSel.transition().duration(450).call(
                    _bgZoomBehavior.transform,
                    d3.zoomIdentity.translate(w / 2, h / 2).scale(1)
                );
            });

        _bgInited = true;
    }
    _bgResize();
    return true;
}

function _bgResize() {
    if (!_bgSvgSel || !_bgZoomBehavior) return;

    const box = _bgSvgSel.node().parentElement.getBoundingClientRect();
    if (box.width < 2 || box.height < 2) return;

    const prevW = _bgLastSize.w;
    const prevH = _bgLastSize.h;
    _bgLastSize = { w: box.width, h: box.height };

    _bgSvgSel
        .attr('viewBox', `0 0 ${box.width} ${box.height}`)
        .attr('preserveAspectRatio', 'xMidYMid meet');

    const curT = d3.zoomTransform(_bgSvgSel.node());

    if (prevW === 0 || prevH === 0) {
        // 首次：把 (0,0) 平移到画布中心
        _bgSvgSel.call(
            _bgZoomBehavior.transform,
            d3.zoomIdentity.translate(box.width / 2, box.height / 2).scale(1)
        );
    } else if (prevW !== box.width || prevH !== box.height) {
        // 尺寸变化：保持 k 不变，仅补偿中心位移
        const dx = (box.width  - prevW) / 2;
        const dy = (box.height - prevH) / 2;
        _bgSvgSel.call(_bgZoomBehavior.transform, curT.translate(dx, dy));
    }
}

// ---------- 3.1 视图自适应缩放（★ 新增 2026-09-24） ----------
// 各书图谱的章层节点数差别很大（8 ~ 88），原来的视图固定 scale=1：
//   节点多（v12 章层 88 个）会铺出面板、边缘标签被切；
//   节点少但边密（intl_inv 13 点 65 边）力导又会缩成一小坨。
// 这里统一按「节点包围盒（含下方标签）」把视图缩放到刚好装进面板。
const BG_FIT_MIN  = 0.70;   // 最小缩放：再小标签就看不清了，剩下的靠用户自己拖
const BG_FIT_MAX  = 1.35;   // 最大缩放：节点少时别放得太大
const BG_FIT_PADX = 30;     // 左右留白（标签可能比圆点宽）
const BG_FIT_PADY = 38;     // 上下留白（标签画在节点下方 dy = r + 14）

function _bgFitTransform() {
    if (!_bgSvgSel || !_bgZoomBehavior || !_bgSim) return null;
    const nodes = _bgSim.nodes();
    const { w, h } = _bgLastSize;
    if (!nodes || !nodes.length || w < 2 || h < 2) return null;

    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const d of nodes) {
        if (!isFinite(d.x) || !isFinite(d.y)) continue;
        const r = d.r || 9;
        if (d.x - r     < x0) x0 = d.x - r;
        if (d.x + r     > x1) x1 = d.x + r;
        if (d.y - r     < y0) y0 = d.y - r;
        if (d.y + r + 14 > y1) y1 = d.y + r + 14;   // 含节点下方那行标签
    }
    if (!isFinite(x0)) return null;

    const bw = Math.max(1, x1 - x0);
    const bh = Math.max(1, y1 - y0);
    let k = Math.min((w - BG_FIT_PADX * 2) / bw, (h - BG_FIT_PADY * 2) / bh);
    k = Math.max(BG_FIT_MIN, Math.min(BG_FIT_MAX, k));

    const cx = (x0 + x1) / 2;
    const cy = (y0 + y1) / 2;
    // 先缩放 k，再把包围盒中心移到面板中心
    return d3.zoomIdentity.translate(w / 2, h / 2).scale(k).translate(-cx, -cy);
}

function _bgApplyFit(smooth) {
    const t = _bgFitTransform();
    if (!t) return;
    if (smooth) {
        _bgSvgSel.transition().duration(450).call(_bgZoomBehavior.transform, t);
    } else {
        _bgSvgSel.call(_bgZoomBehavior.transform, t);
    }
}

async function renderBookGraph(bookId) {
    if (!_bgEnsureSvg()) return;

       // ★ 新增：每打开一本书，把视图重置到中心 scale=1
    if (_bgZoomBehavior && _bgSvgSel) {
        const { w, h } = _bgLastSize;
        _bgSvgSel.call(
            _bgZoomBehavior.transform,
            d3.zoomIdentity.translate(w / 2, h / 2).scale(1)
        );
    }


    if (_bgSim) { _bgSim.stop(); _bgSim = null; }

    const loadingEl = document.getElementById('bookGraphLoading');
    if (loadingEl) loadingEl.classList.add('show');

    const data = await fetchBookGraph(bookId);

    if (loadingEl) loadingEl.classList.remove('show');
    if (!data || !data.nodes) return;
    // ★ 上面 await 期间可能已经关门/切书（clearBookGraph 会把 _bgRoot 置空），
    //   此时再往下走会在 _bgRoot.select 上抛 TypeError —— 直接收工。
    if (!_bgRoot) return;

    // 复制一份，避免污染源数据
    const nodes = data.nodes.map(n => ({ ...n }));
    const links = data.edges.map(e => ({ ...e }));

    // ★ 力导参数（2026-09-24 用真浏览器对 7 张图谱的章层样本标定过，见《前端改动记录》：
    //   原来写死 charge=-220 / distance=70 / strength=0.6，是按 ~10 个节点的图调的 ——
    //   13 个节点 65 条边会被拉成一坨、88 个节点又会铺满整块面板。现在的目标：
    //   在 888x340 的扁面板里，7 张图谱都能「节点全部入框 + 标签基本不叠」。）
    const nCount  = nodes.length;
    const density = links.length / Math.max(1, nCount);        // 平均每点连边数
    const linkDist = density > 2 ? 110 : (density > 1 ? 90 : 70);
    const linkStr  = density > 2 ? 0.25 : (density > 1 ? 0.4 : 0.6);
    // 面板扁而宽：纵向收敛力给强一些，把点云压成横条，缩放后字号才不会太小
    const squash  = nCount > 70 ? 2.4 : (nCount > 40 ? 2.0 : 1.7);
    const boundX  = 0.05;

    _bgAutoFit = true;          // 布局过程中视图自动跟着节点包围盒
    _bgUserZoomed = false;

    _bgSim = d3.forceSimulation(nodes)
        .force('link',    d3.forceLink(links).id(d => d.id)
                            .distance(l => l.weak ? linkDist * 1.3 : linkDist)
                            .strength(l => l.weak ? linkStr * 0.3 : linkStr))
        .force('charge',  d3.forceManyBody().strength(-120))
        .force('collide', d3.forceCollide(d => d.r + 8))
        .force('x',       d3.forceX(0).strength(boundX))
        .force('y',       d3.forceY(0).strength(boundX * squash))
        .force('center',  d3.forceCenter(0, 0));

    // ---- 连线 ----
    const linkSel = _bgRoot.select('.bg-links')
        .selectAll('.bg-link')
        .data(links, d => `${d.source.id || d.source}|${d.target.id || d.target}`);
    linkSel.exit().remove();
    const linkMerged = linkSel.enter().append('line')
        .attr('class', 'bg-link')
        .merge(linkSel)
        .attr('class', d => 'bg-link' + (d.weak ? ' weak' : ''));

    // ---- 节点 ----
    const nodeSel = _bgRoot.select('.bg-nodes')
        .selectAll('.bg-node')
        .data(nodes, d => d.id);
    nodeSel.exit().remove();

    const nodeEnter = nodeSel.enter()
        .append('g')
        .attr('class', d => `bg-node ${d.role || 'secondary'}`)

    nodeEnter.append('circle').attr('r', d => d.r);
    nodeEnter.append('text')
        .attr('class', d => `bg-label ${d.type}`)
        .attr('dy', d => d.r + 14)
        .text(d => d.name || '');

    const nodeMerged = nodeEnter.merge(nodeSel);
    nodeMerged.select('circle')
        .attr('r', d => d.r)
        .style('fill', d => nodeColorOf(d));   // ★ 七色配色（id 哈希稳定分配）
    nodeMerged.select('text').text(d => d.name || '');

    // ---- 拖拽节点 ----
    nodeMerged.call(
        d3.drag()
            .on('start', (evt, d) => {
                if (!evt.active) _bgSim.alphaTarget(0.3).restart();
                d.fx = d.x; d.fy = d.y;
            })
            .on('drag', (evt, d) => { d.fx = evt.x; d.fy = evt.y; })
            .on('end', (evt, d) => {
                if (!evt.active) _bgSim.alphaTarget(0);
                d.fx = null; d.fy = null;
            })
    );

    // ---- tick ----
    _bgSim.on('tick', () => {
        linkMerged
            .attr('x1', d => d.source.x).attr('y1', d => d.source.y)
            .attr('x2', d => d.target.x).attr('y2', d => d.target.y);
        nodeMerged.attr('transform', d => `translate(${d.x},${d.y})`);
        if (_bgAutoFit) _bgApplyFit(false);     // ★ 布局未冷却：视图实时跟随包围盒
    });

    // ★ 布局冷却后平滑停到「整张图刚好装进面板」（d3 在 alpha < alphaMin 时触发 end）
    _bgSim.on('end', () => {
        _bgAutoFit = false;
        if (!_bgUserZoomed) _bgApplyFit(true);
    });
}

function clearBookGraph() {
    if (_bgSim) { _bgSim.stop(); _bgSim = null; }
    // ★ 关键：把初始化状态也一并复位，
    //   下次打开新书时 _bgEnsureSvg 会重新建 <g class="bg-links"> / <g class="bg-nodes">
    if (_bgSvgSel) _bgSvgSel.selectAll('*').remove();

    _bgRoot        = null;
    _bgInited      = false;
    _bgZoomBehavior = null;
    _bgLastSize    = { w: 0, h: 0 };
    _bgAutoFit     = false;   // ★ 复位自适应状态，下次打开重新算
    _bgUserZoomed  = false;
    
}

// 窗口缩放时重算 SVG 尺寸（仅当详情页打开时）
window.addEventListener('resize', () => {
    const mask = document.getElementById('bookDetailMask');
    if (!mask || !mask.classList.contains('show')) return;
    _bgResize();
    // ★ 面板尺寸变了：没被用户手动缩放过就重新适配一次
    if (!_bgUserZoomed && !_bgAutoFit) _bgApplyFit(false);
});

function closeBookDetail() {
    const mask = document.getElementById('bookDetailMask');
    if (!mask || !mask.classList.contains('show')) return;
    mask.classList.remove('show');
    document.body.style.overflow = '';
    clearBookGraph();   // ★ 新增
}

// 书架初始化（独立于其他模块，防止被别处的 return 提前中断）
(function initBookshelfModule() {
    function run() {
        if (!document.getElementById('bookshelf')) return;
        if (typeof renderBookshelf === 'function') renderBookshelf();
        if (typeof initBookshelfScroll === 'function') initBookshelfScroll();

        const mask = document.getElementById('bookDetailMask');
        const closeBtn = document.getElementById('detailClose');

        if (closeBtn) closeBtn.addEventListener('click', closeBookDetail);
        if (mask) {
            mask.addEventListener('click', function (e) {
                if (e.target === mask) closeBookDetail();
            });
        }
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') closeBookDetail();
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', run);
    } else {
        run();
    }
})();
// ===============================
// 19. 科学研究 · 三大顶刊数据
// ===============================
// 字段说明：
//   title     论文标题（英文，蓝色链接）
//   authors   作者（黑色）
//   source    实际出处（可选；不填则显示所属期刊名）
//   year      年份
//   volume    卷号
//   issue     期号
//   pages     页码
//   cited     引用次数（红色，暂缺填 0 → 显示"—"）
//   tags      关键词（红色小标签）
//   pdf       PDF 路径（相对根目录）
//
// ★ PDF 命名约定（2026-09-25 更新）：
//     data/media/papers/ 下的文件名必须与本清单 pdf 字段的最后一段完全一致
//     （前端按 assets/papers/<文件名> 请求，由后端 backend/controller/media.py
//      的 MEDIA_MOUNTS 映射到 data/media/papers/）。源文件同时留在根目录 三大期刊论文/。
//     现用「作者_年份_标题关键词_期刊缩写.pdf」自述式命名，看到文件名就知道是哪篇。
//     ★ 本清单**只收录 JF / JFE / RFS 三大刊的正刊论文**（2026-09-25 起清理了全部非三大刊条目：
//       尼日利亚 JOFIGSS、印度 IJISS、NBER / 各类工作论文都已移出，备份见 galaxy_probe/backup_papers_2026-09-25）。
//     文件不存在时，点击会自动提示"待补充"，不会报错
// ===============================

const JOURNALS = {

    /* ---------------- JF ---------------- */
    jf: {
        abbr: 'JF',
        nameEn: 'The Journal of Finance',
        nameCn: '《金融学杂志》',
        meta: 'American Finance Association · Est. 1946',
        desc: '金融学历史最悠久、影响力最广的顶级期刊之一，由美国金融学会主办。' +
              '覆盖资产定价、公司金融、金融市场微观结构、行为金融等全部核心方向，' +
              '是金融学界公认的三大顶刊之一。',
        // ★ 均不再写 source 字段：本清单只收三大刊正刊论文，
        //   渲染时 p.source 为空会自动回退显示所属期刊名（见 renderJournal）
        papers: [
            {
                title: 'Putting the Price in Asset Pricing',
                authors: 'Cho, T., & Polk, C.',
                year: 2024, volume: '79', issue: '6', pages: '3943–3984',
                cited: 0,
                tags: ['资产定价', '异常价格', '现值恒等式'],
                pdf: 'assets/papers/Cho_Polk_2024_Putting_the_Price_in_Asset_Pricing_JF.pdf'
            },
            {
                title: 'The Virtue of Complexity in Return Prediction',
                authors: 'Kelly, B., Malamud, S., & Zhou, K.',
                year: 2024, volume: '79', issue: '1', pages: '459–503',
                cited: 0,
                tags: ['机器学习', '收益预测', '模型复杂性'],
                pdf: 'assets/papers/Kelly_Malamud_Zhou_2024_Virtue_of_Complexity_JF.pdf'
            },
            {
                title: 'Integrating Factor Models',
                authors: 'Avramov, D., Cheng, S., Metzker, L., & Voigt, S.',
                year: 2023, volume: '78', issue: '3', pages: '1593–1646',
                cited: 0,
                tags: ['因子模型', '模型不确定性', '贝叶斯整合'],
                pdf: 'assets/papers/Avramov_etal_2023_Integrating_Factor_Models_JF.pdf'
            },
            {
                title: 'Is There a Replication Crisis in Finance?',
                authors: 'Jensen, T. I., Kelly, B. T., & Pedersen, L. H.',
                year: 2023, volume: '78', issue: '5', pages: '2465–2518',
                cited: 0,
                tags: ['因子动物园', '可复制性', '贝叶斯方法'],
                pdf: 'assets/papers/Jensen_Kelly_Pedersen_2023_Replication_Crisis_JF.pdf'
            },
            {
                title: '(Re-)Imag(in)ing Price Trends',
                authors: 'Jiang, J., Kelly, B., & Xiu, D.',
                year: 2023, volume: '78', issue: '6', pages: '3193–3249',
                cited: 0,
                tags: ['机器学习', '图像识别', '价格趋势'],
                pdf: 'assets/papers/Jiang_Kelly_Xiu_2023_ReImagining_Price_Trends_JF.pdf'
            },
            {
                title: 'Presidential Address: Corporate Finance and Reality',
                authors: 'Graham, J. R.',
                year: 2022, volume: '77', issue: '4', pages: '1975–2049',
                cited: 0,
                tags: ['公司金融', '资本配置', '实地调研'],
                pdf: 'assets/papers/Graham_2022_Presidential_Address_Corporate_Finance_and_Reality_JF.pdf'
            },
            {
                title: "What Drives Investors’ Portfolio Choices? Separating Risk Preferences from Frictions",
                authors: "Choukhmane, T., & de Silva, T.",
                year: 2026, volume: '81', issue: '1', pages: '5–48',
                cited: 0,
                tags: ['投资组合选择', '风险偏好', '参与摩擦', '退休储蓄'],
                pdf: 'assets/papers/Choukhmane_DeSilva_2026_Portfolio_Choices_Risk_Frictions_JF.pdf'
            },
            {
                title: "Asset Pricing and Risk-Sharing Implications of Alternative Pension Plan Systems",
                authors: "Coimbra, N., Gomes, F., Michaelides, A., & Shen, J.",
                year: 2026, volume: '81', issue: '1', pages: '143–188',
                cited: 0,
                tags: ['养老金', '资产定价', '风险分担', '不完全市场'],
                pdf: 'assets/papers/Coimbra_Gomes_Michaelides_etal_2026_Alternative_Pension_Plans_JF.pdf'
            },
            {
                title: "Subtle Discrimination",
                authors: "Pikulina, E. S., & Ferreira, D.",
                year: 2026, volume: '81', issue: '1', pages: '329–370',
                cited: 0,
                tags: ['隐性歧视', '晋升激励', '技能投资', '企业绩效'],
                pdf: 'assets/papers/Pikulina_Ferreira_2026_Subtle_Discrimination_JF.pdf'
            },
            {
                title: "Going Public and the Internal Organization of the Firm",
                authors: "Bias, D., Lochner, B., Obernberger, S., & Sevilir, M.",
                year: 2026, volume: '81', issue: '1', pages: '459–506',
                cited: 0,
                tags: ['首次公开募股', '企业层级', '组织变革', '人力资本'],
                pdf: 'assets/papers/Bias_Lochner_Obernberger_etal_2026_Going_Public_Firm_Organization_JF.pdf'
            },
            {
                title: "Second Chance: Life with Less Student Debt",
                authors: "Di Maggio, M., Kalda, A., & Yao, V.",
                year: 2026, volume: '81', issue: '1', pages: '507–550',
                cited: 0,
                tags: ['学生贷款', '债务减免', '债务违约', '经济流动性'],
                pdf: 'assets/papers/DiMaggio_Kalda_Yao_2026_Second_Chance_Student_Debt_JF.pdf'
            },
            {
                title: "Carbon Pricing versus Green Finance",
                authors: "Pedersen, L. H.",
                year: 2026, volume: '81', issue: '2', pages: '561–602',
                cited: 0,
                tags: ['碳定价', '绿色金融', '可持续金融', '气候变化'],
                pdf: 'assets/papers/Pedersen_2026_Carbon_Pricing_Green_Finance_JF.pdf'
            },
            {
                title: "Corporate ESG Profiles and Investor Horizons",
                authors: "Starks, L. T., Venkat, P., & Zhu, Q.",
                year: 2026, volume: '81', issue: '2', pages: '603–642',
                cited: 0,
                tags: ['ESG投资', '机构投资者', '投资期限', '套利限制'],
                pdf: 'assets/papers/Starks_Venkat_Zhu_2026_ESG_Investor_Horizons_JF.pdf'
            },
            {
                title: "Bank Monitoring with On-Site Inspections",
                authors: "Heitz, A. R., Martin, C., & Ufier, A.",
                year: 2026, volume: '81', issue: '2', pages: '687–738',
                cited: 0,
                tags: ['银行监管', '现场检查', '信贷供给', '不良贷款'],
                pdf: 'assets/papers/Heitz_Martin_Ufier_2026_Bank_Monitoring_Inspections_JF.pdf'
            },
            {
                title: "The Benefits of Access: Evidence from Private Meetings with Portfolio Firms",
                authors: "Becht, M., Franks, J., & Wagner, H. F.",
                year: 2026, volume: '81', issue: '2', pages: '739–790',
                cited: 0,
                tags: ['机构投资者', '私人会谈', '软信息', '公司治理'],
                pdf: 'assets/papers/Becht_Franks_Wagner_2026_Private_Meetings_Portfolio_Firms_JF.pdf'
            },
            {
                title: "Institutional Investor Attention",
                authors: "Kwan, A., Liu, Y., & Matthies, B.",
                year: 2026, volume: '81', issue: '2', pages: '791–828',
                cited: 0,
                tags: ['投资者关注', '基金配置', '财经新闻', '基金业绩'],
                pdf: 'assets/papers/Kwan_Liu_Matthies_2026_Institutional_Investor_Attention_JF.pdf'
            },
            {
                title: "Monetary Policy, Inflation, and Crises: Evidence from History and Administrative Data",
                authors: "Jiménez, G., Kuvshinov, D., Peydró, J.-L., & Richter, B.",
                year: 2026, volume: '81', issue: '2', pages: '923–970',
                cited: 0,
                tags: ['货币政策', '银行危机', '信贷周期', '资产价格'],
                pdf: 'assets/papers/Jimenez_Kuvshinov_Peydro_etal_2026_Monetary_Policy_Inflation_Crises_JF.pdf'
            },
            {
                title: "Monetary Policy and Wealth Effects: The Role of Risk and Heterogeneity",
                authors: "Caramp, N., & Silva, D. H.",
                year: 2026, volume: '81', issue: '2', pages: '1011–1052',
                cited: 0,
                tags: ['货币政策', '财富效应', '风险溢价', '异质性主体'],
                pdf: 'assets/papers/Caramp_Silva_2026_Monetary_Policy_Wealth_Effects_JF.pdf'
            },
            {
                title: "FinTech Lending and Cashless Payments",
                authors: "Ghosh, P., Vallee, B., & Zeng, Y.",
                year: 2026, volume: '81', issue: '2', pages: '1053–1102',
                cited: 0,
                tags: ['金融科技', '无现金支付', '信贷可得性', '违约风险'],
                pdf: 'assets/papers/Ghosh_Vallee_Zeng_2026_FinTech_Lending_Cashless_Payments_JF.pdf'
            },
            {
                title: "Competition Enforcement and Accounting for Intangible Capital",
                authors: "Kepler, J. D., McClure, C. G., & Stewart, C. R.",
                year: 2026, volume: '81', issue: '3', pages: '1217–1264',
                cited: 0,
                tags: ['反垄断', '无形资产', '并购审查', '市场势力'],
                pdf: 'assets/papers/Kepler_McClure_Stewart_2026_Competition_Enforcement_Intangible_Capital_JF.pdf'
            },
            {
                title: "The (Missing) Relation between Acquisition Announcement Returns and Value Creation",
                authors: "Ben-David, I., Bhattacharya, U., Huang, R., & Jacobsen, S.",
                year: 2026, volume: '81', issue: '3', pages: '1265–1320',
                cited: 0,
                tags: ['并购公告', '异常收益', '价值创造', '信息含量'],
                pdf: 'assets/papers/BenDavid_Bhattacharya_Huang_etal_2026_Acquisition_Returns_Value_Creation_JF.pdf'
            },
            {
                title: "The Voting Premium",
                authors: "Levit, D., Malenko, N., & Maug, E.",
                year: 2026, volume: '81', issue: '3', pages: '1321–1376',
                cited: 0,
                tags: ['投票权', '控股股东', '公司治理', '股东冲突'],
                pdf: 'assets/papers/Levit_Malenko_Maug_2026_Voting_Premium_JF.pdf'
            },
            {
                title: "Leader-Follower Dynamics in Shareholder Activism",
                authors: "Cetemen, D., Cisternas, G., Kolb, A., & Viswanathan, S.",
                year: 2026, volume: '81', issue: '3', pages: '1377–1436',
                cited: 0,
                tags: ['股东积极主义', '信息交易', '搭便车', '价格效率'],
                pdf: 'assets/papers/Cetemen_Cisternas_Kolb_etal_2026_Leader_Follower_Activism_JF.pdf'
            },
            {
                title: "Size, Returns, and Value: Do Private Equity Firms Allocate Capital According to Manager Skill?",
                authors: "Braun, R., Dorau, N., Jenkinson, T., & Urban, D.",
                year: 2026, volume: '81', issue: '3', pages: '1661–1700',
                cited: 0,
                tags: ['私募股权', '资本配置', '经理人技能', '基金规模'],
                pdf: 'assets/papers/Braun_Dorau_Jenkinson_etal_2026_Private_Equity_Capital_Skill_JF.pdf'
            },
            {
                title: "The Effect of Advisors’ Incentives on Clients’ Investments",
                authors: "Battiston, D., Blanes i Vidal, J., Hortala-Vallve, R., & Lou, D.",
                year: 2026, volume: '81', issue: '3', pages: '1701–1740',
                cited: 0,
                tags: ['投资顾问', '激励扭曲', '监管改革', '投资组合效率'],
                pdf: 'assets/papers/Battiston_BlanesiVidal_HortalaVallve_etal_2026_Advisors_Incentives_Client_Investments_JF.pdf'
            },
            {
                title: "Model Ambiguity versus Model Misspecification in Dynamic Portfolio Choice",
                authors: "Maenhout, P. J., Xing, H., & Balter, A. G.",
                year: 2026, volume: '81', issue: '3', pages: '1741–1796',
                cited: 0,
                tags: ['模型模糊性', '模型误设', '动态组合', '稳健控制'],
                pdf: 'assets/papers/Maenhout_Xing_Balter_2026_Model_Ambiguity_Misspecification_JF.pdf'
            },
            {
                title: "Partisan Entrepreneurship",
                authors: "Engelberg, J., Guzman, J., Lu, R., & Mullins, W.",
                year: 2026, volume: '81', issue: '4', pages: '1841–1892',
                cited: 0,
                tags: ['政治倾向', '创业活动', '企业家精神', '政党更替'],
                pdf: 'assets/papers/Engelberg_Guzman_Lu_etal_2026_Partisan_Entrepreneurship_JF.pdf'
            },
            {
                title: "Why Have CEO Pay Levels Become Less Diverse?",
                authors: "Jochem, T., Ormazabal, G., & Rajamani, A.",
                year: 2026, volume: '81', issue: '4', pages: '1893–1950',
                cited: 0,
                tags: ['CEO薪酬', '薪酬基准', '同行比较', '公司治理'],
                pdf: 'assets/papers/Jochem_Ormazabal_Rajamani_2026_CEO_Pay_Diversity_JF.pdf'
            },
            {
                title: "Bank Competition Amid Digital Disruption: Implications for Financial Inclusion",
                authors: "Jiang, E. X., Yu, G. Y., & Zhang, J.",
                year: 2026, volume: '81', issue: '4', pages: '1951–2004',
                cited: 0,
                tags: ['银行竞争', '数字金融', '移动银行', '金融包容'],
                pdf: 'assets/papers/Jiang_Yu_Zhang_2026_Bank_Competition_Digital_Disruption_JF.pdf'
            },
            {
                title: "The Debt-Equity Spread",
                authors: "Chen, H., Chen, Z., & Li, J.",
                year: 2026, volume: '81', issue: '4', pages: '2005–2062',
                cited: 0,
                tags: ['债务股权价差', '市场分割', '资产错误定价', '股票债券收益'],
                pdf: 'assets/papers/Chen_Chen_Li_2026_Debt_Equity_Spread_JF.pdf'
            },
            {
                title: "Detecting Informed Trading Risk from Undercutting Activity",
                authors: "Barardehi, Y. H., Dixon, P., & Liu, Q.",
                year: 2026, volume: '81', issue: '4', pages: '2109–2164',
                cited: 0,
                tags: ['知情交易', '流动性风险', '订单流', '信息不对称'],
                pdf: 'assets/papers/Barardehi_Dixon_Liu_2026_Informed_Trading_Undercutting_JF.pdf'
            },
            {
                title: "Quote Competition in Corporate Bonds",
                authors: "Hendershott, T., Li, D., Livdan, D., et al.",
                year: 2026, volume: '81', issue: '4', pages: '2165–2216',
                cited: 0,
                tags: ['公司债券', '报价竞争', '交易成本', '做市商'],
                pdf: 'assets/papers/Hendershott_Li_Livdan_etal_2026_Quote_Competition_Corporate_Bonds_JF.pdf'
            },
            {
                title: "Consumption in Asset Returns",
                authors: "Bryzgalova, S., Huang, J., & Julliard, C.",
                year: 2026, volume: '81', issue: '4', pages: '2271–2330',
                cited: 0,
                tags: ['消费风险', '资产收益', '风险溢价', '递归效用'],
                pdf: 'assets/papers/Bryzgalova_Huang_Julliard_2026_Consumption_Asset_Returns_JF.pdf'
            },
            {
                title: "Hedger of Last Resort: Evidence from Brazilian FX Interventions, Local Credit, and Global Financial Cycles",
                authors: "Gonzalez, R. B., Khametshin, D., Peydró, J.-L., & Polo, A.",
                year: 2026, volume: '81', issue: '4', pages: '2331–2370',
                cited: 0,
                tags: ['外汇干预', '本地信贷', '金融传染', '全球金融周期'],
                pdf: 'assets/papers/Gonzalez_Khametshin_Peydro_etal_2026_FX_Interventions_Local_Credit_JF.pdf'
            },
            {
                title: "Cash Heterogeneity and the Payout Channel of Monetary Policy",
                authors: "Pazarbaşı, A.",
                year: 2026, volume: '81', issue: '4', pages: '2371–2418',
                cited: 0,
                tags: ['现金持有', '股票回购', '货币政策传导', '资产价格'],
                pdf: 'assets/papers/Pazarbasi_2026_Cash_Heterogeneity_Payout_Channel_JF.pdf'
            },
            {
                title: "Can Small Businesses Survive Chapter 11?",
                authors: "Hotchkiss, E., Iverson, B., & Zheng, X.",
                year: 2026, volume: '81', issue: '5', pages: '2493–2542',
                cited: 0,
                tags: ['破产重整', '小微企业', '债权人保护', '企业存续'],
                pdf: 'assets/papers/Hotchkiss_Iverson_Zheng_2026_Small_Businesses_Chapter_11_JF.pdf'
            },
            {
                title: "Board Dynamics over the Startup Life Cycle",
                authors: "Ewens, M., & Malenko, N.",
                year: 2026, volume: '81', issue: '5', pages: '2543–2594',
                cited: 0,
                tags: ['创业企业', '董事会', '风险投资', '公司治理'],
                pdf: 'assets/papers/Ewens_Malenko_2026_Startup_Board_Dynamics_JF.pdf'
            },
            {
                title: "Learning in the Limit: Income Inference from Credit Extensions",
                authors: "Yin, X.",
                year: 2026, volume: '81', issue: '5', pages: '2729–2772',
                cited: 0,
                tags: ['信用额度', '收入预期', '消费支出', '信贷供给'],
                pdf: 'assets/papers/Yin_2026_Income_Inference_Credit_Extensions_JF.pdf'
            },
            {
                title: "Twin Defaults and Bank Capital Requirements",
                authors: "Mendicino, C., Nikolov, K., Rubio-Ramirez, J., et al.",
                year: 2026, volume: '81', issue: '5', pages: '2887–2932',
                cited: 0,
                tags: ['银行资本', '双重违约', '金融稳定', '宏观审慎'],
                pdf: 'assets/papers/Mendicino_Nikolov_RubioRamirez_etal_2026_Twin_Defaults_Bank_Capital_JF.pdf'
            },
            {
                title: "The Rising Tide Lifts Some Interest Rates: Climate Change, Natural Disasters, and Loan Pricing",
                authors: "Correa, R., He, A., Herpfer, C., & Lel, U.",
                year: 2026, volume: '81', issue: '5', pages: '2933–2984',
                cited: 0,
                tags: ['气候变化', '自然灾害', '贷款定价', '信用风险'],
                pdf: 'assets/papers/Correa_He_Herpfer_etal_2026_Climate_Disaster_Loan_Pricing_JF.pdf'
            },
            {
                title: "Climate Change, Demand Uncertainty, and Firms’ Investments: Evidence from Planned Power Plants",
                authors: "Lin, C., Schmid, T., & Weisbach, M. S.",
                year: 2026, volume: '81', issue: '5', pages: '2985–3034',
                cited: 0,
                tags: ['气候变化', '需求不确定性', '企业投资', '电力行业'],
                pdf: 'assets/papers/Lin_Schmid_Weisbach_2026_Climate_Change_Investment_Uncertainty_JF.pdf'
            },
        ]
    },

    /* ---------------- JFE ---------------- */
    jfe: {
        abbr: 'JFE',
        nameEn: 'Journal of Financial Economics',
        nameCn: '《金融经济学杂志》',
        meta: 'Elsevier · Est. 1974',
        desc: '公司金融与金融经济学领域的旗舰期刊，以发表具有长期影响力的理论' +
              '与实证研究著称。代理理论、资本结构、股利政策、并购重组等经典文献' +
              '多首发于此。',
        papers: [
            {
                title: 'Ripples into Waves: Trade Networks, Economic Activity, and Asset Prices',
                authors: 'Chang, J. (Jinfan), Du, H., Lou, D., & Polk, C.',
                year: 2022, volume: '145', issue: '1', pages: '217–238',
                cited: 0,
                tags: ['贸易网络', '主权CDS', '收益可预测性'],
                pdf: 'assets/papers/Chang_Du_Lou_Polk_2022_Ripples_into_Waves_JFE.pdf'
            },
            {
                title: 'Trading and Arbitrage in Cryptocurrency Markets',
                authors: 'Makarov, I., & Schoar, A.',
                year: 2020, volume: '135', issue: '2', pages: '293–319',
                cited: 0,
                tags: ['加密货币', '套利', '市场分割'],
                pdf: 'assets/papers/Makarov_Schoar_2020_Trading_Arbitrage_Cryptocurrency_JFE.pdf'
            },
            {
                title: 'Momentum Crashes',
                authors: 'Daniel, K., & Moskowitz, T. J.',
                year: 2016, volume: '122', issue: '', pages: '221–247',
                cited: 0,
                tags: ['动量崩溃', '市场异象', '恐慌状态'],
                pdf: 'assets/papers/Daniel_Moskowitz_2016_Momentum_Crashes_JFE.pdf'
            },
            {
                title: 'Betting Against Beta',
                authors: 'Frazzini, A., & Pedersen, L. H.',
                year: 2014, volume: '111', issue: '1', pages: '1–25',
                cited: 0,
                tags: ['BAB', '杠杆约束', 'beta异象'],
                pdf: 'assets/papers/Frazzini_Pedersen_2014_Betting_Against_Beta_JFE.pdf'
            },
            {
                title: 'Time Series Momentum',
                authors: 'Moskowitz, T. J., Ooi, Y. H., & Pedersen, L. H.',
                year: 2012, volume: '104', issue: '2', pages: '228–250',
                cited: 0,
                tags: ['时序动量', '趋势跟踪', '期货'],
                pdf: 'assets/papers/Moskowitz_Ooi_Pedersen_2012_Time_Series_Momentum_JFE.pdf'
            },
            {
                title: "Implicit extrapolation and the beliefs channel of investment demand",
                authors: "Liu, H., & Palmer, C.",
                year: 2026, volume: '175', issue: '1', pages: '104172',
                cited: 0,
                tags: ['外推预期', '信念渠道', '房地产投资', '预期调查'],
                pdf: 'assets/papers/Liu_Palmer_2026_Implicit_Extrapolation_Beliefs_Channel_JFE.pdf'
            },
            {
                title: "Demand disagreement",
                authors: "Heyerdahl-Larsen, C., & Illeditsch, P.",
                year: 2026, volume: '175', issue: '1', pages: '104191',
                cited: 0,
                tags: ['异质信念', '债券风险溢价', '收益率波动', '期限结构'],
                pdf: 'assets/papers/Heyerdahl_Larsen_Illeditsch_2026_Demand_Disagreement_JFE.pdf'
            },
            {
                title: "Policy uncertainty reduces green innovation",
                authors: "Wang, M., Wurgler, J., & Zhang, H.",
                year: 2026, volume: '175', issue: '1', pages: '104189',
                cited: 0,
                tags: ['政策不确定性', '绿色创新', '企业研发', '环境补贴'],
                pdf: 'assets/papers/Wang_Wurgler_Zhang_2026_Policy_Uncertainty_Green_Innovation_JFE.pdf'
            },
            {
                title: "The canary in the coal decline: Appalachian household finance and the transition from fossil fuels",
                authors: "Blonz, J., Roth Tran, B., & Troland, E.",
                year: 2026, volume: '175', issue: '1', pages: '104167',
                cited: 0,
                tags: ['家庭金融', '信用评分', '能源转型', '财务困境'],
                pdf: 'assets/papers/Blonz_RothTran_Troland_2026_Canary_Coal_Decline_JFE.pdf'
            },
            {
                title: "Institutions' return expectations across assets and time",
                authors: "Dahlquist, M., & Ibert, M.",
                year: 2026, volume: '175', issue: '1', pages: '104188',
                cited: 0,
                tags: ['主观风险溢价', '机构投资者', '预期异质性', '资产配置'],
                pdf: 'assets/papers/Dahlquist_Ibert_2026_Institutions_Return_Expectations_JFE.pdf'
            },
            {
                title: "Policy news and stock market volatility",
                authors: "Baker, S. R., Bloom, N., Davis, S. J., & Kost, K.",
                year: 2026, volume: '175', issue: '1', pages: '104187',
                cited: 0,
                tags: ['政策新闻', '股市波动率', '文本分析', 'EMV指数'],
                pdf: 'assets/papers/Baker_Bloom_Davis_Kost_2026_Policy_News_Market_Volatility_JFE.pdf'
            },
            {
                title: "Discount factors and monetary policy: Evidence from dual-listed stocks",
                authors: "Vandeweyer, Q., Yang, M., & Yannelis, C.",
                year: 2026, volume: '175', issue: '1', pages: '104190',
                cited: 0,
                tags: ['货币政策传导', '折现率渠道', '双重上市股票', '价格比率'],
                pdf: 'assets/papers/Vandeweyer_Yang_Yannelis_2026_Discount_Factors_Monetary_Policy_JFE.pdf'
            },
            {
                title: "Securing technological leadership? The cost of export controls on firms",
                authors: "Crosignani, M., Han, L., Macchiavelli, M., & Silva, A. F.",
                year: 2026, volume: '175', issue: '1', pages: '104192',
                cited: 0,
                tags: ['出口管制', '地缘政治风险', '供应链重构', '企业价值'],
                pdf: 'assets/papers/Crosignani_Han_Macchiavelli_Silva_2026_Cost_Export_Controls_JFE.pdf'
            },
            {
                title: "How costly are cultural biases? Evidence from FinTech",
                authors: "D'Acunto, F., Ghosh, P., & Rossi, A. G.",
                year: 2026, volume: '175', issue: '1', pages: '104202',
                cited: 0,
                tags: ['文化偏误', 'P2P借贷', '智能投顾', '族群歧视'],
                pdf: 'assets/papers/DAcunto_Ghosh_Rossi_2026_Cultural_Biases_FinTech_JFE.pdf'
            },
            {
                title: "Investing in misallocation",
                authors: "Kılıç, M., & Tüzel, Ş.",
                year: 2026, volume: '176', issue: '2', pages: '104208',
                cited: 0,
                tags: ['资本错配', '边际资本产出', '企业投资', '内生增长'],
                pdf: 'assets/papers/Kilic_Tuzel_2026_Investing_Misallocation_JFE.pdf'
            },
            {
                title: "Richer earnings dynamics, consumption and portfolio choice over the life cycle",
                authors: "Gálvez, J., & Paz-Pardo, G.",
                year: 2026, volume: '176', issue: '2', pages: '104206',
                cited: 0,
                tags: ['收入风险', '生命周期', '投资组合选择', '股市参与'],
                pdf: 'assets/papers/Galvez_PazPardo_2026_Earnings_Dynamics_Portfolio_Choice_JFE.pdf'
            },
            {
                title: "Bank consolidation and uniform pricing",
                authors: "Granja, J., & Paixão, N.",
                year: 2026, volume: '176', issue: '2', pages: '104204',
                cited: 0,
                tags: ['银行并购', '统一定价', '存款利率', '反垄断'],
                pdf: 'assets/papers/Granja_Paixao_2026_Bank_Consolidation_Uniform_Pricing_JFE.pdf'
            },
            {
                title: "Public goods under financial distress",
                authors: "Janas, P.",
                year: 2026, volume: '176', issue: '2', pages: '104205',
                cited: 0,
                tags: ['地方公共品', '市政债券', '大萧条', '财政紧缩'],
                pdf: 'assets/papers/Janas_2026_Public_Goods_Financial_Distress_JFE.pdf'
            },
            {
                title: "Manufacturing risk-free government debt",
                authors: "Jiang, Z., Lustig, H., Van Nieuwerburgh, S., & Xiaolan, M. Z.",
                year: 2026, volume: '176', issue: '2', pages: '104203',
                cited: 0,
                tags: ['主权债务', '无风险利率', '财政盈余', '宏观风险'],
                pdf: 'assets/papers/Jiang_Lustig_VanNieuwerburgh_Xiaolan_2026_Risk_Free_Government_Debt_JFE.pdf'
            },
            {
                title: "Sequential credit markets",
                authors: "Axelson, U., & Makarov, I.",
                year: 2026, volume: '176', issue: '2', pages: '104216',
                cited: 0,
                tags: ['顺序搜索', '逆向选择', '信贷市场', '中介租金'],
                pdf: 'assets/papers/Axelson_Makarov_2026_Sequential_Credit_Markets_JFE.pdf'
            },
            {
                title: "Appropriated growth",
                authors: "Chen, Y., Li, X., Thakor, R. T., & Ward, C.",
                year: 2026, volume: '176', issue: '2', pages: '104207',
                cited: 0,
                tags: ['无形资产投资', '劳动力流动', '代理摩擦', '知识溢出'],
                pdf: 'assets/papers/Chen_Li_Thakor_Ward_2026_Appropriated_Growth_JFE.pdf'
            },
            {
                title: "Social media as a bank run catalyst",
                authors: "Cookson, J. A., Fox, C., Gil-Bazo, J., et al.",
                year: 2026, volume: '176', issue: '2', pages: '104218',
                cited: 0,
                tags: ['银行挤兑', '社交媒体', '存款外流', '硅谷银行'],
                pdf: 'assets/papers/Cookson_Fox_GilBazo_etal_2026_Social_Media_Bank_Run_JFE.pdf'
            },
            {
                title: "Do teams alleviate or exacerbate overreaction in beliefs?",
                authors: "Barahona, R., Cassella, S., Jansen, K. A. E., & Pezone, V.",
                year: 2026, volume: '176', issue: '2', pages: '104219',
                cited: 0,
                tags: ['信念过度反应', '团队协作', '随机实验', '基金经理'],
                pdf: 'assets/papers/Barahona_Cassella_Jansen_Pezone_2026_Teams_Overreaction_Beliefs_JFE.pdf'
            },
            {
                title: "The benchmark greenium",
                authors: "D'Amico, S., Klausmann, J., & Pancost, N. A.",
                year: 2026, volume: '176', issue: '2', pages: '104217',
                cited: 0,
                tags: ['绿色溢价', '绿色债券', 'ESG投资', '期限结构模型'],
                pdf: 'assets/papers/DAmico_Klausmann_Pancost_2026_Benchmark_Greenium_JFE.pdf'
            },
            {
                title: "Windfall income shocks with finite planning horizons",
                authors: "Boutros, M.",
                year: 2026, volume: '176', issue: '2', pages: '104174',
                cited: 0,
                tags: ['意外收入', '有限规划视界', '有限理性', '边际消费倾向'],
                pdf: 'assets/papers/Boutros_2026_Windfall_Income_Shocks_JFE.pdf'
            },
            {
                title: "Regional Banks, Aggregate Effects",
                authors: "Maingi, Q.",
                year: 2026, volume: '176', issue: '2', pages: '104226',
                cited: 0,
                tags: ['区域银行', '空间模型', '存款再配置', '总量产出'],
                pdf: 'assets/papers/Maingi_2026_Regional_Banks_Aggregate_Effects_JFE.pdf'
            },
            {
                title: "Prospect theory in the field: Revealed preferences from mutual fund flows",
                authors: "Han, B., Sui, P., & Yang, W.",
                year: 2026, volume: '176', issue: '2', pages: '104221',
                cited: 0,
                tags: ['前景理论', '基金资金流', '显示性偏好', '离散选择'],
                pdf: 'assets/papers/Han_Sui_Yang_2026_Prospect_Theory_Mutual_Fund_Flows_JFE.pdf'
            },
            {
                title: "Government bond risk and return in the US and China",
                authors: "Carpenter, J. N., Lu, F., & Whitelaw, R. F.",
                year: 2026, volume: '176', issue: '2', pages: '104224',
                cited: 0,
                tags: ['债券风险溢价', '利率风险', '期限结构', '中美比较'],
                pdf: 'assets/papers/Carpenter_Lu_Whitelaw_2026_Government_Bond_Risk_Return_JFE.pdf'
            },
            {
                title: "Intermediation frictions in equity markets",
                authors: "Seegmiller, B.",
                year: 2026, volume: '176', issue: '2', pages: '104223',
                cited: 0,
                tags: ['中介摩擦', '风险承受力', '资产定价', '经销商银行'],
                pdf: 'assets/papers/Seegmiller_2026_Intermediation_Frictions_Equity_Markets_JFE.pdf'
            },
            {
                title: "Deep surrogates for finance: With an application to option pricing",
                authors: "Chen, H., Didisheim, A., & Scheidegger, S.",
                year: 2026, volume: '177', issue: '3', pages: '104222',
                cited: 0,
                tags: ['深度神经网络', '期权定价', '代理模型', '尾部风险'],
                pdf: 'assets/papers/Chen_Didisheim_Scheidegger_2026_Deep_Surrogates_Option_Pricing_JFE.pdf'
            },
            {
                title: "The secular decline in interest rates and the rise of shadow banks",
                authors: "Sarto, A., & Wang, O.",
                year: 2026, volume: '177', issue: '3', pages: '104228',
                cited: 0,
                tags: ['影子银行', '低利率', '净息差', '抵押贷款'],
                pdf: 'assets/papers/Sarto_Wang_2026_Secular_Decline_Shadow_Banks_JFE.pdf'
            },
            {
                title: "Index rebalancing and stock market composition: Do indexes time the market?",
                authors: "Sammon, M., & Shim, J. J.",
                year: 2026, volume: '177', issue: '3', pages: '104229',
                cited: 0,
                tags: ['指数再平衡', '指数基金', '市场择时', '交易成本'],
                pdf: 'assets/papers/Sammon_Shim_2026_Index_Rebalancing_Market_Timing_JFE.pdf'
            },
            {
                title: "Constrained by law: The impact of fiduciary duties on portfolios and prices in US equity markets",
                authors: "Cassella, S., Rizzo, A. E., Spalt, O. G., & Zimmerer, L.",
                year: 2026, volume: '177', issue: '3', pages: '104227',
                cited: 0,
                tags: ['信托责任', '机构投资者', '需求效应', '股票价格'],
                pdf: 'assets/papers/Cassella_Rizzo_Spalt_Zimmerer_2026_Fiduciary_Duties_Equity_JFE.pdf'
            },
            {
                title: "The incentives of SPAC sponsors",
                authors: "Feng, F., Nohel, T., Tian, X., et al.",
                year: 2026, volume: '177', issue: '3', pages: '104220',
                cited: 0,
                tags: ['特殊目的收购公司', '发起人激励', '结构估计', '契约摩擦'],
                pdf: 'assets/papers/Feng_Nohel_Tian_etal_2026_Incentives_SPAC_Sponsors_JFE.pdf'
            },
            {
                title: "Investments that make our homes greener: The role of regulation",
                authors: "Clara, N., Cocco, J. F., Naaraayanan, S. L., & Sharma, V.",
                year: 2026, volume: '177', issue: '3', pages: '104236',
                cited: 0,
                tags: ['住房节能改造', '监管干预', '租赁市场', '能源效率'],
                pdf: 'assets/papers/Clara_Cocco_Naaraayanan_Sharma_2026_Greener_Homes_Regulation_JFE.pdf'
            },
            {
                title: "Retail option traders and the implied volatility surface",
                authors: "Eaton, G. W., Green, T. C., Roseman, B. S., & Wu, Y.",
                year: 2026, volume: '177', issue: '3', pages: '104238',
                cited: 0,
                tags: ['散户期权交易', '隐含波动率曲面', '交易中断', '需求冲击'],
                pdf: 'assets/papers/Eaton_Green_Roseman_Wu_2026_Retail_Option_Traders_Volatility_JFE.pdf'
            },
            {
                title: "Committing to trade: A theory of intermediation",
                authors: "Sannino, F.",
                year: 2026, volume: '178', issue: '4', pages: '104249',
                cited: 0,
                tags: ['柠檬市场', '逆向选择', '金融中介', '场外市场'],
                pdf: 'assets/papers/Sannino_2026_Committing_Trade_Intermediation_JFE.pdf'
            },
            {
                title: "Duration-based stock valuation: Reassessing stock market performance and volatility",
                authors: "van Binsbergen, J. H.",
                year: 2026, volume: '178', issue: '4', pages: '104248',
                cited: 0,
                tags: ['股权久期', '股权溢价', '超额波动', '长期停滞'],
                pdf: 'assets/papers/vanBinsbergen_2026_Duration_Based_Stock_Valuation_JFE.pdf'
            },
            {
                title: "Hidden alpha",
                authors: "Ammann, M., Cochardt, A., Cohen, L., & Heller, S.",
                year: 2026, volume: '178', issue: '4', pages: '104225',
                cited: 0,
                tags: ['内幕交易', '隐藏社交网络', '基金经理', '私有信息'],
                pdf: 'assets/papers/Ammann_Cochardt_Cohen_Heller_2026_Hidden_Alpha_JFE.pdf'
            },
            {
                title: "Housing affordability and parental income support: The role of mortgage co-signing",
                authors: "Allen, J., Carmichael, K., Clark, R., et al.",
                year: 2026, volume: '178', issue: '4', pages: '104239',
                cited: 0,
                tags: ['住房可负担性', '按揭共同签署', '代际支持', '借贷约束'],
                pdf: 'assets/papers/Allen_Carmichael_Clark_etal_2026_Housing_Affordability_CoSigning_JFE.pdf'
            },
            {
                title: "How do income-driven repayment plans benefit student debt borrowers?",
                authors: "Catherine, S., Ebrahimian, M., & Yannelis, C.",
                year: 2026, volume: '178', issue: '4', pages: '104253',
                cited: 0,
                tags: ['学生贷款', '收入驱动还款', '生命周期模型', '消费平滑'],
                pdf: 'assets/papers/Catherine_Ebrahimian_Yannelis_2026_Income_Driven_Repayment_JFE.pdf'
            },
            {
                title: "Hurdle rate buffers and bargaining power in asset acquisition",
                authors: "Barry, J. W., Carlin, B. I., Crane, A. D., & Graham, J. R.",
                year: 2026, volume: '178', issue: '4', pages: '104240',
                cited: 0,
                tags: ['门槛收益率', '议价能力', '并购', 'CFO调查'],
                pdf: 'assets/papers/Barry_Carlin_Crane_Graham_2026_Hurdle_Rate_Buffers_JFE.pdf'
            },
            {
                title: "Learning by lending securities",
                authors: "Nurisso, G. C.",
                year: 2026, volume: '178', issue: '4', pages: '104237',
                cited: 0,
                tags: ['证券借贷', '卖空约束', '价格效率', '指数基金'],
                pdf: 'assets/papers/Nurisso_2026_Learning_Lending_Securities_JFE.pdf'
            },
            {
                title: "Picking partners: Manager selection in private markets",
                authors: "Goyal, A., Wahal, S., & Yavuz, M. D.",
                year: 2026, volume: '178', issue: '4', pages: '104250',
                cited: 0,
                tags: ['私募股权', '管理人选择', '机构投资者', '业绩追逐'],
                pdf: 'assets/papers/Goyal_Wahal_Yavuz_2026_Picking_Partners_Manager_Selection_JFE.pdf'
            },
            {
                title: "Innovation spillovers across U.S. tech clusters",
                authors: "Giroud, X., Liu, E., & Mueller, H.",
                year: 2026, volume: '179', issue: '5', pages: '104264',
                cited: 0,
                tags: ['创新溢出', '科技集群', '企业网络', '空间模型'],
                pdf: 'assets/papers/Giroud_Liu_Mueller_2026_Innovation_Spillovers_Tech_Clusters_JFE.pdf'
            },
            {
                title: "Intervening against the Fed",
                authors: "Rodnyansky, A., Timmer, Y., & Yago, N.",
                year: 2026, volume: '179', issue: '5', pages: '104265',
                cited: 0,
                tags: ['外汇干预', '货币政策溢出', '美元债务', '资产负债表渠道'],
                pdf: 'assets/papers/Rodnyansky_Timmer_Yago_2026_Intervening_Against_Fed_JFE.pdf'
            },
            {
                title: "Liquidity characteristics of market anomalies and institutional trading",
                authors: "Cao, C., Liang, B., Yao, T., & Zhang, A.",
                year: 2026, volume: '179', issue: '5', pages: '104254',
                cited: 0,
                tags: ['市场异象', '流动性特征', '机构交易', '市场效率'],
                pdf: 'assets/papers/Cao_Liang_Yao_Zhang_2026_Liquidity_Market_Anomalies_JFE.pdf'
            },
            {
                title: "Partial homeownership: A quantitative analysis",
                authors: "Brandsaas, E. E., & Kvaerner, J. S.",
                year: 2026, volume: '179', issue: '5', pages: '104256',
                cited: 0,
                tags: ['部分产权住房', '生命周期模型', '住房负担能力', '违约风险'],
                pdf: 'assets/papers/Brandsaas_Kvaerner_2026_Partial_Homeownership_JFE.pdf'
            },
            {
                title: "Which investors drive anomaly returns and how?",
                authors: "Li, Y., Sokolinski, S., & Tamoni, A.",
                year: 2026, volume: '179', issue: '5', pages: '104257',
                cited: 0,
                tags: ['异象收益', '投资者结构', '基本面交易', '散户投资者'],
                pdf: 'assets/papers/Li_Sokolinski_Tamoni_2026_Anomaly_Returns_Investors_JFE.pdf'
            },
            {
                title: "Market feedback: Evidence from the horse’s mouth",
                authors: "Goldstein, I., Liu, B., & Yang, L.",
                year: 2026, volume: '180', issue: '6', pages: '104255',
                cited: 0,
                tags: ['市场反馈', '企业调查', '股价学习', '真实效应'],
                pdf: 'assets/papers/Goldstein_Liu_Yang_2026_Market_Feedback_JFE.pdf'
            },
            {
                title: "Dual peer effects and cross-stock predictability",
                authors: "Avramov, D., Ge, S., Li, S., & Linton, O.",
                year: 2026, volume: '180', issue: '6', pages: '104274',
                cited: 0,
                tags: ['同伴效应', '截面收益预测', '机器学习', '盈利意外'],
                pdf: 'assets/papers/Avramov_Ge_Li_Linton_2026_Dual_Peer_Effects_JFE.pdf'
            },
            {
                title: "Face-to-face social interactions and local informational advantage",
                authors: "Lee, R. Y.",
                year: 2026, volume: '180', issue: '6', pages: '104280',
                cited: 0,
                tags: ['面对面交流', '本地信息优势', '共同基金', '软信息'],
                pdf: 'assets/papers/Lee_2026_Face_To_Face_Social_Interactions_JFE.pdf'
            },
            {
                title: "Past is prologue: Inference from the cross section of returns around an event",
                authors: "Cohn, J. B., Johnson, T. L., Liu, Z., & Wardlaw, M. I.",
                year: 2026, volume: '180', issue: '6', pages: '104278',
                cited: 0,
                tags: ['事件研究', '截面收益', '混杂事件', '统计推断'],
                pdf: 'assets/papers/Cohn_Johnson_Liu_Wardlaw_2026_Past_Is_Prologue_JFE.pdf'
            },
            {
                title: "Operational shorting and ETF liquidity provision",
                authors: "Evans, R. B., Moussawi, R., Pagano, M. S., & Sedunov, J.",
                year: 2026, volume: '180', issue: '6', pages: '104241',
                cited: 0,
                tags: ['ETF基金', '操作型卖空', '流动性提供', '做市商'],
                pdf: 'assets/papers/Evans_Moussawi_Pagano_Sedunov_2026_Operational_Shorting_JFE.pdf'
            },
            {
                title: "Did pandemic relief fraud inflate house prices?",
                authors: "Griffin, J. M., Kruger, S., & Mahajan, P.",
                year: 2026, volume: '180', issue: '6', pages: '104275',
                cited: 0,
                tags: ['疫情救助欺诈', '房价', 'PPP贷款', '消费外溢'],
                pdf: 'assets/papers/Griffin_Kruger_Mahajan_2026_Pandemic_Relief_Fraud_JFE.pdf'
            },
            {
                title: "Foundational processes and growth",
                authors: "Tham, W. W., Baslandze, S., Sojli, E., & Liu, L.",
                year: 2026, volume: '180', issue: '6', pages: '104276',
                cited: 0,
                tags: ['基础工艺创新', '产品创新', '企业增长', '专利文本'],
                pdf: 'assets/papers/Tham_Baslandze_Sojli_Liu_2026_Foundational_Processes_JFE.pdf'
            },
            {
                title: "Cashless payment and financial inclusion",
                authors: "Ouyang, S.",
                year: 2026, volume: '180', issue: '6', pages: '104277',
                cited: 0,
                tags: ['无现金支付', '普惠金融', '信贷可得性', '大型科技平台'],
                pdf: 'assets/papers/Ouyang_2026_Cashless_Payment_Financial_Inclusion_JFE.pdf'
            },
            {
                title: "Patents that match your standards: Firm-level evidence on competition, innovation and growth",
                authors: "Bergeaud, A., Schmidt, J., & Zago, R.",
                year: 2026, volume: '180', issue: '6', pages: '104281',
                cited: 0,
                tags: ['技术标准', '专利', '市场竞争', '研发投入'],
                pdf: 'assets/papers/Bergeaud_Schmidt_Zago_2026_Patents_Match_Standards_JFE.pdf'
            },
            {
                title: "Bonding with risk: Corporate investment and savings in risky financial assets",
                authors: "Huang, T., & Sacchetto, S.",
                year: 2026, volume: '181', issue: '7', pages: '104283',
                cited: 0,
                tags: ['风险金融资产', '预防性储蓄', '融资缺口', '企业投资'],
                pdf: 'assets/papers/Huang_Sacchetto_2026_Bonding_With_Risk_JFE.pdf'
            },
            {
                title: "Sustainable investing and market governance",
                authors: "Chen, A., Gupta, D., & Starmans, J.",
                year: 2026, volume: '181', issue: '7', pages: '104273',
                cited: 0,
                tags: ['可持续投资', '市场治理', '价格信息含量', '代理成本'],
                pdf: 'assets/papers/Chen_Gupta_Starmans_2026_Sustainable_Investing_JFE.pdf'
            },
            {
                title: "Government litigation risk and the decline in low-income mortgage lending",
                authors: "Frame, W. S., Gerardi, K., Mayer, E. J., et al.",
                year: 2026, volume: '181', issue: '7', pages: '104279',
                cited: 0,
                tags: ['政府诉讼风险', '抵押贷款', 'FHA抵押贷款保险', '信贷可得性'],
                pdf: 'assets/papers/Frame_Gerardi_Mayer_etal_2026_Government_Litigation_Risk_JFE.pdf'
            },
            {
                title: "Extrapolators and contrarians: Forecast bias and individual investor stock trading",
                authors: "Andersen, S., Dimmock, S. G., Nielsen, K. M., & Peijnenburg, K.",
                year: 2026, volume: '181', issue: '7', pages: '104291',
                cited: 0,
                tags: ['预测偏差', '个人投资者', '外推者', '反向交易'],
                pdf: 'assets/papers/Andersen_Dimmock_Nielsen_Peijnenburg_2026_Extrapolators_Contrarians_JFE.pdf'
            },
            {
                title: "Risk-averse dealers in a risk-free market—The role of trading desk risk limits",
                authors: "Li, D., Petrasek, L., & Tian, M.",
                year: 2026, volume: '181', issue: '7', pages: '104290',
                cited: 0,
                tags: ['交易商', '风险限额', '国债市场', '流动性'],
                pdf: 'assets/papers/Li_Petrasek_Tian_2026_Risk_Averse_Dealers_JFE.pdf'
            },
            {
                title: "Flying below the radar: Insider trading by executives below the top",
                authors: "Hvide, H. K., & Nielsen, K. M.",
                year: 2026, volume: '181', issue: '7', pages: '104282',
                cited: 0,
                tags: ['内部人交易', '非顶层高管', '异常收益', '披露监管'],
                pdf: 'assets/papers/Hvide_Nielsen_2026_Flying_Below_Radar_JFE.pdf'
            },
            {
                title: "Glass box machine learning and corporate bond returns",
                authors: "Bell, S., Kakhbod, A., Lettau, M., & Nazemi, A.",
                year: 2026, volume: '181', issue: '7', pages: '104294',
                cited: 0,
                tags: ['可解释机器学习', '公司债收益', '资产定价', '非线性关系'],
                pdf: 'assets/papers/Bell_Kakhbod_Lettau_Nazemi_2026_Glass_Box_Machine_Learning_JFE.pdf'
            },
            {
                title: "Financial literacy and financial crime: A regression discontinuity approach",
                authors: "Freed, P. G., & Hackney, J.",
                year: 2026, volume: '181', issue: '7', pages: '104292',
                cited: 0,
                tags: ['金融素养', '金融犯罪', '断点回归', '金融教育'],
                pdf: 'assets/papers/Freed_Hackney_2026_Financial_Literacy_Crime_JFE.pdf'
            },
            {
                title: "The co-pricing factor zoo",
                authors: "Dickerson, A., Julliard, C., & Mueller, P.",
                year: 2026, volume: '182', issue: '8', pages: '104295',
                cited: 0,
                tags: ['因子动物园', '联合定价', '公司债', '贝叶斯模型平均'],
                pdf: 'assets/papers/Dickerson_Julliard_Mueller_2026_Co_Pricing_Factor_Zoo_JFE.pdf'
            },
            {
                title: "Monetary policy transmission through the exchange rate factor structure",
                authors: "Loualiche, E., Pecora, A. R., Somogyi, F., & Ward, C.",
                year: 2026, volume: '182', issue: '8', pages: '104305',
                cited: 0,
                tags: ['货币政策传导', '汇率因子结构', '跨境资本流动', '银行贷款'],
                pdf: 'assets/papers/Loualiche_Pecora_Somogyi_Ward_2026_Monetary_Policy_Exchange_Rate_JFE.pdf'
            },
            {
                title: "Out of sight, out of mind: Divestments and the global reallocation of pollutive assets",
                authors: "Berg, T., Ma, L., & Streitz, D.",
                year: 2026, volume: '182', issue: '8', pages: '104308',
                cited: 0,
                tags: ['撤资', '污染资产', '投资者压力', '全球再配置'],
                pdf: 'assets/papers/Berg_Ma_Streitz_2026_Divestments_Pollutive_Assets_JFE.pdf'
            },
            {
                title: "Dirty air and green investments: The impact of pollution information on portfolio allocations",
                authors: "Fisman, R., Ghosh, P., Sarkar, A., & Zhang, J.",
                year: 2026, volume: '182', issue: '8', pages: '104309',
                cited: 0,
                tags: ['空气污染信息', '绿色投资', '投资组合配置', '散户投资者'],
                pdf: 'assets/papers/Fisman_Ghosh_Sarkar_Zhang_2026_Dirty_Air_Green_Investments_JFE.pdf'
            },
            {
                title: "Government debt management and inflation with real and nominal bonds",
                authors: "Schmid, L., Valaitis, V., & Villa, A. T.",
                year: 2026, volume: '182', issue: '8', pages: '104293',
                cited: 0,
                tags: ['国债管理', '通胀', '通胀保值债券', '名义债券'],
                pdf: 'assets/papers/Schmid_Valaitis_Villa_2026_Government_Debt_Management_JFE.pdf'
            },
            {
                title: "Intellectual property protection lost and competition: An examination using large language models",
                authors: "Acikalin, U. U., Caskurlu, T., Hoberg, G., & Phillips, G. M.",
                year: 2026, volume: '182', issue: '8', pages: '104306',
                cited: 0,
                tags: ['知识产权保护', '市场竞争', '大语言模型', '专利组合'],
                pdf: 'assets/papers/Acikalin_Caskurlu_Hoberg_Phillips_2026_IP_Protection_Lost_JFE.pdf'
            },
            {
                title: "Are patents with female inventors under-cited? Evidence from text estimation",
                authors: "Hochberg, Y. V., Kakhbod, A., Li, P., & Sachdeva, K.",
                year: 2026, volume: '183', issue: '9', pages: '104307',
                cited: 0,
                tags: ['女性发明人', '专利被引', '文本估计', '性别差异'],
                pdf: 'assets/papers/Hochberg_Kakhbod_Li_Sachdeva_2026_Female_Inventors_Patents_JFE.pdf'
            },
            {
                title: "The impact of introducing a (nearly) redundant security: Evidence from Malaysian corporate bonds",
                authors: "Berndt, A., Helwege, J., Liu, A., & Packer, F.",
                year: 2026, volume: '183', issue: '9', pages: '104310',
                cited: 0,
                tags: ['冗余证券', '伊斯兰债券', '一般均衡', '投资者客户群'],
                pdf: 'assets/papers/Berndt_Helwege_Liu_Packer_2026_Nearly_Redundant_Security_JFE.pdf'
            },
            {
                title: "Firm-to-firm financial linkages and dollar risk transmission",
                authors: "Hardy, B., Saffie, F., & Simonovska, I.",
                year: 2026, volume: '183', issue: '9', pages: '104311',
                cited: 0,
                tags: ['企业间金融关联', '美元风险传导', '贸易信贷', '新兴市场'],
                pdf: 'assets/papers/Hardy_Saffie_Simonovska_2026_Firm_Linkages_Dollar_Risk_JFE.pdf'
            },
            {
                title: "Angels, entrepreneurship, and employment dynamics: Evidence from investor accreditation rules",
                authors: "Lindsey, L., & Stein, L. C.",
                year: 2026, volume: '183', issue: '9', pages: '104323',
                cited: 0,
                tags: ['天使投资', '创业', '就业动态', '合格投资者'],
                pdf: 'assets/papers/Lindsey_Stein_2026_Angels_Entrepreneurship_Employment_JFE.pdf'
            },
            {
                title: "Measuring firms’ capability to absorb external knowledge",
                authors: "Woeppel, M., & Yavuz, M. D.",
                year: 2026, volume: '183', issue: '9', pages: '104322',
                cited: 0,
                tags: ['吸收能力', '外部知识', '专利信息', '创新增长'],
                pdf: 'assets/papers/Woeppel_Yavuz_2026_Absorb_External_Knowledge_JFE.pdf'
            },
            {
                title: "Blended finance",
                authors: "Flammer, C., Giroux, T., & Heal, G. M.",
                year: 2026, volume: '183', issue: '9', pages: '104321',
                cited: 0,
                tags: ['混合融资', '优惠资本', '可持续发展', '开发性金融'],
                pdf: 'assets/papers/Flammer_Giroux_Heal_2026_Blended_Finance_JFE.pdf'
            },
            {
                title: "Asymmetric thin markets",
                authors: "Fardeau, V.",
                year: 2026, volume: '183', issue: '9', pages: '104319',
                cited: 0,
                tags: ['薄市场', '风险分担', '需求曲线', '价格冲击'],
                pdf: 'assets/papers/Fardeau_2026_Asymmetric_Thin_Markets_JFE.pdf'
            },
            {
                title: "Trade credit and relationships",
                authors: "Benguria, F., Garcia-Marin, A., & Schmidt-Eisenlohr, T.",
                year: 2026, volume: '183', issue: '9', pages: '104320',
                cited: 0,
                tags: ['贸易信贷', '长期贸易关系', '合约执行', '国际贸易'],
                pdf: 'assets/papers/Benguria_GarciaMarin_SchmidtEisenlohr_2026_Trade_Credit_Relationships_JFE.pdf'
            },
            {
                title: "Changing the board game: Horizontal spillovers of gender quotas",
                authors: "Guiso, L., Schivardi, F., & Zaccaria, L.",
                year: 2026, volume: '183', issue: '9', pages: '104326',
                cited: 0,
                tags: ['董事会性别配额', '连锁董事', '溢出效应', '公司治理'],
                pdf: 'assets/papers/Guiso_Schivardi_Zaccaria_2026_Gender_Quotas_Spillovers_JFE.pdf'
            },
            {
                title: "Forecast bias across horizons: Inflation expectations and the Treasury yields",
                authors: "Pang, H.",
                year: 2026, volume: '183', issue: '9', pages: '104327',
                cited: 0,
                tags: ['预测偏差', '通胀预期', '国债收益率', '调查预测'],
                pdf: 'assets/papers/Pang_2026_Forecast_Bias_Inflation_JFE.pdf'
            },
            {
                title: "Gambling away stability: Sports betting’s impact on vulnerable households",
                authors: "Baker, S. R., Balthrop, J., Johnson, M. J., et al.",
                year: 2026, volume: '183', issue: '9', pages: '104330',
                cited: 0,
                tags: ['体育博彩', '家庭储蓄', '债务管理', '脆弱家庭'],
                pdf: 'assets/papers/Baker_Balthrop_Johnson_etal_2026_Sports_Betting_Households_JFE.pdf'
            },
            {
                title: "Aggregate corporate savings, economic uncertainty, and future stock returns",
                authors: "Lyu, Y.",
                year: 2026, volume: '183', issue: '9', pages: '104329',
                cited: 0,
                tags: ['企业总储蓄', '经济不确定性', '股票收益预测', '预防性储蓄'],
                pdf: 'assets/papers/Lyu_2026_Aggregate_Corporate_Savings_JFE.pdf'
            },
            {
                title: "Monetary transmission and portfolio rebalancing: A cross-sectional approach",
                authors: "Lu, X., & Wu, L.",
                year: 2026, volume: '183', issue: '9', pages: '104324',
                cited: 0,
                tags: ['货币政策传导', '组合再平衡', '机构持股', 'FOMC公告'],
                pdf: 'assets/papers/Lu_Wu_2026_Monetary_Transmission_Rebalancing_JFE.pdf'
            },
            {
                title: "Board connections, firm profitability, and product market actions",
                authors: "Gopalan, R., Li, R., & Žaldokas, A.",
                year: 2026, volume: '183', issue: '9', pages: '104332',
                cited: 0,
                tags: ['董事会关联', '毛利率', '产品市场行为', '消费品价格'],
                pdf: 'assets/papers/Gopalan_Li_Zaldokas_2026_Board_Connections_Profitability_JFE.pdf'
            },
            {
                title: "Reaching for influence: Do banks use loans to establish political connections?",
                authors: "Kaviani, M., Maleki, H., & Savor, P.",
                year: 2026, volume: '183', issue: '9', pages: '104333',
                cited: 0,
                tags: ['政治关联', '银行贷款', '势均力敌选举', '监管压力'],
                pdf: 'assets/papers/Kaviani_Maleki_Savor_2026_Political_Connections_Loans_JFE.pdf'
            },
            {
                title: "Investor expertise and private investment selection",
                authors: "Miller, S., Yimfor, E., & Zhang, Y.",
                year: 2026, volume: '183', issue: '9', pages: '104331',
                cited: 0,
                tags: ['投资者专业性', '私募投资', '风险投资', '调查实验'],
                pdf: 'assets/papers/Miller_Yimfor_Zhang_2026_Investor_Expertise_Private_JFE.pdf'
            },
            {
                title: "Carbon VIX: Carbon price uncertainty and decarbonization investments",
                authors: "Fuchs, M., Stroebel, J., & Terstegge, J.",
                year: 2026, volume: '183', issue: '9', pages: '104328',
                cited: 0,
                tags: ['碳价不确定性', '碳VIX', '脱碳投资', '期权定价'],
                pdf: 'assets/papers/Fuchs_Stroebel_Terstegge_2026_Carbon_VIX_JFE.pdf'
            },
            {
                title: "Anatomy of a run: The Terra Luna crash",
                authors: "Liu, J., Makarov, I., & Schoar, A.",
                year: 2026, volume: '184', issue: '10', pages: '104359',
                cited: 0,
                tags: ['稳定币挤兑', '区块链', '算法稳定币', '链上数据'],
                pdf: 'assets/papers/Liu_Makarov_Schoar_2026_Anatomy_Of_A_Run_JFE.pdf'
            },
            {
                title: "A New Keynesian model of the term structures of equity and bond returns",
                authors: "Lopez, P., Vazquez-Grande, F., & Lopez-Salido, D.",
                year: 2026, volume: '184', issue: '10', pages: '104351',
                cited: 0,
                tags: ['新凯恩斯模型', '期限结构', '名义价格刚性', '资产定价'],
                pdf: 'assets/papers/Lopez_VazquezGrande_LopezSalido_2026_New_Keynesian_Term_Structure_JFE.pdf'
            },
            {
                title: "Can ChatGPT forecast stock price movements? Return predictability and large language models",
                authors: "Lopez-Lira, A., & Tang, Y.",
                year: 2026, volume: '184', issue: '10', pages: '104335',
                cited: 0,
                tags: ['大语言模型', '收益预测', '新闻情绪', '价格效率'],
                pdf: 'assets/papers/LopezLira_Tang_2026_ChatGPT_Stock_Returns_JFE.pdf'
            },
            {
                title: "Convenience lost",
                authors: "Jiang, Z., Richmond, R. J., & Zhang, T.",
                year: 2026, volume: '184', issue: '10', pages: '104347',
                cited: 0,
                tags: ['便利收益', '国债供给', '财政扩张', '铸币税'],
                pdf: 'assets/papers/Jiang_Richmond_Zhang_2026_Convenience_Lost_JFE.pdf'
            },
            {
                title: "Do proprietary traders provide liquidity?",
                authors: "Bergman, N. K., Kadan, O., Michaely, R., & Moulton, P. C.",
                year: 2026, volume: '184', issue: '10', pages: '104325',
                cited: 0,
                tags: ['自营交易', '流动性提供', '逆向交易', '中介资产负债表'],
                pdf: 'assets/papers/Bergman_Kadan_Michaely_Moulton_2026_Proprietary_Traders_Liquidity_JFE.pdf'
            },
            {
                title: "Institutional investor mandates, securities lending, and short-selling constraints",
                authors: "Sikorskaya, T.",
                year: 2026, volume: '184', issue: '10', pages: '104349',
                cited: 0,
                tags: ['机构投资授权', '证券借贷', '卖空约束', '指数调整'],
                pdf: 'assets/papers/Sikorskaya_2026_Institutional_Mandates_Short_Selling_JFE.pdf'
            },
            {
                title: "Macroprudential regulation and banks’ supply of liquidity services",
                authors: "Schroth, J.",
                year: 2026, volume: '184', issue: '10', pages: '104352',
                cited: 0,
                tags: ['宏观审慎监管', '流动性服务', '安全资产', '存款供给'],
                pdf: 'assets/papers/Schroth_2026_Macroprudential_Regulation_Liquidity_JFE.pdf'
            },
            {
                title: "Private equity for pension plans? Evaluating private equity performance from an investor’s perspective",
                authors: "Korteweg, A., Panageas, S., & Systla, A.",
                year: 2026, volume: '184', issue: '10', pages: '104336',
                cited: 0,
                tags: ['私募股权', '养老金计划', '风险调整绩效', '管理人准入'],
                pdf: 'assets/papers/Korteweg_Panageas_Systla_2026_Private_Equity_Pensions_JFE.pdf'
            },
            {
                title: "Segmented Dollar Funding",
                authors: "Kloks, P., Mattille, E., & Ranaldo, A.",
                year: 2026, volume: '184', issue: '10', pages: '104348',
                cited: 0,
                tags: ['美元融资分割', '抛补利率平价', '外汇掉期', '中介约束'],
                pdf: 'assets/papers/Kloks_Mattille_Ranaldo_2026_Segmented_Dollar_Funding_JFE.pdf'
            },
            {
                title: "Short versus long-run demand elasticities in asset pricing",
                authors: "van der Beck, P.",
                year: 2026, volume: '184', issue: '10', pages: '104337',
                cited: 0,
                tags: ['需求弹性', '资产定价', '长短期差异', '价格冲击'],
                pdf: 'assets/papers/vanderBeck_2026_Demand_Elasticities_Asset_Pricing_JFE.pdf'
            },
            {
                title: "Strategic communication among banks",
                authors: "Bittner, C., Fecht, F., Pala, M., & Saidi, F.",
                year: 2026, volume: '184', issue: '10', pages: '104338',
                cited: 0,
                tags: ['银行网络', '信息传递', '并购顾问', '监管数据'],
                pdf: 'assets/papers/Bittner_Fecht_Pala_Saidi_2026_Strategic_Communication_Banks_JFE.pdf'
            },
            {
                title: "Tax loss carryforwards and firms’ risk",
                authors: "Favilukis, J., Giammarino, R., Pizarro, J., & Simutin, M.",
                year: 2026, volume: '184', issue: '10', pages: '104356',
                cited: 0,
                tags: ['税收亏损结转', '股权风险', '企业波动率', '校准模型'],
                pdf: 'assets/papers/Favilukis_Giammarino_Pizarro_Simutin_2026_Tax_Loss_Carryforwards_JFE.pdf'
            },
            {
                title: "The passthrough of treasury supply to bank deposit funding",
                authors: "Li, W., Ma, Y., & Zhao, Y.",
                year: 2026, volume: '184', issue: '10', pages: '104334',
                cited: 0,
                tags: ['国债供给传导', '银行存款', '银行市场势力', '银行放贷'],
                pdf: 'assets/papers/Li_Ma_Zhao_2026_Treasury_Supply_Bank_Deposits_JFE.pdf'
            },
            {
                title: "AI and perception biases in investments: An experimental study",
                authors: "Fedyk, A., Kakhbod, A., Li, P., & Malmendier, U.",
                year: 2026, volume: '185', issue: '11', pages: '104350',
                cited: 0,
                tags: ['人工智能投顾', '感知偏差', '实验研究', '代表性不足投资者'],
                pdf: 'assets/papers/Fedyk_Kakhbod_Li_Malmendier_2026_AI_Perception_Biases_JFE.pdf'
            },
            {
                title: "Bankruptcy lawyers and credit recovery",
                authors: "Lee, B. J.",
                year: 2026, volume: '185', issue: '11', pages: '104380',
                cited: 0,
                tags: ['破产律师', '家庭信用', '广告效应', '破产申请'],
                pdf: 'assets/papers/Lee_2026_Bankruptcy_Lawyers_Credit_Recovery_JFE.pdf'
            },
            {
                title: "Charitable capital allocation: Evidence from private foundations",
                authors: "Lu, Z., & Malliaris, S.",
                year: 2026, volume: '185', issue: '11', pages: '104377',
                cited: 0,
                tags: ['慈善资本配置', '私人基金会', '受助方需求', '捐赠决策'],
                pdf: 'assets/papers/Lu_Malliaris_2026_Charitable_Capital_Allocation_JFE.pdf'
            },
            {
                title: "Chronologically consistent large language models",
                authors: "He, S., Lv, L., Manela, A., & Wu, J.",
                year: 2026, volume: '185', issue: '11', pages: '104374',
                cited: 0,
                tags: ['时序一致语言模型', '前视偏差', '训练数据泄漏', '文本分析'],
                pdf: 'assets/papers/He_Lv_Manela_Wu_2026_Chronologically_Consistent_LLM_JFE.pdf'
            },
            {
                title: "Climate regulatory risks and corporate bonds",
                authors: "Seltzer, L., Starks, L. T., & Zhu, Q.",
                year: 2026, volume: '185', issue: '11', pages: '104363',
                cited: 0,
                tags: ['气候监管风险', '公司债', '信用评级', '信用利差'],
                pdf: 'assets/papers/Seltzer_Starks_Zhu_2026_Climate_Regulatory_Risks_JFE.pdf'
            },
            {
                title: "Debt and assets",
                authors: "Benmelech, E., Kumar, N., & Rajan, R.",
                year: 2026, volume: '185', issue: '11', pages: '104375',
                cited: 0,
                tags: ['资产抵押', '无担保债务', '金融加速器', '企业融资'],
                pdf: 'assets/papers/Benmelech_Kumar_Rajan_2026_Debt_And_Assets_JFE.pdf'
            },
            {
                title: "Disagreement of disagreement",
                authors: "Goulding, C. L., Harvey, C. R., & Kurtović, H.",
                year: 2026, volume: '185', issue: '11', pages: '104379',
                cited: 0,
                tags: ['投资者分歧', '资产定价', '过度定价', '截面收益预测'],
                pdf: 'assets/papers/Goulding_Harvey_Kurtovic_2026_Disagreement_Of_Disagreement_JFE.pdf'
            },
            {
                title: "Discounting timing strategies",
                authors: "Laarits, T.",
                year: 2026, volume: '185', issue: '11', pages: '104364',
                cited: 0,
                tags: ['择时策略', '投资期限', '多因子超额收益', '长期收益'],
                pdf: 'assets/papers/Laarits_2026_Discounting_Timing_Strategies_JFE.pdf'
            },
            {
                title: "Do rights offerings reduce bargaining complexity in Chapter 11?",
                authors: "Seth, G.",
                year: 2026, volume: '185', issue: '11', pages: '104360',
                cited: 0,
                tags: ['配股发行', '破产重整', '议价摩擦', '对冲基金'],
                pdf: 'assets/papers/Seth_2026_Rights_Offerings_Chapter_11_JFE.pdf'
            },
            {
                title: "Great Recession babies: How are startups shaped by macro conditions at birth?",
                authors: "Bias, D., & Ljungqvist, A.",
                year: 2026, volume: '185', issue: '11', pages: '104354',
                cited: 0,
                tags: ['初创企业', '大衰退', '宏观印记效应', '企业生存与成长'],
                pdf: 'assets/papers/Bias_Ljungqvist_2026_Great_Recession_Babies_JFE.pdf'
            },
            {
                title: "Heterogeneous beliefs, asset prices, and business cycles",
                authors: "Bigio, S., Silva, D., & Zilberman, E.",
                year: 2026, volume: '185', issue: '11', pages: '104382',
                cited: 0,
                tags: ['异质信念', '资产价格', '经济周期', '经营杠杆'],
                pdf: 'assets/papers/Bigio_Silva_Zilberman_2026_Heterogeneous_Beliefs_Business_Cycles_JFE.pdf'
            },
            {
                title: "Machine-learning about ESG preferences: Evidence from fund flows",
                authors: "Aragon, G. O., & Chen, S.",
                year: 2026, volume: '185', issue: '11', pages: '104361',
                cited: 0,
                tags: ['环境社会治理偏好', '基金资金流', '机器学习', '显示性偏好'],
                pdf: 'assets/papers/Aragon_Chen_2026_ESG_Preferences_Fund_Flows_JFE.pdf'
            },
            {
                title: "Related exposures to distressed borrowers and bank lending",
                authors: "Agarwal, S., Correa, R., Morais, B., et al.",
                year: 2026, volume: '185', issue: '11', pages: '104376',
                cited: 0,
                tags: ['关联风险暴露', '困境借款人', '银行放贷', '信贷登记数据'],
                pdf: 'assets/papers/Agarwal_Correa_Morais_etal_2026_Related_Exposures_Bank_Lending_JFE.pdf'
            },
            {
                title: "Removing the fine print: Disclosure, standardized products, and consumer outcomes",
                authors: "Kulkarni, S., Truffa, S., & Iberti, G.",
                year: 2026, volume: '185', issue: '11', pages: '104353',
                cited: 0,
                tags: ['隐性费用', '信息披露', '产品标准化', '消费者违约'],
                pdf: 'assets/papers/Kulkarni_Truffa_Iberti_2026_Removing_Fine_Print_JFE.pdf'
            },
            {
                title: "Signaling with debt currency choice",
                authors: "Eren, E., Malamud, S., & Zhou, H.",
                year: 2026, volume: '185', issue: '11', pages: '104355',
                cited: 0,
                tags: ['债务币种选择', '信号传递', '逆向选择', '汇率风险'],
                pdf: 'assets/papers/Eren_Malamud_Zhou_2026_Signaling_Debt_Currency_JFE.pdf'
            },
            {
                title: "Sustainable organizations",
                authors: "Geelen, T., Hajda, J., & Starmans, J.",
                year: 2026, volume: '185', issue: '11', pages: '104357',
                cited: 0,
                tags: ['利益相关者治理', '绿色偏好', '控制权配置', '组织可持续性'],
                pdf: 'assets/papers/Geelen_Hajda_Starmans_2026_Sustainable_Organizations_JFE.pdf'
            },
            {
                title: "The decline of branch banking",
                authors: "Narayanan, R. P., Ratnadiwakara, D., & Strahan, P. E.",
                year: 2026, volume: '185', issue: '11', pages: '104383',
                cited: 0,
                tags: ['网点银行', '分支机构撤并', '存款利率敏感', '数字化采纳'],
                pdf: 'assets/papers/Narayanan_Ratnadiwakara_Strahan_2026_Decline_Branch_Banking_JFE.pdf'
            },
            {
                title: "The value of trademarks",
                authors: "Desai, P., Gavrilova, E., Silva, R. C., & Soares, M.",
                year: 2026, volume: '185', issue: '11', pages: '104358',
                cited: 0,
                tags: ['商标价值', '无形资产', '股票市场反应', '产品发布'],
                pdf: 'assets/papers/Desai_Gavrilova_Silva_Soares_2026_Value_Of_Trademarks_JFE.pdf'
            },
            {
                title: "True liquidity and fundamental prices: U.S. tick size pilot",
                authors: "Allena, R., & Chordia, T.",
                year: 2026, volume: '185', issue: '11', pages: '104362',
                cited: 0,
                tags: ['真实流动性', '最小报价单位', '做市商利润', '价格取整效应'],
                pdf: 'assets/papers/Allena_Chordia_2026_True_Liquidity_Tick_Size_JFE.pdf'
            },
            {
                title: "What can macro-active bond funds tell us about monetary policy change?",
                authors: "Hong, C. Y., Pan, J., & Tian, S.",
                year: 2026, volume: '185', issue: '11', pages: '104378',
                cited: 0,
                tags: ['宏观主动债券基金', '货币政策', '联邦公开市场委员会', '久期调整'],
                pdf: 'assets/papers/Hong_Pan_Tian_2026_Macro_Active_Bond_Funds_JFE.pdf'
            },
            {
                title: "Do long-term yields help to estimate short-term risk premia?",
                authors: "Berardi, A., Brown, R., & Schaefer, S. M.",
                year: 2026, volume: '186', issue: '12', pages: '104386',
                cited: 0,
                tags: ['仿射期限结构模型', '风险溢价估计', '长端收益率', '短期利率预期'],
                pdf: 'assets/papers/Berardi_Brown_Schaefer_2026_Long_Term_Yields_Risk_Premia_JFE.pdf'
            },
            {
                title: "Political Voice and (Mortgage) Market Participation: Evidence from the dilution of Voting Rights Act",
                authors: "Park, S., Sarkar, A., & Vats, N.",
                year: 2026, volume: '186', issue: '12', pages: '104387',
                cited: 0,
                tags: ['政治话语权', '抵押贷款申请', '投票权法案', '住房购买'],
                pdf: 'assets/papers/Park_Sarkar_Vats_2026_Political_Voice_Mortgage_JFE.pdf'
            },
        ]
    },

    /* ---------------- RFS ---------------- */
    rfs: {
        abbr: 'RFS',
        nameEn: 'Review of Financial Studies',
        nameCn: '《金融研究评论》',
        meta: 'Society for Financial Studies · Est. 1988',
        desc: '金融学三大顶刊中最年轻的一本，由金融研究学会主办。以理论创新与' +
              '严谨实证并重，在行为金融、市场微观结构、国际金融、金融计量等' +
              '方向持续产出高影响力成果。',
        papers: [
            {
                title: 'Scale or Yield? A Present-Value Identity',
                authors: 'Cho, T., Kremens, L., Lee, D., & Polk, C.',
                year: 2024, volume: '37', issue: '3', pages: '950–988',
                cited: 0,
                tags: ['现值恒等式', '股息率', '收益率分解'],
                pdf: 'assets/papers/Cho_Kremens_Lee_Polk_2024_Scale_or_Yield_RFS.pdf'
            },
            {
                title: 'Factor Momentum',
                authors: 'Arnott, R. D., Kalesnik, V., & Linnainmaa, J. T.',
                year: 2023, volume: '36', issue: '8', pages: '3034–3070',
                cited: 0,
                tags: ['因子动量', '横截面动量', '行业动量'],
                pdf: 'assets/papers/Arnott_Kalesnik_Linnainmaa_2023_Factor_Momentum_RFS.pdf'
            },
            {
                title: 'Man vs. Machine Learning: The Term Structure of Earnings Expectations and Conditional Biases',
                authors: 'van Binsbergen, J. H., Han, X., & Lopez-Lira, A.',
                year: 2023, volume: '36', issue: '6', pages: '2361–2396',
                cited: 0,
                tags: ['机器学习', '盈利预期', '分析师偏差'],
                pdf: 'assets/papers/vanBinsbergen_Han_LopezLira_2023_Man_versus_Machine_Learning_RFS.pdf'
            },
            {
                title: 'Comomentum: Inferring Arbitrage Activity from Return Correlations',
                authors: 'Lou, D., & Polk, C.',
                year: 2022, volume: '35', issue: '7', pages: '3272–3302',
                cited: 0,
                tags: ['套利活动', '动量', '拥挤交易'],
                pdf: 'assets/papers/Lou_Polk_2022_Comomentum_RFS.pdf'
            },
            {
                title: 'A Flow-Based Explanation for Return Predictability',
                authors: 'Lou, D.',
                year: 2012, volume: '25', issue: '12', pages: '3457–3489',
                cited: 0,
                tags: ['资金流', '价格压力', '收益可预测性'],
                pdf: 'assets/papers/Lou_2012_Flow_Based_Explanation_Return_Predictability_RFS.pdf'
            },
            {
                title: "Falling Behind: Has Rising Inequality Fueled the American Debt Boom?",
                authors: "Drechsel-Grau, M., & Greimel, F.",
                year: 2026, volume: '39', issue: '2', pages: '459–517',
                cited: 0,
                tags: ['收入不平等', '住房市场', '家庭债务', '社会比较'],
                pdf: 'assets/papers/Drechsel_Grau_Greimel_2026_Falling_Behind_Inequality_Debt_RFS.pdf'
            },
            {
                title: "Option Auctions",
                authors: "Hendershott, T., Khan, S. A., & Riordan, R.",
                year: 2026, volume: '39', issue: '3', pages: '783–834',
                cited: 0,
                tags: ['期权市场', '订单流付款', '价格改善', '市场结构'],
                pdf: 'assets/papers/Hendershott_Khan_Riordan_2026_Option_Auctions_RFS.pdf'
            },
            {
                title: "Getting to the Core: Inflation Risks Within and Across Asset Classes",
                authors: "Fang, X., Liu, Y., & Roussanov, N.",
                year: 2026, volume: '39', issue: '3', pages: '702–743',
                cited: 0,
                tags: ['通货膨胀风险', '资产对冲', '风险溢价', '资产定价'],
                pdf: 'assets/papers/Fang_Liu_Roussanov_2026_Core_Inflation_Risks_RFS.pdf'
            },
            {
                title: "The Impact of Bank Consolidation on Credit Supply and Performance",
                authors: "Mayordomo, S., Pavanini, N., & Tarantino, E.",
                year: 2026, volume: '39', issue: '4', pages: '1077–1115',
                cited: 0,
                tags: ['银行并购', '信贷供给', '贷款筛选', '利率'],
                pdf: 'assets/papers/Mayordomo_Pavanini_Tarantino_2026_Bank_Consolidation_Credit_RFS.pdf'
            },
            {
                title: "Cross-Selling in Bank-Household Relationships: Mechanisms and Implications for Pricing",
                authors: "Basten, C., & Juelsrud, R.",
                year: 2026, volume: '39', issue: '6', pages: '1751–1784',
                cited: 0,
                tags: ['银行交叉销售', '存款黏性', '贷款定价', '家庭金融'],
                pdf: 'assets/papers/Basten_Juelsrud_2026_Cross_Selling_Bank_Household_RFS.pdf'
            },
            {
                title: "The Gender Gap in Household Bargaining Power: A Revealed-Preference Approach",
                authors: "Gu, R., Peng, C., & Zhang, W.",
                year: 2026, volume: '39', issue: '6', pages: '1611–1653',
                cited: 0,
                tags: ['家庭议价权', '性别差异', '风险偏好', '投资决策'],
                pdf: 'assets/papers/Gu_Peng_Zhang_2026_Gender_Gap_Bargaining_Power_RFS.pdf'
            },
            {
                title: "The Coholding Puzzle: New Evidence from Transaction-Level Data",
                authors: "Gathergood, J., & Olafsson, A.",
                year: 2026, volume: '39', issue: '6', pages: '1877–1908',
                cited: 0,
                tags: ['家庭金融', '心理账户', '债务与储蓄', '消费行为'],
                pdf: 'assets/papers/Gathergood_Olafsson_2026_Coholding_Puzzle_RFS.pdf'
            },
            {
                title: "Gender Stereotypes and Entrepreneur Financing",
                authors: "Hebert, C.",
                year: 2026, volume: '39', issue: '7', pages: '1970–2017',
                cited: 0,
                tags: ['性别歧视', '创业融资', '股权融资', '风险投资'],
                pdf: 'assets/papers/Hebert_2026_Gender_Stereotypes_Entrepreneur_Financing_RFS.pdf'
            },
            {
                title: "The Broader Role of Venture Capital Due Diligence",
                authors: "González-Uribe, J., Klingler-Vidra, R., Wang, S., & Yin, X.",
                year: 2026, volume: '39', issue: '7', pages: '2018–2063',
                cited: 0,
                tags: ['风险投资', '尽职调查', '创业企业', '数字能力'],
                pdf: 'assets/papers/GonzalezUribe_KlinglerVidra_etal_2026_Venture_Capital_Due_Diligence_RFS.pdf'
            },
            {
                title: "Collateral Effects: The Role of FinTech in Small Business Lending",
                authors: "Beaumont, P., Tang, H., & Vansteenberghe, E.",
                year: 2026, volume: '39', issue: '7', pages: '2064–2114',
                cited: 0,
                tags: ['金融科技', '小企业贷款', '抵押品', '银行信贷'],
                pdf: 'assets/papers/Beaumont_Tang_Vansteenberghe_2026_FinTech_Small_Business_Lending_RFS.pdf'
            },
            {
                title: "Excess Commitment in R&D",
                authors: "Guenzel, M., & Liu, T.",
                year: 2026, volume: '39', issue: '7', pages: '2179–2221',
                cited: 0,
                tags: ['研发投资', '承诺升级', '临床试验', '创新'],
                pdf: 'assets/papers/Guenzel_Liu_2026_Excess_Commitment_Research_Development_RFS.pdf'
            },
            {
                title: "The Structure of Leveraged Buyouts and the Free-Rider Problem",
                authors: "Burkart, M., Lee, S., & Petri, H.",
                year: 2026, volume: '39', issue: '7', pages: '2222–2260',
                cited: 0,
                tags: ['杠杆收购', '搭便车问题', '收购溢价', '资本结构'],
                pdf: 'assets/papers/Burkart_Lee_Petri_2026_Leveraged_Buyouts_Free_Rider_RFS.pdf'
            },
            {
                title: "The Intangibles Song in Takeover Announcements: Good Tempo, Hollow Tune",
                authors: "Filipović, Z. M., & Wagner, A. F.",
                year: 2026, volume: '39', issue: '7', pages: '2261–2315',
                cited: 0,
                tags: ['无形资产', '并购公告', '公告收益', '文本分析'],
                pdf: 'assets/papers/Filipovic_Wagner_2026_Intangibles_Takeover_Announcements_RFS.pdf'
            },
            {
                title: "The Impact of Carcinogenic Risk Exposure on Housing Values: Estimates from Chemical Reclassifications",
                authors: "van Binsbergen, J., Cocco, J. F., Grotteria, M., & Naaraayanan, S. L.",
                year: 2026, volume: '39', issue: '8', pages: '2517–2548',
                cited: 0,
                tags: ['癌症风险', '房价', '信息披露', '显著性'],
                pdf: 'assets/papers/vanBinsbergen_Cocco_etal_2026_Carcinogenic_Risk_Housing_Values_RFS.pdf'
            },
            {
                title: "Green Investing and Political Behavior",
                authors: "Heeb, F., Kölbel, J. F., Ramelli, S., & Vasileva, A.",
                year: 2026, volume: '39', issue: '9', pages: '2769–2820',
                cited: 0,
                tags: ['绿色投资', '政治行为', '挤出效应', '气候政策'],
                pdf: 'assets/papers/Heeb_Kolbel_etal_2026_Green_Investing_Political_Behavior_RFS.pdf'
            },
            {
                title: "ESG Shocks in Global Supply Chains",
                authors: "Bisetti, E., She, G., & Žaldokas, A.",
                year: 2026, volume: '39', issue: '9', pages: '2821–2857',
                cited: 0,
                tags: ['ESG冲击', '全球供应链', '进口贸易', '投资者压力'],
                pdf: 'assets/papers/Bisetti_She_Zaldokas_2026_ESG_Shocks_Supply_Chains_RFS.pdf'
            },
            {
                title: "Smokestacks and the Swamp",
                authors: "Bisetti, E., Lewellen, S., Sarkar, A., & Zhao, X.",
                year: 2026, volume: '39', issue: '9', pages: '2858–2900',
                cited: 0,
                tags: ['政治偏好', '工业污染', '污染转移', '企业成本'],
                pdf: 'assets/papers/Bisetti_Lewellen_etal_2026_Smokestacks_Swamp_RFS.pdf'
            },
            {
                title: "Machine Learning and the Implementable Efficient Frontier",
                authors: "Jensen, T. I., Kelly, B., Malamud, S., & Pedersen, L. H.",
                year: 2026, volume: '39', issue: '10', pages: '3035–3078',
                cited: 0,
                tags: ['机器学习', '有效前沿', '交易成本', '投资组合'],
                pdf: 'assets/papers/Jensen_Kelly_etal_2026_Machine_Learning_Efficient_Frontier_RFS.pdf'
            },
            {
                title: "Is Fraud Contagious? Social Connections and the Looting of COVID Relief Programs",
                authors: "Griffin, J. M., Kruger, S., & Mahajan, P.",
                year: 2026, volume: '39', issue: '11', pages: '3498–3544',
                cited: 0,
                tags: ['欺诈传染', '社交网络', '新冠疫情救济', '金融科技贷款'],
                pdf: 'assets/papers/Griffin_Kruger_Mahajan_2026_Fraud_Contagious_COVID_Relief_RFS.pdf'
            },
        ]
    }
};

// ===============================
// 20. 科学研究 · 交互逻辑
// ===============================

let currentJournalKey = null;

/* ---------- 工具：转义 ---------- */
function escHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, m => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[m]));
}

/* ---------- 渲染期刊列表 ---------- */
function renderJournal(key) {
    const j = JOURNALS[key];
    if (!j) return;
    currentJournalKey = key;

    // 头部
    document.getElementById('jdAbbr').textContent    = j.abbr;
    document.getElementById('jdName').textContent    = j.nameEn;
    document.getElementById('jdNameCn').textContent  = j.nameCn;
    document.getElementById('jdMeta').textContent    = j.meta;
    document.getElementById('jdDesc').textContent    = j.desc;

    // 排序（按引用次数降序）
    const papers = j.papers.slice().sort((a, b) => (b.cited || 0) - (a.cited || 0));

    document.getElementById('jdCount').textContent = `共 ${papers.length} 篇文献`;

    // 列表
    const listEl = document.getElementById('scholarList');
    listEl.innerHTML = papers.map((p, idx) => {
        const srcParts = [];
        if (p.year)   srcParts.push(escHtml(p.year));
        if (p.volume) srcParts.push(`Vol. ${escHtml(p.volume)}`);
        if (p.issue)  srcParts.push(`No. ${escHtml(p.issue)}`);
        if (p.pages)  srcParts.push(`pp. ${escHtml(p.pages)}`);

        // ★ source 字段：论文实际出处（多数是工作论文/其他期刊，非三大顶刊，避免误导）
        const srcName = p.source || j.nameEn;
        const srcLine = srcParts.length
            ? `<div class="si-source"><span class="si-journal">${escHtml(srcName)}</span>，${srcParts.join('，')}</div>`
            : `<div class="si-source"><span class="si-journal">${escHtml(srcName)}</span></div>`;

        const tagsHtml = (p.tags && p.tags.length)
            ? `<div class="si-tags">${p.tags.map(t => `<span>${escHtml(t)}</span>`).join('')}</div>`
            : '';

        const hasPdf = !!(p.pdf && p.pdf.length);

        return `
        <div class="scholar-item" data-idx="${idx}">
            <div class="si-main">
                <div class="si-title" data-idx="${idx}">${escHtml(p.title)}</div>
                <div class="si-authors">${escHtml(p.authors)}</div>
                ${srcLine}
                ${tagsHtml}
            </div>
            <div class="si-side">
                <div class="si-cite">
                    <b>${p.cited ? p.cited.toLocaleString('en-US') : '—'}</b>
                    cited by
                </div>
                <div class="si-actions">
                    ${window.ProfileUI ? window.ProfileUI.favoriteBtnHTML('paper', `${key}::${p.title}`, { size: 'sm' }) : ''}
                    ${window.ProfileUI ? window.ProfileUI.noteBtnHTML('paper', `${key}::${p.title}`, { size: 'sm' }) : ''}
                    <button class="si-pdf-btn" data-idx="${idx}" ${hasPdf ? '' : 'disabled style="opacity:.45;cursor:not-allowed;"'}>
                        <svg viewBox="0 0 24 24" width="13" height="13" fill="none"
                            stroke="currentColor" stroke-width="1.8"
                            stroke-linecap="round" stroke-linejoin="round">
                            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
                            <polyline points="14 2 14 8 20 8"></polyline>
                        </svg>
                        <span>${hasPdf ? 'PDF 原文' : '待补充'}</span>
                    </button>
                </div>
            </div>
                    <svg viewBox="0 0 24 24" width="13" height="13" fill="none"
                         stroke="currentColor" stroke-width="1.8"
                         stroke-linecap="round" stroke-linejoin="round">
                        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
                        <polyline points="14 2 14 8 20 8"></polyline>
                    </svg>
                    <span>${hasPdf ? 'PDF 原文' : '待补充'}</span>
                </button>
            </div>
        </div>`;
    }).join('');
    if (window.ProfileUI) window.ProfileUI.bindAll(listEl);

    // 绑定：标题点击 / PDF 按钮点击
    listEl.querySelectorAll('.si-title, .si-pdf-btn').forEach(el => {
        el.addEventListener('click', () => {
            const idx = Number(el.dataset.idx);
            const paper = papers[idx];
            if (!paper || !paper.pdf) {
                showPaperToast('该论文 PDF 待补充');
                return;
            }
            openPdf(paper);
        });
    });
}

/* ---------- 简易 toast ---------- */
let _paperToastTimer = null;
function showPaperToast(msg) {
    let el = document.getElementById('paperToast');
    if (!el) {
        el = document.createElement('div');
        el.id = 'paperToast';
        el.style.cssText = `
            position:fixed; left:50%; top:32px; transform:translateX(-50%) translateY(-12px);
            padding:10px 24px; border-radius:20px;
            background:rgba(129,28,33,.94); color:#fff;
            font-family:"Source Han Serif SC","思源宋体",serif;
            font-size:13.5px; letter-spacing:.5px;
            opacity:0; pointer-events:none;
            transition:.32s; z-index:1200;
            box-shadow:0 10px 30px rgba(129,28,33,.35);`;
        document.body.appendChild(el);
    }
    el.textContent = msg;
    requestAnimationFrame(() => {
        el.style.opacity = '1';
        el.style.transform = 'translateX(-50%) translateY(0)';
    });
    clearTimeout(_paperToastTimer);
    _paperToastTimer = setTimeout(() => {
        el.style.opacity = '0';
        el.style.transform = 'translateX(-50%) translateY(-12px)';
    }, 2200);
}

/* ---------- PDF 模态 ---------- */
async function checkPdfExists(url) {
    try {
        const res = await fetch(encodeURI(url), { method: 'HEAD' });
        if (res.ok) return true;
        // 部分服务器不支持 HEAD，退回 Range GET
        if (res.status === 405) {
            const r2 = await fetch(encodeURI(url), {
                method: 'GET',
                headers: { 'Range': 'bytes=0-0' }
            });
            return r2.ok || r2.status === 206;
        }
        return false;
    } catch {
        return false;
    }
}

async function openPdf(paper) {
    const mask     = document.getElementById('pdfMask');
    const frame    = document.getElementById('pdfFrame');
    const fallback = document.getElementById('pdfFallback');
    const fbText   = document.getElementById('pdfFallbackText');
    const titleEl  = document.getElementById('pdfTitle');
    const openLink = document.getElementById('pdfOpenNew');

    if (!mask || !frame) return;

    const url = encodeURI(paper.pdf);
    // ★ 2026-09-15：每次打开都用带时间戳的新地址 + #page=1，关掉浏览器内置 PDF 阅读器的
    //   "回到上次阅读位置"（同一 URL 会被它记住上次滚动位置）
    const viewUrl = url + (url.includes('?') ? '&' : '?') + '_t=' + Date.now() + '#page=1';


    titleEl.textContent = paper.title;
    openLink.href = url;

    // 先显示 loading 态
    fallback.style.display = 'none';
    frame.style.display = 'block';
    frame.src = 'about:blank';

    mask.classList.add('show');
    document.body.style.overflow = 'hidden';

    const exists = await checkPdfExists(paper.pdf);

    if (exists) {
        frame.src = viewUrl;
    } else {
        frame.style.display = 'none';
        fallback.style.display = 'flex';
        fbText.textContent = '原文 PDF 待补充';
    }
}

function closePdf() {
    const mask  = document.getElementById('pdfMask');
    const frame = document.getElementById('pdfFrame');
    if (!mask || !mask.classList.contains('show')) return;

    mask.classList.remove('show');
    document.body.style.overflow = '';

    // 延迟清空，避免关闭动画中白屏闪烁
    setTimeout(() => {
        if (frame) frame.src = 'about:blank';
    }, 320);
}

/* ---------- 视图切换 ---------- */
function showJournalDetail(key) {
    const ov = document.getElementById('journalOverview');
    const dt = document.getElementById('journalDetail');
    if (!ov || !dt) return;

    renderJournal(key);
    ov.style.display = 'none';
    dt.style.display = 'block';

    // 平滑滚动到板块顶部
    const sec = document.getElementById('paper');
    if (sec) sec.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function showJournalOverview() {
    const ov = document.getElementById('journalOverview');
    const dt = document.getElementById('journalDetail');
    if (!ov || !dt) return;

    dt.style.display = 'none';
    ov.style.display = 'block';

    const sec = document.getElementById('paper');
    if (sec) sec.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

/* ---------- 模块初始化 ---------- */
(function initJournalModule() {
    function run() {
        const svg = document.querySelector('.journal-triangle');
        if (!svg) return;

        // 扇区点击 / 键盘
        svg.querySelectorAll('.jt-sector').forEach(sec => {
            sec.addEventListener('click', () => showJournalDetail(sec.dataset.journal));
            sec.addEventListener('keydown', e => {
                if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    showJournalDetail(sec.dataset.journal);
                }
            });
        });

        // 返回按钮
        const backBtn = document.getElementById('journalBack');
        if (backBtn) backBtn.addEventListener('click', showJournalOverview);

        // PDF 关闭（按钮 / 点遮罩 / Esc）
        const pdfMask  = document.getElementById('pdfMask');
        const pdfClose = document.getElementById('pdfClose');
        if (pdfClose) pdfClose.addEventListener('click', closePdf);
        if (pdfMask) {
            pdfMask.addEventListener('click', e => {
                if (e.target === pdfMask) closePdf();
            });
        }
        document.addEventListener('keydown', e => {
            if (e.key === 'Escape') closePdf();
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', run);
    } else {
        run();
    }
})();
// ---------- 时长工具 ----------
function formatDuration(sec) {
    if (!Number.isFinite(sec) || sec <= 0) return '';
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = Math.floor(sec % 60);
    if (h > 0) {
        return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
    }
    return `${m}:${String(s).padStart(2, '0')}`;
}

// 同一 src 只探测一次（同页面内缓存）
const _durationCache = new Map();

// 探测单个视频的真实时长（只加载元数据，不下载整个文件）
function probeVideoDuration(v) {
    if (!v || !v.src) return Promise.resolve(null);

    // 命中缓存
    if (_durationCache.has(v.src)) {
        const cached = _durationCache.get(v.src);
        if (cached) {
            v.duration = cached;
            updateDurationInDOM(v);
        }
        return Promise.resolve(cached);
    }

    return new Promise(resolve => {
        const el = document.createElement('video');
        el.preload = 'metadata';
        el.muted = true;
        el.src = v.src;

        let finished = false;
        const finish = (dur) => {
            if (finished) return;
            finished = true;

            // 清理，避免内存占用
            try {
                el.removeAttribute('src');
                el.load();
            } catch (_) {}

            if (dur) {
                v.duration = dur;
                _durationCache.set(v.src, dur);
                updateDurationInDOM(v);
            } else {
                // 探测失败：保留 JSON 里的 duration（如果有）或留空
                _durationCache.set(v.src, null);
            }
            resolve(dur);
        };

        el.addEventListener('loadedmetadata', () => {
            finish(formatDuration(el.duration));
        });
        el.addEventListener('error', () => finish(null));

        // 兜底超时（8 秒还没加载出元数据就放弃）
        setTimeout(() => finish(null), 8000);
    });
}

// 探测成功后同步刷新页面上的时长显示
function updateDurationInDOM(v) {
    // 网格封面角标
    const badge = document.querySelector(
        `.study-item[data-id="${v.id}"] .study-duration`
    );
    if (badge) badge.textContent = v.duration || '';

    // 播放页标题下方的统计信息（如果里面有写时长）
    const statsEl = document.getElementById('spStats');
    if (statsEl && statsEl.dataset.videoId === String(v.id)) {
        // 假设 spStats 里包含了时长，可以在这里重绘
        // 目前的实现里 spStats 只有 views + date，不用改；预留
    }
}
// ===============================
// 21. 学习资料 · 视频清单加载（外置 JSON 版）
// ===============================
// 约定：
//   清单 → data/videos.json
//   视频 → assets/videos/01.mp4 ~ NN.mp4
//   封面 → assets/videos/01-cover.jpg（可选，自动探测 .jpg/.png/.jpeg/.webp）
//
// 加新视频只需：
//   ① 丢视频进 assets/videos/，命名为下一个编号
//   ② 在 data/videos.json 的 videos 数组末尾追加一条
// ===============================
const VIDEO_MANIFEST_URL = 'data/videos.json';
const LOCAL_VIDEO_DIR    = 'assets/videos/';
const LOCAL_VIDEO_EXT    = '.mp4';
const LOCAL_COVER_EXTS   = ['.jpg', '.png', '.jpeg', '.webp'];

let VIDEO_DATA   = [];    // 由 loadVideoManifest 填充
let CAROUSEL_IDS = [];    // 轮播推荐的视频 id

// 清单加载失败时的兜底（假设目录里有 N 个视频，信息用占位）
const FALLBACK_VIDEO_COUNT = 23;

function buildFallbackData() {
    return Array.from({ length: FALLBACK_VIDEO_COUNT }, (_, i) => {
        const id = i + 1;
        const no = String(id).padStart(2, '0');
        return {
            id,
            title: `视频 ${no}`,
            author: '待补充',
            tags: [],
            duration: '',
            views: '',
            date: '',
            desc: '（该视频信息待补充，请检查 data/videos.json 是否可正常访问）',
            src: `${LOCAL_VIDEO_DIR}${no}${LOCAL_VIDEO_EXT}`,
            cover: '',
            _no: no
        };
    });
}

async function loadVideoManifest() {
    try {
        const res = await fetch(VIDEO_MANIFEST_URL, { cache: 'no-cache' });
        if (!res.ok) throw new Error('HTTP ' + res.status);
        const manifest = await res.json();

        const list = Array.isArray(manifest) ? manifest : (manifest.videos || []);
        if (!list.length) throw new Error('videos 数组为空');

        VIDEO_DATA = list.map((raw, idx) => {
            const id = Number.isFinite(raw.id) ? raw.id : (idx + 1);
            const no = String(id).padStart(2, '0');
            return {
                id,
                title:    raw.title    || `视频 ${no}`,
                author:   raw.author   || '未署名',
                tags:     Array.isArray(raw.tags) ? raw.tags : [],
                duration: raw.duration || '',
                views:    raw.views    || '',
                date:     raw.date     || '',
                desc:     raw.desc     || '',
                src:      raw.src || `${LOCAL_VIDEO_DIR}${no}${LOCAL_VIDEO_EXT}`,
                cover:    raw.cover || '',
                _no:      no
            };
        });

        if (Array.isArray(manifest.carousel) && manifest.carousel.length) {
            CAROUSEL_IDS = manifest.carousel;
        } else {
            CAROUSEL_IDS = VIDEO_DATA.slice(0, 5).map(v => v.id);
        }

        VIDEO_DATA.forEach(probeCover);
        console.log(`✅ 学习资料：已加载 ${VIDEO_DATA.length} 个视频`);
        return true;

    } catch (e) {
        console.warn('[学习资料] 清单加载失败，使用兜底数据：', e.message);
        VIDEO_DATA = buildFallbackData();
        CAROUSEL_IDS = VIDEO_DATA.slice(0, 5).map(v => v.id);
        VIDEO_DATA.forEach(probeCover);
        return false;
    }
}

// 探测本地封面
function probeCover(v) {
    if (v.cover) return;
    tryCover(`${LOCAL_VIDEO_DIR}${v._no}-cover`, 0, v);
}
function tryCover(base, idx, v) {
    if (idx >= LOCAL_COVER_EXTS.length) {
        v.cover = `https://picsum.photos/seed/sufe-video-${v.id}/640/360`;
        return;
    }
    const url = base + LOCAL_COVER_EXTS[idx];
    const img = new Image();
    img.onload = () => { v.cover = url; refreshVideoCover(v.id); };
    img.onerror = () => tryCover(base, idx + 1, v);
    img.src = url;
}
function refreshVideoCover(id) {
    const v = VIDEO_DATA.find(x => x.id === id);
    if (!v) return;
    const gridImg = document.querySelector(`.study-item[data-id="${id}"] .study-item-cover img`);
    if (gridImg) gridImg.src = v.cover;
    const cIdx = CAROUSEL_IDS.indexOf(id);
    if (cIdx >= 0) {
        const slideImg = document.querySelector(`.carousel-slide:nth-child(${cIdx + 1}) img`);
        if (slideImg) slideImg.src = v.cover;
    }
}

// 依次探测 .jpg → .png → .jpeg → .webp
function tryNextCover(base, idx, videoObj) {
    if (idx >= LOCAL_COVER_EXTS.length) return;   // 全都不存在，保留 picsum 占位
    const probe = new Image();
    probe.onload = () => { videoObj.cover = base + LOCAL_COVER_EXTS[idx]; refreshVideoCover(videoObj.id); };
    probe.onerror = () => tryNextCover(base, idx + 1, videoObj);
    probe.src = base + LOCAL_COVER_EXTS[idx];
}

// 封面异步更新后，同步刷新已渲染的 DOM
function refreshVideoCover(id) {
    const v = VIDEO_DATA.find(x => x.id === id);
    if (!v) return;

    // 网格里的封面
    const gridImg = document.querySelector(`.study-item[data-id="${id}"] .study-item-cover img`);
    if (gridImg) gridImg.src = v.cover;

    // 轮播里的封面
    carouselItems.forEach((item, i) => {
        if (item.id === id) {
            const slideImg = document.querySelector(`.carousel-slide:nth-child(${i + 1}) img`);
            if (slideImg) slideImg.src = v.cover;
        }
    });
}

// ===============================
// 22. 学习资料 · 状态
// ===============================
let studyActiveTags = new Set();
let studySortAsc = true;

// ===============================
// 23. 学习资料 · 筛选与排序
// ===============================
function getFilteredVideos() {
    let list = VIDEO_DATA.slice();
    if (studyActiveTags.size > 0) {
        list = list.filter(v => v.tags.some(t => studyActiveTags.has(t)));
    }
    list.sort((a, b) => studySortAsc ? a.id - b.id : b.id - a.id);
    return list;
}

// ===============================
// 24. 学习资料 · 渲染视频网格
// ===============================
function renderStudyVideos() {
    const grid = document.getElementById('studyGrid');
    const emptyEl = document.getElementById('studyEmpty');
    if (!grid) return;

    // 清除旧视频项（保留轮播）
    grid.querySelectorAll('.study-item').forEach(el => el.remove());

    const list = getFilteredVideos();

    if (list.length === 0) {
        if (emptyEl) emptyEl.style.display = 'block';
        return;
    }
    if (emptyEl) emptyEl.style.display = 'none';

    const frag = document.createDocumentFragment();
    list.forEach(v => {
        const el = document.createElement('div');
        el.className = 'study-item';
        el.dataset.id = v.id;
        el.innerHTML = `
            <div class="study-item-cover">
                <img src="${v.cover}" alt="${v.title}" loading="lazy" draggable="false">
                ${v.duration ? `<span class="study-duration">${v.duration}</span>` : ''}
                <div class="study-item-fav-wrap">
                    ${window.ProfileUI ? window.ProfileUI.favoriteBtnHTML('video', v.id, { size: 'sm' }) : ''}
                </div>
            </div>
            <div class="study-item-title">${v.title}</div>
            <div class="study-item-author">${v.author}</div>
        `;
        el.addEventListener('click', () => openStudyPlayer(v));
        frag.appendChild(el);
    });
    grid.appendChild(frag);
    if (window.ProfileUI) window.ProfileUI.bindAll(grid);
}

// ===============================
// 25. 学习资料 · 自翻页轮播
// ===============================
let carouselTimer = null;
let carouselIdx = 0;
let carouselItems = [];

function initStudyCarousel() {
    const carousel = document.getElementById('studyCarousel');
    const track = document.getElementById('carouselTrack');
    const dotsEl = document.getElementById('carouselDots');
    const titleEl = document.getElementById('carouselTitle');
    const subEl = document.getElementById('carouselSub');
    if (!carousel || !track) return;

    carouselItems = CAROUSEL_IDS
        .map(id => VIDEO_DATA.find(v => v.id === id))
        .filter(Boolean);
    if (!carouselItems.length) carouselItems = VIDEO_DATA.slice(0, 5);
    if (!carouselItems.length) return;

    track.innerHTML = carouselItems.map(v => `
        <div class="carousel-slide">
            <img src="${v.cover}" alt="${v.title}" draggable="false">
        </div>
    `).join('');

    dotsEl.innerHTML = carouselItems.map((_, i) =>
        `<button class="carousel-dot${i === 0 ? ' active' : ''}" data-index="${i}" aria-label="第 ${i + 1} 张"></button>`
    ).join('');

    function goTo(i) {
        carouselIdx = ((i % carouselItems.length) + carouselItems.length) % carouselItems.length;
        track.style.transform = `translateX(-${carouselIdx * 100}%)`;
        titleEl.textContent = carouselItems[carouselIdx].title;
        subEl.textContent = carouselItems[carouselIdx].author;
        dotsEl.querySelectorAll('.carousel-dot').forEach((d, di) =>
            d.classList.toggle('active', di === carouselIdx));
    }

    function startAuto() {
        clearInterval(carouselTimer);
        carouselTimer = setInterval(() => goTo(carouselIdx + 1), 4000);
    }
    function stopAuto() { clearInterval(carouselTimer); }

    // 圆点点击
    dotsEl.addEventListener('click', (e) => {
        const dot = e.target.closest('.carousel-dot');
        if (!dot) return;
        e.stopPropagation();
        goTo(Number(dot.dataset.index));
        startAuto();
    });

    // 悬停暂停
    carousel.addEventListener('mouseenter', stopAuto);
    carousel.addEventListener('mouseleave', startAuto);

    // 点击轮播 → 打开当前视频
    carousel.addEventListener('click', () => openStudyPlayer(carouselItems[carouselIdx]));

    goTo(0);
    startAuto();
}

// ===============================
// 26. 学习资料 · 播放页
// ===============================
function openStudyPlayer(video) {
    const mask = document.getElementById('studyPlayerMask');
    const videoEl = document.getElementById('studyPlayerVideo');
    const placeholder = document.getElementById('spPlaceholder');
    if (!mask || !videoEl) return;

    document.getElementById('spHeadTitle').textContent = video.title;
    document.getElementById('spTitle').textContent = video.title;
    document.getElementById('spAuthor').textContent = video.author;
    document.getElementById('spStats').textContent = `${video.views} 次播放 · ${video.date}`;
    document.getElementById('spTags').innerHTML = video.tags.map(t => `<span>${t}</span>`).join('');
    document.getElementById('spDesc').textContent = video.desc;
        // ★ 收藏 + 笔记操作条
    const spActionsWrap = document.createElement('div');
    spActionsWrap.className = 'sp-actions';
    if (window.ProfileUI) {
        spActionsWrap.innerHTML =
            window.ProfileUI.favoriteBtnHTML('video', video.id,
                { variant: 'text', size: 'sm' }) +
            window.ProfileUI.noteBtnHTML('video', video.id,
                { variant: 'text', size: 'sm' });
        document.getElementById('spTags').after(spActionsWrap);
        window.ProfileUI.bindAll(spActionsWrap);
        // 更新笔记按钮的 dataset.puiTitle（可选，用于弹窗副标题）
        spActionsWrap.querySelectorAll('[data-pui-id]').forEach(b => {
            b.dataset.puiTitle = video.title;
        });
    }
    // 重置倍速
    videoEl.playbackRate = 1;
    document.querySelectorAll('#spSpeed .speed-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.speed === '1');
    });

        // 清理旧的事件监听（防止多次打开时叠加）
    videoEl.onerror = null;
    videoEl.onloadeddata = null;

    if (video.src) {
        videoEl.style.display = '';
        placeholder.style.display = 'none';
        videoEl.poster = video.cover;
        videoEl.src = video.src;

        // ★ 加载失败（404 / 格式不支持）→ 显示占位提示
        videoEl.onerror = () => {
            videoEl.style.display = 'none';
            placeholder.style.display = 'flex';
            // 顺手把占位文案改成更有信息的
            const tipEl = placeholder.querySelector('span');
            if (tipEl) tipEl.textContent = '视频尚未上传 · 请联系管理员';
        };

        // ★ 加载成功 → 确保占位隐藏
        videoEl.onloadeddata = () => {
            videoEl.style.display = '';
            placeholder.style.display = 'none';
        };
    } else {
        videoEl.style.display = 'none';
        placeholder.style.display = 'flex';
        videoEl.removeAttribute('src');
        videoEl.load();
        const tipEl = placeholder.querySelector('span');
        if (tipEl) tipEl.textContent = '视频内容待补充';
    }

    // 滚动区回到顶部
    const info = mask.querySelector('.study-player-info');
    if (info) info.scrollTop = 0;

    mask.classList.add('show');
    document.body.style.overflow = 'hidden';
}

function closeStudyPlayer() {
    const mask = document.getElementById('studyPlayerMask');
    const videoEl = document.getElementById('studyPlayerVideo');
    if (!mask || !mask.classList.contains('show')) return;

    if (videoEl) {
        try { videoEl.pause(); } catch (_) {}
        videoEl.currentTime = 0;
    }
    mask.classList.remove('show');
    document.body.style.overflow = '';
}

// ===============================
// 27. 学习资料 · 模块初始化（异步加载清单版）
// ===============================
(function initStudyModule() {

    // ---------- 事件绑定（和数据无关，先绑上） ----------
    function bindStudyEvents() {

        // ① 标签筛选（可叠加多选）
        const tagsWrap = document.getElementById('studyTags');
        if (tagsWrap) {
            tagsWrap.addEventListener('click', (e) => {
                const btn = e.target.closest('.study-tag');
                if (!btn) return;
                const tag = btn.dataset.tag;
                if (studyActiveTags.has(tag)) {
                    studyActiveTags.delete(tag);
                    btn.classList.remove('active');
                } else {
                    studyActiveTags.add(tag);
                    btn.classList.add('active');
                }
                renderStudyVideos();
            });
        }

        // ② 清空所有标签
        const resetBtn = document.getElementById('studyReset');
        if (resetBtn) {
            resetBtn.addEventListener('click', () => {
                studyActiveTags.clear();
                if (tagsWrap) {
                    tagsWrap.querySelectorAll('.study-tag')
                        .forEach(b => b.classList.remove('active'));
                }
                renderStudyVideos();
            });
        }

        // ③ 正序 / 倒序切换
        document.querySelectorAll('.study-sort-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                document.querySelectorAll('.study-sort-btn')
                    .forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                studySortAsc = btn.dataset.order === 'asc';
                renderStudyVideos();
            });
        });

        // ④ 播放页倍速按钮
        const speedWrap = document.getElementById('spSpeed');
        if (speedWrap) {
            speedWrap.addEventListener('click', (e) => {
                const btn = e.target.closest('.speed-btn');
                if (!btn) return;
                const videoEl = document.getElementById('studyPlayerVideo');
                const speed = parseFloat(btn.dataset.speed);
                if (videoEl) videoEl.playbackRate = speed;
                speedWrap.querySelectorAll('.speed-btn')
                    .forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
            });
        }

        // ⑤ 关闭播放页（按钮 / 点遮罩 / Esc）
        const closeBtn = document.getElementById('studyPlayerClose');
        const mask = document.getElementById('studyPlayerMask');
        if (closeBtn) closeBtn.addEventListener('click', closeStudyPlayer);
        if (mask) {
            mask.addEventListener('click', (e) => {
                if (e.target === mask) closeStudyPlayer();
            });
        }
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') closeStudyPlayer();
        });
    }

    // ---------- 主流程（异步） ----------
    async function run() {
        const grid = document.getElementById('studyGrid');
        if (!grid) return;

        // 1) 绑事件
        bindStudyEvents();

        // 2) 加载清单
        await loadVideoManifest();

        // 3) 先渲染（此时时长可能是 JSON 里的旧值或空）
        initStudyCarousel();
        renderStudyVideos();

        // 4) ★ 异步探测所有视频的真实时长，逐个刷新角标
        //    不 await，让页面先显示出来；时长探测完会自动更新
        probeAllDurations();
    }

    // 探测全部视频时长（串行 + 小间隔，避免瞬间打出太多请求）
    async function probeAllDurations() {
        for (const v of VIDEO_DATA) {
            await probeVideoDuration(v);
            // 每个之间留 30ms，减少并发压力，也让 UI 更新更顺滑
            await new Promise(r => setTimeout(r, 30));
        }
    }
    // ★ 缺失了这一段 ★
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', run);
    } else {
        run();
    }
})();
// ===============================
// 28. 回到顶部按钮
// ===============================
(function initBackTop() {
    function run() {
        const btn = document.getElementById('backTop');
        if (!btn) return;

        // 滚动超过 400px 才显示
        function onScroll() {
            if (window.scrollY > 400) {
                btn.classList.add('show');
            } else {
                btn.classList.remove('show');
            }
        }

        window.addEventListener('scroll', onScroll, { passive: true });
        onScroll();   // 初始状态

        btn.addEventListener('click', () => {
            window.scrollTo({ top: 0, behavior: 'smooth' });
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', run);
    } else {
        run();
    }
})();
// ===============================
// 29. 认证模块联动（★ 新增1）
// ===============================
// 说明：其余板块无需任何改动，auth.js 会自动接管登录页/导航栏/守卫。
// 下面只是让"知识助手"等模块知道当前是否登录，做条件渲染示范。
(function bindAuthIntegration() {
    if (!window.Auth) return;

    window.Auth.onChange(({ user, isLoggedIn }) => {
        // 示例：未登录时禁用悬浮球（知识助手需要图谱联动）
        const fab = document.getElementById('assistantFab');
        if (fab) {
            fab.style.display = isLoggedIn ? '' : 'none';
        }

        // 示例：登录态变化后刷新个人筛选（学习资料板块）
        if (typeof studyActiveTags !== 'undefined') {
            const saved = window.Auth.profile.getFilter('study');
            if (saved && Array.isArray(saved.tags)) {
                studyActiveTags.clear();
                saved.tags.forEach(t => studyActiveTags.add(t));
            }
        }

        console.log('[Auth] 状态变化：', isLoggedIn ? '已登录' : '未登录',
                    user ? `(${user.nickname || user.username})` : '');
    });
})();
// ===============================
// 30. 深色主题（★ 新增，同新版前端）
// ===============================
(function initTheme() {
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    function apply() {
        document.body.classList.toggle('theme-night', mq.matches);
    }
    apply();
    mq.addEventListener('change', apply);
})();
(function initThemeToggle() {
    const btn = document.getElementById('themeToggle');
    const KEY = 'sufe_theme';
    const saved = localStorage.getItem(KEY);

    if (saved === 'night')      document.body.classList.add('theme-night');
    else if (saved === 'day')   document.body.classList.remove('theme-night');
    else if (window.matchMedia('(prefers-color-scheme: dark)').matches)
        document.body.classList.add('theme-night');

    if (!btn) return;
    btn.addEventListener('click', () => {
        const isNight = document.body.classList.toggle('theme-night');
        localStorage.setItem(KEY, isNight ? 'night' : 'day');
    });
})();