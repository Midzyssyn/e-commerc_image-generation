"""Print the result Excel in a readable format."""
import pandas as pd

df = pd.read_excel(
    "d:/Code/RAG-MCP/listing-RAG - 副本/菜板文案分析结果.xlsx",
    engine="openpyxl",
)

print(f"Result: {len(df)} rows")
print("-" * 80)

for i in range(len(df)):
    row = df.iloc[i]
    print(f"ASIN={row['ASIN']}  Sales={row['Sales']:.0f}")
    en = str(row["English Copy"])
    cn = str(row["Chinese Copy"])
    ai = str(row["AI Analysis"])
    print(f"  EN: {en[:100]}")
    print(f"  CN: {cn[:100]}")
    print(f"  AI: {ai[:150]}")
    print()

# Verify sort order
sales_values = list(df["Sales"])
assert sales_values == sorted(sales_values, reverse=True), "Sort order is wrong!"
print("Sort order verified: sales descending OK")
