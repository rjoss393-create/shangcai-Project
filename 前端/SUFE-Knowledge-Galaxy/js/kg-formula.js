/* =========================================================================
   kg-formula.js —— 知识图谱公式 LaTeX 化渲染（2026-09-25 甲方需求）
   -------------------------------------------------------------------------
   背景：图谱数据（v12 + 七门课程）里的公式节点 content 有三种形态：
   ① 投资学 / ESG / 部分课程本来就是 LaTeX 源码（$$...$$ 或含 \frac 等
     命令）→ 直接透传给 KaTeX，不做任何转换；
   ② v12 / 并购 / 公司金融是纯文本数学式（"V_t = max(停止收益, E[V_{t+1}])"）
     → 按段自动转 LaTeX；
   ③ ★ Python 课程的 "formula" 实际是**代码片段**（"$ python3"、">>> print(...)"、
     "def foo():"…）—— 2026-09-25 新增：识别为代码后用等宽代码块展示，
     绝不做 LaTeX 排版（否则 >>> 与引号会被排坏）。
   数学段内中文串包 \text{}；公式主体用金色（--kg-dt-formula）高亮。

   依赖：js/katex.min.js（本地，勿换 CDN）、css/katex.min.css + css/fonts/。
   降级：KaTeX 缺失或单段转换失败 → 该段退回纯文本，页面永不报错。

   设计要点（改这里前先读）：
   - 三态判定 describe(text, opts) → 'code' | 'math' | 'text'：
     · opts.codeLike === true（由调用方按课程判定，如 Python）→ 直接 'code'，
       因为「Python 代码」与「含中文的数学式」在纯文本层面无法可靠区分
       （代码里有 = + []、公式里也有中文），必须靠课程上下文的强信号；
     · 否则含 \命令 / $...$ → 'math'（raw 透传）；含数学标记或「函数名(」
       → 'math'（自动转换）；仅当有明确代码结构（>>> 提示符、import/def/
       print、.py 文件、行首 # 注释等）才判 'code'；其余 'text'。
   - opts.splitProse === true（由调用方按字段判定）→ 段内再切「中文散文 /
     数学记号」，只有带数学信号的记号块交给 KaTeX：避免长句公式不换行横向
     溢出面板，也避免 NAV / ROE 这类缩写被排成斜体数学变量。
   - 转换顺序有讲究：先保护源数据里已有的 _{...}/^{...}（占位符），再把
     剩余裸 { } 转义成 \{ \}，然后才做会产生新花括号的步骤（√/上下标/
     求和/函数名/frac）；还原保护组之后还要再跑一遍字符级替换（√ Σ 希腊
     算符），否则 e^{σ√Δt} 保护组里的字符漏转。
   - frac 只对「两侧带空格的 /」做，分子/分母用括号深度感知的表达式提取
     （+ − 在括号内不断句），分母可吸收一个后续变量记号（Σ d_i 整体）。
   - \$ 是字面美元记号，分割 $...$ 前先用占位符保住，防止误切。
   - 对外 API：window.KGFormula = { hasMath, describe, strictMath, render(el, text, opts) }。
     · describe(text, opts) —— 宽松三态判定，用于「公式」类型节点（内容本该是公式）。
     · strictMath(text)   —— 强信号判定，用于名词解释 / 案例 / 人物等**本来不
       渲染公式**的字段，避免把 python_work、MAX_CONNECTIONS 当成公式（2026-09-28）。
   ========================================================================= */
