from math import log2

EPS=1e-9
MAX_GAIN=7  # 人工标签 0–3 级，增益为 2**grade-1


def positions(order, cutoff):
    placed={}
    for deal in dict.fromkeys(order):
        if len(placed)>=cutoff:
            break
        placed[deal]=len(placed)+1
    return placed


def case_delta(new_order, old_order, labeled, cutoff):
    """单票差量 Δ = DCG(新) − DCG(旧)，与 nDCG 差同号（两序共用同一 IDCG）。

    Δ 对每条未标成交的增益是线性的：Δ = 常数项 + Σ 系数·增益(标签)。
    两版排序共有的同一笔成交在同一单只出现一次（集合并集去重）。
    返回 (常数项, {成交: (系数, 新序名次, 旧序名次)})。
    """
    new_pos=positions(new_order,cutoff)
    old_pos=positions(old_order,cutoff)
    constant=0.0
    weights={}
    for deal in new_pos.keys()|old_pos.keys():
        coeff=(1/log2(new_pos[deal]+1) if deal in new_pos else 0.0)\
             -(1/log2(old_pos[deal]+1) if deal in old_pos else 0.0)
        if deal in labeled:
            constant+=coeff*(2**labeled[deal]-1)
        elif abs(coeff)>EPS:
            weights[deal]=(coeff,new_pos.get(deal),old_pos.get(deal))
    return constant,weights


def bounds(constant, weights):
    """Δ 的精确区间：线性函数在盒式取值域（增益 0..7）上的端点。"""
    low=constant+sum(min(0.0,MAX_GAIN*coeff) for coeff,_,_ in weights.values())
    high=constant+sum(max(0.0,MAX_GAIN*coeff) for coeff,_,_ in weights.values())
    return low,constant,high


def verdict(deltas):
    """接班条件：整批有净提升且逐单不降，且结论不被未标项翻转。

    deltas 为各单 (low, current, high)。最坏完成仍达标才签发接班；
    最好完成也不可能达标才签发留任；其余暂缓切换。
    """
    batch_low=sum(low for low,_,_ in deltas)
    batch_high=sum(high for _,_,high in deltas)
    if batch_low>EPS and all(low>=-EPS for low,_,_ in deltas):
        return '接班'
    if batch_high<=EPS or any(high<-EPS for _,_,high in deltas):
        return '留任'
    return '暂缓'


def labeling_plan(pending, budget):
    """名额有限时由系统安排补哪笔：结论摆动幅度大者优先，同幅按单号、成交号定序。"""
    if type(budget) is not int or budget<0:
        raise ValueError('补标名额无效')
    ranked=sorted(pending,key=lambda item:(-item.swing,item.case,item.deal))
    return tuple(ranked[:budget])
