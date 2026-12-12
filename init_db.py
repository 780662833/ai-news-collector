
from core.database import DEFAULT_DB_PATH, init_db


def main():
    init_db()
    print("SQLite 数据库初始化成功")
    print(f"数据库位置：{DEFAULT_DB_PATH}")


if __name__ == "__main__":
    main()
