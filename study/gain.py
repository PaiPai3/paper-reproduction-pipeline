"""比较两个模型在同题、同口径下的方法增益。以题为抽样单位。"""
from random import Random
from statistics import fmean


def contrast(a, b, c, d):
    """输入为 [0,1] 比例，单位统一到百分点。汇总分按原表精度使用。"""
    if any(type(x) not in (int, float) or not 0 <= x <= 1 for x in (a, b, c, d)):
        raise ValueError("无效通过率")
    old, new = round(100*(b-a), 6), round(100*(d-c), 6)
    return dict(scores=[a, b, c, d], old_gain_pp=old, new_gain_pp=new,
                baseline_change_pp=round(100*(c-a), 6), change_pp=round(new-old, 6),
                baseline_up=c > a, old_positive=old > 0, new_nonpositive=new <= 0,
                new_base_reaches_old_method=c >= b, shrank=new < old)


def paired(left, right):
    """每题给出 (直接通过, 方法通过)。不能以缺失题的交集冒充全量。"""
    if not left or left.keys() != right.keys():
        raise ValueError("比较要求相同的非空题集")
    cells = [(*left[k], *right[k]) for k in sorted(left)]
    if any(len(row) != 4 or any(x not in (0, 1) for x in row) for row in cells):
        raise ValueError("每题需要四个二元分数")
    result = contrast(*map(fmean, zip(*cells)))
    shared = [(b, d) for a, b, c, d in cells if not a and not c]
    delta = [d-c-b+a for a, b, c, d in cells]
    interval = None
    if len(set(delta)) > 1:
        rng = Random(2026)
        draws = sorted(100*fmean(rng.choices(delta, k=len(delta))) for _ in range(4000))
        interval = [round(draws[i], 3) for i in (99, 3899)]
    return dict(result, n=len(cells), common_failure_n=len(shared),
                common_failure_repairs=[sum(x) for x in zip(*shared)] if shared else [0, 0],
                change_bootstrap95_pp=interval, constant_delta=len(set(delta)) == 1)
