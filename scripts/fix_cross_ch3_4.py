# -*- coding: utf-8 -*-
"""重写 3-4 章跨片边：19 条悬空 target 重映射到 1-2 / 5-7 章真实 micro 名。
输出: output/v13_merge_20261020/frag_ch3-4.cross.fixed.json
"""
import json, io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

BASE = r'E:/上财项目'
# (source, source名, relation, target_name, target落点, note)
EDGES = [
    ('kp_micro_20299', '期望效用函数', '前置', '跨期优化问题', 'ch1-2',
     '期望效用函数是跨期优化问题中目标函数的基础'),
    ('kp_micro_20295', '风险厌恶系数', '映射', '跨期替代弹性', 'ch1-2',
     '风险厌恶系数与跨期替代弹性在 CRRA 效用下互为倒数'),
    ('kp_micro_20314', '跨期消费选择', '应用', '消费平滑', 'ch1-2',
     '跨期消费选择模型是消费平滑理论的微观载体'),
    ('kp_micro_20325', '通胀因子', '度量', '消费者物价指数 (CPI)', 'ch1-2',
     '通胀因子直接对应 CPI 等宏观通胀指标'),
    ('kp_micro_20326', '工业增加值因子', '度量', '产出缺口 (Output Gap)', 'ch1-2',
     '工业增加值因子反映实体经济周期与产出缺口'),
    ('kp_micro_20348', '通胀预期拆解', '映射', '通胀预期锚定', 'ch1-2',
     '通胀预期拆解是分析通胀预期锚定程度的核心手段'),
    ('kp_micro_20374', '原油价格与宏观冲击', '影响', '成本推动型通胀', 'ch1-2',
     '原油价格冲击是成本推动型通胀的典型来源'),
    ('kp_micro_20373', '黄金的宏观对冲属性', '映射', '大宗商品价格与全球周期', 'ch5-7',
     '黄金是大宗商品中典型的避险与对冲资产'),
    ('kp_micro_20381', '隐含波动率 (VIX)', '度量', '全球风险偏好 (VIX Pull/Push)', 'ch5-7',
     'VIX 是全球风险偏好与市场波动率的核心度量'),
    ('kp_micro_20393', 'VaR (风险价值)', '应用', '宏观压力测试模型', 'ch5-7',
     'VaR 与宏观压力测试互补构成风险计量工具链'),
    ('kp_micro_20427', '逆向选择 (Adverse Selection)', '应用', '信用配给 (Credit Rationing)', 'ch1-2',
     '逆向选择是信贷市场信用配给的理论基础 (Stiglitz-Weiss)'),
    ('kp_micro_20428', '道德风险 (Moral Hazard)', '映射', '道德风险防范机制', 'ch5-7',
     '银行公司治理中的道德风险对应监管防范机制'),
    ('kp_micro_20453', '保付代理与存款保险制度', '应用', '存款保险公司', 'ch5-7',
     '存款保险制度由存款保险公司具体执行，是金融安全网支柱'),
    ('kp_micro_20541', '中央银行作为最后贷款人 (LOLR)', '映射', '国际最终贷款人', 'ch1-2',
     '国内最后贷款人职能在国际层面的对应物'),
    ('kp_micro_20547', '央行资产负债表结构', '影响', '银行信贷渠道', 'ch1-2',
     '央行资产负债表操作是银行信贷渠道的传导载体'),
    ('kp_micro_20549', '流动性陷阱下的银行行为', '映射', '流动性陷阱', 'ch1-2',
     '流动性陷阱下银行放贷与货币创造行为失效'),
    ('kp_micro_20550', '负利率对银行净息差侵蚀', '映射', '负利率政策 (NIRP)', 'ch1-2',
     '负利率政策对银行盈利与信贷行为的副作用'),
    ('kp_micro_20523', '巴塞尔协议III (全面风险)', '映射', '逆周期资本缓冲 (CCyB)（宏观审慎）', 'ch5-7',
     '巴塞尔III 引入的逆周期资本缓冲是其宏观审慎核心工具'),
    ('kp_micro_20539', '宏观审慎与微观审慎契合', '映射', '微观审慎 vs 宏观审慎', 'ch5-7',
     '两种审慎监管维度的互补与衔接关系'),
    ('kp_micro_20481', '影子银行定义与边界', '映射', '影子银行危机', 'ch5-7',
     '影子银行的边界界定是理解其危机机理的前提'),
]

f57 = json.load(open(BASE + '/output/v13_merge_20261020/frag_ch5-7.json', encoding='utf-8'))
f12 = json.load(open(BASE + '/output/v13_merge_20261020/frag_ch1-2.merged_ready.json', encoding='utf-8'))
names12 = {n['name'] for n in f12['nodes'] if n.get('level') == 'micro'}
names57 = {n['name'] for n in f57['nodes'] if n.get('level') == 'micro'}
frag = json.load(open(BASE + '/frag_ch3-4.json', encoding='utf-8'))
ids34 = {n['id'] for n in frag['nodes'] if n.get('level') == 'micro'}

bad = []
for s, sname, rel, t, frag_of, note in EDGES:
    if s not in ids34: bad.append(('source缺失', s))
    pool = names12 if frag_of == 'ch1-2' else names57
    if t not in pool: bad.append(('target不存在于' + frag_of, t))
print('校验:', bad or '全部通过')

out = {
    "graph_id": "v13_macro_finance",
    "frag_source": "ch3-4",
    "note": "20 条跨片边；target_name 需按 target_frag 指向的分片解析为节点 id",
    "edges": [
        {"source": s, "source_name": sname, "target_name": t,
         "target_frag": frag_of, "relation": rel, "note": note}
        for s, sname, rel, t, frag_of, note in EDGES
    ],
}
DST = BASE + '/output/v13_merge_20261020/frag_ch3-4.cross.fixed.json'
json.dump(out, open(DST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
import os
print('写出:', DST, os.path.getsize(DST), 'B')
