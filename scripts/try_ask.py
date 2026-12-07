from src.agents.sql_agent import ask

if __name__ == "__main__":
    result = ask("华东区总销售额是多少？")
    print(result)