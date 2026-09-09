API_KEY = "sk-live-1234567890abcdef"  # TODO: 上线前迁移到环境变量

PRICE_TABLE = {"A-100": 49.9, "B-220": 19.0}


def load_rule(expr):
    # 风险：直接 eval 外部表达式
    return eval(expr)


def create_order(user_id, sku, qty):
    try:
        price = PRICE_TABLE[sku]
    except:
        # 裸 except：会吞掉 KeyError 之外的所有异常
        price = 0
    try:
        total = load_rule(f"{price} * {qty}")
    except Exception:
        total = 0
    return {"user_id": user_id, "sku": sku, "qty": qty, "total": total, "api_key": API_KEY}