(function (global) {
    'use strict';

    /* ---------- 代码特征（仅作「非课程上下文」时的兜底判定） ---------- */
    var CODE_STRUCT_RE = /(^\s*(>>>|\.\.\.|\$)\s*\S)|(\bimport\s+[A-Za-z_])|(\bfrom\s+[A-Za-z_.]+\s+import\b)|(\bdef\s+[A-Za-z_]\w*\s*\()|(\bclass\s+[A-Za-z_]\w*\s*[:(])|(\bprint\s*\()|(\bpip3?\s+install\b)|(\bpython3?\s+[\w-])|(\bconda\s+)|(\.pyc?\b)|(\bcd\s+\S)|(\bmkdir\s+\S)|(^\s*#\s*[\u4e00-\u9fff])/m;

    /* 明确数学符号（不含 = + −，代码里也有；这些符号基本只出现在公式里） */
    var MATH_HARD_RE = /[≈≠≤≥∝×÷·^√Σ∑∫∂∞±]/;

    /* ---------- 希腊字母（Σ 单独处理成 \sum，不在此表） ---------- */
    var GREEK = {
        'α': '\\alpha ', 'β': '\\beta ', 'γ': '\\gamma ', 'δ': '\\delta ',
        'ε': '\\varepsilon ', 'ζ': '\\zeta ', 'η': '\\eta ', 'θ': '\\theta ',
        'κ': '\\kappa ', 'λ': '\\lambda ', 'μ': '\\mu ', 'ν': '\\nu ',
        'ξ': '\\xi ', 'π': '\\pi ', 'ρ': '\\rho ', 'σ': '\\sigma ',
        'τ': '\\tau ', 'φ': '\\varphi ', 'χ': '\\chi ', 'ψ': '\\psi ',
        'ω': '\\omega ', 'Δ': '\\Delta ', 'Θ': '\\Theta ', 'Λ': '\\Lambda ',
        'Ξ': '\\xi ', 'Π': '\\Pi ', 'Φ': '\\Phi ', 'Ψ': '\\Psi ', 'Ω': '\\Omega '
    };

    /* ---------- 算符 / 杂符号 ---------- */
    var OPS = {
        '−': '-', '×': '\\times ', '÷': '\\div ', '·': '\\cdot ',
        '≈': '\\approx ', '≠': '\\neq ', '≤': '\\leq ', '≥': '\\geq ',
        '∝': '\\propto ', '∞': '\\infty ', '→': '\\to ', '±': '\\pm ',
        '′': "'", '‖': '\\| ', '¥': '\\yen ', '½': '\\tfrac{1}{2} '
    };

    /* ---------- Unicode 上标 / 下标字符 ---------- */
    var SUBS = {
        '₀': '0', '₁': '1', '₂': '2', '₃': '3', '₄': '4', '₅': '5',
        '₆': '6', '₇': '7', '₈': '8', '₉': '9', '₊': '+', '₋': '-',
        'ₐ': 'a', 'ₑ': 'e', 'ₒ': 'o', 'ₓ': 'x', 'ₕ': 'h', 'ₖ': 'k',
        'ₗ': 'l', 'ₘ': 'm', 'ₙ': 'n', 'ₚ': 'p', 'ₛ': 's', 'ₜ': 't',
        'ᵢ': 'i', 'ᵣ': 'r', 'ᵤ': 'u', 'ᵥ': 'v'
    };
    var SUPS = {
        '⁰': '0', '¹': '1', '²': '2', '³': '3', '⁴': '4', '⁵': '5',
        '⁶': '6', '⁷': '7', '⁸': '8', '⁹': '9', '⁺': '+', '⁻': '-',
        'ⁿ': 'n', 'ᵗ': 't', 'ⁱ': 'i'
    };
    var SUB_RE = /[₀-₉₊₋ₐₑₒₓₕₖₗₘₙₚₛₜᵢᵣᵤᵥ]+/g;
    var SUP_RE = /[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿᵗⁱ]+/g;

    /* ---------- 数学段判定标记 ----------
       `<` `>` 也算（y>1、g<r、NAV 大于零写成 > 的写法很常见；2026-09-28 补），
       但注意它们只影响「段/块是否当公式」，不会凭空产生公式。 */
    var MARK_RE = /[=≈≠≤≥∝×÷·^_√Σ∑∫∂∞±<>]/;
    var SUPER_RE = /[⁰¹²³⁴⁵⁶⁷⁸⁹⁻ⁿᵗᵢ₀-₉ₖ]/;
    /* 「函数名(」开头（如 π(p)、O(n·N)量级）也算数学段 */
    var FNCALL_RE = /^\s*[A-Za-z\u0391-\u03C9]{1,3}\s*\(/;

    var CJK_CLASS = '\\u4e00-\\u9fff\\u2460-\\u24FF\\u300A\\u300B\\u201C\\u201D';
    var CJK_RUN_RE = new RegExp('[' + CJK_CLASS + '][0-9' + CJK_CLASS + '%]*[' + CJK_CLASS + ']?|[' + CJK_CLASS + ']', 'g');
    /* 含 \命令 的段＝数据里本来就是 LaTeX（投资学 Bodie 系公式），透传不转换 */
    var RAW_TEX_RE = /\\[a-zA-Z]/;
    /* $...$ / $$...$$ 包裹的段也是现成 LaTeX */
    var DOLLAR_RE = /(\$\$[^$]+\$\$|\$[^$]+\$)/;
    var DOLLAR_ESC = '\u0002';   /* \$ 字面美元的占位符 */

    function escHtml(s) {
        return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    /* ---------- 段切分：换行 + $包裹段 + 中文标点 ----------
       seg 标记：raw=数据里已是 LaTeX（透传），math=需转换，其余=纯文本
       opts.splitProse（2026-09-28 新增）：把「中文散文 + 数学记号」混排的一段
         再切成 散文 / 记号 交替块，只有带数学信号的记号块进 KaTeX。给
         「名词解释 / 案例 / 人物 / 历史 / 争论 / 释义」这类**本不该整段当公式**
         的字段用，原因有二：
           ① KaTeX 的 inline 公式内部不换行 —— 整段塞进去，长句会横向溢出面板；
           ② NAV / ROE / HFT / GDP 这类纯拉丁缩写会被排成斜体数学变量。
         公式类节点（detail_type === 'formula'）不加这个开关，维持原行为。 */
    function splitSegments(text, opts) {
        var out = [];
        var proseSplit = !!(opts && opts.splitProse);
        String(text || '').split('\n').forEach(function (line, li) {
            if (li > 0) out.push({ text: '\n', math: false, br: true });
            /* \$ 是字面美元，先占位，避免 $...$ 分割误切 */
            line = line.replace(/\\\$/g, DOLLAR_ESC);
            /* 先抽出 $...$ / $$...$$ 现成公式 */
            line.split(DOLLAR_RE).forEach(function (chunk) {
                if (!chunk) return;
                if (/^\$\$[^$]+\$\$$/.test(chunk) || /^\$[^$]+\$$/.test(chunk)) {
                    out.push({ text: chunk, math: true, raw: true });
                    return;
                }
                chunk.split(/([，。；：、！？])/).forEach(function (p) {
                    if (!p) return;
                    if (RAW_TEX_RE.test(p)) out.push({ text: p, math: true, raw: true });
                    else if (proseSplit) pushProseSplit(out, p);
                    else out.push({ text: p, math: isMath(p) });
                });
            });
        });
        return out;
    }

    /* 中文（含全角标点）连段 vs 其余：其余段里只有 isMath 为真才当公式 */
    var CJK_ONLY_RE = new RegExp('^[' + CJK_CLASS + '\\u3000-\\u303F\\uFF00-\\uFF65]+$');
    var PROSE_SPLIT_RE = new RegExp('([' + CJK_CLASS + '\\u3000-\\u303F\\uFF00-\\uFF65]+)', 'g');

    function pushProseSplit(out, seg) {
        seg.split(PROSE_SPLIT_RE).forEach(function (chunk) {
            if (!chunk) return;
            if (CJK_ONLY_RE.test(chunk)) { out.push({ text: chunk, math: false }); return; }
            out.push({ text: chunk, math: isMath(chunk) });
        });
    }

    function isMath(seg) {
        if (!seg) return false;
        if (MARK_RE.test(seg)) return true;
        if (SUPER_RE.test(seg)) return true;
        if (FNCALL_RE.test(seg)) return true;
        return false;
    }

    /* ---------- 强数学信号（2026-09-28 新增） ----------
       用途：对**本来不渲染公式**的字段放宽渲染时（名词解释 / 案例 / 人物 /
       历史 / 争论 / 知识点释义），不能用上面那套宽松启发式 —— 那里只含 `_`
       的 `python_work`、`MAX_CONNECTIONS`，或含「函数名(」的 `print(x)`，
       都会被判成数学段并排成下标，反而更难看。
       这里只认「基本只出现在公式里的东西」：
         · 现成 LaTeX（\命令 / $...$ 包裹）
         · ^ √ Σ ∫ 等硬符号、≈ ≠ ≤ ≥ ∝ 等关系符、= < > 等式
         · 希腊字母（α β σ ρ …，CAPM 那类公式的强信号）
       注意不含 `_`、不含「函数名(」、**也不含 `·`**：
         · `_` 会命中 python_work、MAX_CONNECTIONS；
         · `·` 是中文人名间隔号（欧文·费雪、查尔斯·道），实测会误命中一大片人物类
           条文；乘号语境的 `·` 交给宽松路径（公式节点）处理即可。
       实测（2026-09-28）：去掉 `·` 后，投资学「人物/历史/争论」类散文不再误入公式渲染。 */
    var STRONG_MATH_RE = /[≈≠≤≥∝×÷^√Σ∑∫∂∞±=<>]/;
    var GREEK_RE = /[\u0391-\u03C9]/;

    function strictMath(text) {
        var t = String(text || '');
        if (!t) return false;
        if (RAW_TEX_RE.test(t) || DOLLAR_RE.test(t)) return true;
        if (STRONG_MATH_RE.test(t)) return true;
        if (GREEK_RE.test(t)) return true;
        return false;
    }

    /* ---------- 字符级替换（√ Σ 上下标字符 算符 希腊）----------
       保护组还原后要再跑一遍（e^{σ√Δt} 里的字符才转得到）。
       幂等安全：已转换的部分不含这些 Unicode 字符。 */
    function charPass(s) {
        s = s.replace(/√([A-Za-z\u0391-\u03C9]+[0-9]*)/g, '\\sqrt{$1}');
        s = s.replace(SUP_RE, function (m) {
            var r = ''; for (var i = 0; i < m.length; i++) r += SUPS[m[i]] || '';
            return '^{' + r + '}';
        });
        s = s.replace(SUB_RE, function (m) {
            var r = ''; for (var i = 0; i < m.length; i++) r += SUBS[m[i]] || '';
            return '_{' + r + '}';
        });
        s = s.split('Σ').join('\\sum ');
        Object.keys(OPS).forEach(function (k) { s = s.split(k).join(OPS[k]); });
        Object.keys(GREEK).forEach(function (k) { s = s.split(k).join(GREEK[k]); });
        return s;
    }

    /* ---------- 纯文本数学段 → LaTeX ---------- */
    function toLatex(seg) {
        var s = String(seg);
        var stash = [];
        function stashStr(str) { stash.push(str); return '\u0001' + (stash.length - 1) + '\u0001'; }

        /* 1. 全角括号 → 半角（数学段内） */
        s = s.replace(/（/g, '(').replace(/）/g, ')');

        /* 2. 保护源数据里已有的 _{...} / ^{...} */
        s = s.replace(/_\{([^{}]*)\}/g, function (m) { return stashStr(m); });
        s = s.replace(/\^\{([^{}]*)\}/g, function (m) { return stashStr(m); });

        /* 3. 剩余裸花括号转义（inf{x | ...} 集合记号） */
        s = s.replace(/\{/g, '\\{').replace(/\}/g, '\\}');

        /* 4. 中文串（含紧邻数字/%/圈号/书名号）包 \text{} */
        s = s.replace(CJK_RUN_RE, function (m) { return '\\text{' + m + '}'; });

        /* 5. % 转义（\text 内的 \% 同样合法） */
        s = s.replace(/%/g, '\\%');

        /* 5.5 ASCII 双引号：数学模式里 " 会被 KaTeX 排成双撇号（″），
           例如 "30×30" 会变成 30″×30″ → 包进 \text 里当普通引号
           （2026-09-28：ESG「30×30 目标」实测踩到） */
        s = s.replace(/"/g, '\\text{"}');

        /* 6. hat / tilde（组合符 + 预组字符），须在希腊字母替换前 */
        s = s.replace(/([A-Za-z\u0391-\u03C9])\u0302/g, '\\hat{$1}');
        s = s.replace(/([A-Za-z\u0391-\u03C9])\u0303/g, '\\tilde{$1}');
        s = s.replace(/ŷ/g, '\\hat{y}').replace(/Ŷ/g, '\\hat{Y}');
        s = s.replace(/ỹ/g, '\\tilde{y}');

        /* 7. 字符级替换第一遍（√ 上下标字符 Σ 算符 希腊） */
        s = charPass(s);

        /* 8. ASCII 上下标：x_t / p^γ / ^(1/γ) → 花括号。
           惰性匹配 + 前瞻：w_iw_j 要拆成 w_{i}w_{j}（下一个字母若再跟
           _/^ 说明是新变量），而 σ_ij / C_mkt 要整体进下标。 */
        var LAH = '(?=[A-Za-z\\u0391-\\u03C9][_^{]|[^A-Za-z\\u0391-\\u03C9]|$)';
        s = s.replace(new RegExp('\\^\\(([^()]*)\\)', 'g'), '^{$1}');
        s = s.replace(new RegExp('_\\(([^()]*)\\)', 'g'), '_{$1}');
        s = s.replace(new RegExp('\\^([A-Za-z\\u0391-\\u03C9]+?)' + LAH, 'g'), '^{$1}');
        s = s.replace(new RegExp('_([A-Za-z\\u0391-\\u03C9]+?)' + LAH, 'g'), '_{$1}');
        s = s.replace(/\^([0-9]+)/g, '^{$1}');
        s = s.replace(/_([0-9]+)/g, '_{$1}');

        /* 9. 函数名 → 数学算符（min ||… 也算） */
        s = s.replace(/(^|[^A-Za-z\\])(max|min|sup|inf|ln|log|exp|lim|sin|cos|tan)(?=\s*[({|\\])/g,
            function (m, pre, fn) { return pre + '\\' + fn + ' '; });
        s = s.replace(/(^|[^A-Za-z\\])(Corr|Cov|Var|Std|Plim)(?=\s*\()/g,
            function (m, pre, fn) { return pre + '\\operatorname{' + fn + '} '; });

        /* 10. 带空格的「A / B」→ \frac{A}{B}（无空格斜杠保持线性） */
        s = applyFrac(s);

        /* 11. 还原保护组，再补一遍字符级替换（组内 √ Σ 希腊 算符） */
        s = s.replace(/\u0001(\d+)\u0001/g, function (m, i) { return stash[+i]; });
        s = charPass(s);

        /* 12. 收尾 */
        s = s.replace(/\s+/g, ' ').trim();
        return s;
    }

    /* 深度感知：从 b 末尾向前提取一个完整数学表达式（括号/花括号内的
       空格与 + − = 不断句），作为 \frac 分子 */
    function backExpr(b) {
        var i = b.length - 1, depth = 0;
        for (; i >= 0; i--) {
            var c = b.charAt(i);
            if (c === ')' || c === '}') depth++;
            else if (c === '(' || c === '{') {
                if (depth === 0) return b.slice(i + 1);
                depth--;
            }
            else if (depth === 0 && /\s/.test(c)) {
                /* 空格后紧跟 ^/_ → 是 \cmd _{x} 的内部空格，不断句 */
                var nx = b.charAt(i + 1);
                if (nx !== '^' && nx !== '_') return b.slice(i + 1);
            }
            else if (depth === 0 && (c === '=' || c === '+' || c === '-' || c === '−')) {
                return b.slice(i + 1);
            }
        }
        return b;
    }

    /* 从 a 开头向后提取 \frac 分母：一个深度感知记号，
       可再吸收一个「求和/单变量记号」（Σ d_i 整体做分母；
       \geq 等算符命令不在白名单，不会被吸进去） */
    function fwdExpr(a) {
        var i = 0, depth = 0, end = 0;
        for (; i < a.length; i++) {
            var c = a.charAt(i);
            if (c === '(' || c === '{') { depth++; end = i + 1; }
            else if (c === ')' || c === '}') {
                if (depth === 0) break;
                depth--; end = i + 1;
                if (depth === 0) {
                    var nc = a.charAt(i + 1);
                    if (nc !== '^' && nc !== '_') break;
                }
            }
            else if (depth === 0 && /\s/.test(c)) {
                /* 空格后紧跟 ^/_ → 是 \cmd _{x} 的内部空格，不断句 */
                if (a.charAt(i + 1) !== '^' && a.charAt(i + 1) !== '_') break;
                end = i + 1;
            }
            else if (depth === 0 && (c === ',' || c === '，' || c === '=' ||
                     c === '+' || c === '−')) break;
            else end = i + 1;
        }
        var den = a.slice(0, end);
        /* 吸收一个后续记号：\sum/\sqrt 或 单变量(带上下标)，且后随界符 */
        var rest = a.slice(end);
        var m = rest.match(/^ +(\\(?:sum|prod|sqrt)|[A-Za-z\u0391-\u03C9][A-Za-z0-9\u0391-\u03C9]*(?:_\{[^{}]*\}|\^\{[^{}]*\}|_[A-Za-z0-9]+|\^[A-Za-z0-9]+)*)(?=[\s,，=+≥≤×−-]|$)/);
        if (m) den += m[0];
        return den;
    }

    function applyFrac(s) {
        var guard = 0;
        while (s.indexOf(' / ') !== -1 && guard++ < 8) {
            var idx = s.indexOf(' / ');
            var b = s.slice(0, idx).replace(/\s+$/, '');
            var a = s.slice(idx + 3).replace(/^\s+/, '');
            if (!b || !a) break;

            var num = backExpr(b);
            var den = fwdExpr(a);
            if (!num || !den) break;

            var prefix = b.slice(0, b.length - num.length);
            var suffix = a.slice(den.length).replace(/^\s+/, '');
            s = prefix + ' \\frac{' + num + '}{' + den + '} ' + suffix;
        }
        return s;
    }

    /* ---------- 三态判定 ----------
       opts.codeLike === true → 直接判代码（课程级强信号，见文件头说明）。
       返回 'code' | 'math' | 'text'。 */
    function describe(text, opts) {
        var t = String(text || '').trim();
        if (!t) return 'text';
        if (opts && opts.codeLike) return 'code';
        /* 有 LaTeX 命令 / $ 包裹 → 数学 */
        if (RAW_TEX_RE.test(t) || DOLLAR_RE.test(t)) return 'math';
        /* 明确代码结构 → 代码 */
        if (CODE_STRUCT_RE.test(t)) return 'code';
        /* 明确数学符号 → 数学 */
        if (MATH_HARD_RE.test(t)) return 'math';
        /* 剩下交给段级分类（含 = ^ _ 等） */
        for (var i = 0; i < splitSegments(t).length; i++) {
            if (splitSegments(t)[i].math) return 'math';
        }
        return 'text';
    }

    /* ---------- 渲染入口 ---------- */
    function hasMath(text) {
        var segs = splitSegments(text);
        for (var i = 0; i < segs.length; i++) if (segs[i].math) return true;
        return false;
    }

    /* 代码块：等宽字体 + 保留缩进（用 <pre><code>，escape 全部内容） */
    function renderCode(el, text) {
        var code = document.createElement('pre');
        code.className = 'kg-code';
        var inner = document.createElement('code');
        inner.textContent = String(text || '').replace(/\s+$/, '');
        code.appendChild(inner);
        el.innerHTML = '';
        el.appendChild(code);
    }

    /* ---------- 长 raw LaTeX 的分段（2026-09-28） ----------
       数据里有一批「一条公式其实是成段中文」的写法，例如
         $$\text{①收益由因素模型描述}\quad\text{②证券足够多可分散}\quad\text{③市场无套利机会}$$
         \frac{V-B}{V} \ge m_{\text{maintain}},\quad \text{否则收到 margin call 强制平仓}
       KaTeX 的 .base 是 white-space:nowrap → 整条不换行 → 撑破详情面板（实测 24 处）。
       这里做两件事：
         ① 在**顶层**（花括号深度 0）的 \quad/\qquad/\,\;\/\: 等分隔符处切段，
            各段独立成 span → 浏览器可在段间换行；
         ② 若某段「只包了 \text{...}、没有别的数学」，还原成普通文字 → 连字间也可换行。
       只在「含中文且够长」或「纯长度够长」时才启用，短公式行为完全不变。 */
    var TEX_SEP = /^(qquad|quad|;|,|!|:| )/;
    var TEX_SEP_W = { 'qquad': '2em', 'quad': '1em', ';': '0.28em', ':': '0.22em',
        ',': '0.17em', '!': '0em', ' ': '0.25em' };

    function splitTopTex(tex) {
        var out = [], buf = '', depth = 0, i = 0;
        while (i < tex.length) {
            var c = tex.charAt(i);
            /* 顶层 \text{...} 自成一段（它内部是文字，切开后可逐字换行）。
               注意只在 depth === 0 时切，\{ ... \} 里的不算（那对花括号是字面量）。 */
            if (depth === 0 && tex.slice(i, i + 5) === '\\text') {
                var j = tex.indexOf('{', i);
                if (j === i + 5) {
                    var d = 0, k = j;
                    for (; k < tex.length; k++) {
                        if (tex.charAt(k) === '{') d++;
                        else if (tex.charAt(k) === '}') { d--; if (d === 0) break; }
                    }
                    if (d === 0) {
                        out.push({ text: buf, sep: null });
                        buf = '';
                        out.push({ text: tex.slice(i, k + 1), sep: null });
                        i = k + 1;
                        continue;
                    }
                }
            }
            if (c === '\\') {
                var m = TEX_SEP.exec(tex.slice(i + 1));
                if (m && depth === 0) { out.push({ text: buf, sep: m[0] }); buf = ''; i += 1 + m[0].length; continue; }
                buf += c + (tex.charAt(i + 1) || '');
                i += 2;
                continue;
            }
            if (c === '{') depth++;
            else if (c === '}') depth = Math.max(0, depth - 1);
            buf += c; i++;
        }
        out.push({ text: buf, sep: null });
        return out;
    }

    /* 整段就是 \text{...}（无其它数学）→ 返回里面的纯文本，否则 null */
    function pureTextInner(tex) {
        var t = String(tex).trim();
        if (t.slice(0, 5) !== '\\text') return null;
        var i = 5, depth = 0, start = -1;
        for (; i < t.length; i++) {
            if (t.charAt(i) === '{') { if (depth === 0) start = i + 1; depth++; }
            else if (t.charAt(i) === '}') { depth--; if (depth === 0) break; }
        }
        if (start < 0 || depth !== 0) return null;
        if (t.slice(i + 1).trim()) return null;   /* \text{...} 后面还有东西 */
        return unescTex(t.slice(start, i));
    }

    function unescTex(t) {
        return t.replace(/\\%/g, '%').replace(/\\\$/g, '$')
            .replace(/\\\{/g, '{').replace(/\\\}/g, '}').replace(/\\&/g, '&');
    }

    /* 「实质是文字、不是公式」→ 返回可作普通文字显示的串，否则 null。
       覆盖两种数据写法（2026-09-28 实测）：
         ① \text{信息集} —— 整体就是 \text 包文字；
         ② $$投资者持股达到5\%须在3日内公告，且公告期内不得再行买卖$$ ——
            没有任何 LaTeX 字母命令、也没有数学算符，纯中文被误包成公式。 */
    function plainTextOf(tex) {
        var inner = pureTextInner(tex);
        if (inner != null) return inner;
        var t = String(tex);
        if (/\\[a-zA-Z]/.test(t)) return null;
        if (/[=<>^_+\-*\/]/.test(t)) return null;
        if (!/[\u4e00-\u9fff]/.test(t)) return null;
        return unescTex(t);
    }

    function needsTexSplit(tex) {
        if (tex.length < 26) return false;
        if (/[\u4e00-\u9fff]/.test(tex)) return true;
        return tex.length > 46;
    }

    /* 一条公式 → HTML（可含多段，段间可换行） */
    function texToHtml(tex, katex) {
        function one(t) {
            try {
                return '<span class="kg-math">' +
                    katex.renderToString(t, { throwOnError: true, strict: false, output: 'html' }) +
                    '</span>';
            } catch (e) { return escHtml(t); }
        }
        if (!needsTexSplit(tex)) {
            var solo = plainTextOf(tex);
            return solo != null ? escHtml(solo) : one(tex);
        }
        var html = '';
        splitTopTex(tex).forEach(function (pc) {
            if (pc.sep) {
                html += '<span class="kg-texgap" style="width:' +
                    (TEX_SEP_W[pc.sep] || '0.25em') + '"></span>';
                return;
            }
            if (!pc.text) return;
            var t = plainTextOf(pc.text);
            html += t != null ? escHtml(t) : one(pc.text);
        });
        return html;
    }

    function render(el, text, opts) {
        if (!el) return;
        var mode = describe(text, opts);
        if (mode === 'code') { renderCode(el, text); return; }

        var katex = global.katex;
        if (!katex || !katex.renderToString) {
            el.textContent = text || '';
            return;
        }
        var html = '';
        splitSegments(text, opts).forEach(function (p) {
            if (p.br) { html += '<br>'; return; }
            if (!p.text) return;
            if (p.math) {
                try {
                    var tex = p.raw
                        ? p.text.replace(/^\$\$/, '').replace(/\$\$$/, '')
                            .replace(/^\$/, '').replace(/\$$/, '')
                            .split(DOLLAR_ESC).join('\\$').trim()
                        : toLatex(p.text);
                    html += texToHtml(tex, katex);
                } catch (e) {
                    html += escHtml(p.text);   /* 单段失败 → 退回纯文本 */
                }
            } else {
                html += escHtml(p.text);
            }
        });
        el.innerHTML = html;
    }

    global.KGFormula = { hasMath: hasMath, render: render, describe: describe,
        /* 强信号判定：给「本来不渲染公式」的字段放宽渲染时用（见 strictMath 注释） */
        strictMath: strictMath,
        /* 测试钩子（无头回归用，业务勿依赖） */
        _test: { splitSegments: splitSegments, isMath: isMath, toLatex: toLatex } };
})(typeof window !== 'undefined' ? window : globalThis);
