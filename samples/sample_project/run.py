from app.service import create_order

def main():
    # 入口：启动下单服务
    result = create_order(user_id=10086, sku="A-100", qty=2)
    print("order result:", result)

if __name__ == "__main__":
    main()
