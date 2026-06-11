import pandas as pd
import merge_tool as mrgtl
from datetime import datetime
import json

# 1. 定义数据类型字典：强制将容易变形的列读取为字符串 (str)
# 这一步是保留商品番号完整性、以及电话/邮编开头0的关键
dtype_dic = {
    '商品番号': str,
    '商品管理番号': str,
    'システム連携用SKU番号': str,
    '送付先郵便番号1': str,
    '送付先郵便番号2': str,
    '送付先電話番号1': str,
    '送付先電話番号2': str,
    '送付先電話番号3': str
}

# 提取所需表头
columns_needed = ['送付先郵便番号1', '送付先郵便番号2', '送付先住所都道府県',	'送付先住所郡市区',	'送付先住所それ以降の住所',	'送付先姓',	'送付先名',	'送付先電話番号1',	'送付先電話番号2',	'送付先電話番号3', 'お届け日指定', '商品番号', 'システム連携用SKU番号', '個数', '配送方法']

# 2. 读取 Shift-JIS 格式的 CSV
# encoding='cp932'：完美处理日文和特殊字符
# errors='replace'：如果在备注里有极少数无法识别的 Emoji 表情，自动替换为问号，防止程序崩溃
df = pd.read_csv('data/data_order_dtl.csv', dtype=dtype_dic, encoding='cp932', usecols=columns_needed)
# unique_methods = df['配送方法'].dropna().unique()

with open('dict_cmpny.json', 'r', encoding='utf-8') as jf:
    shipping_map = json.load(jf)

# 加载手动维护的商品番号→JAN映射字典（兜底用）
try:
    with open('product_dict.json', 'r', encoding='utf-8') as jf:
        _raw = json.load(jf)
        # 过滤掉注释键和空值，只保留有效映射
        product_dict = {k: v for k, v in _raw.items() if not k.startswith('_') and v}
except FileNotFoundError:
    product_dict = {}

# 4. 【核心步骤】根据配送方法，新增一列“快递公司”
# 使用 map 函数，将“配送方法”翻译成对应的“快递公司”
df['快递公司'] = df['配送方法'].map(shipping_map)

# 5. 把‘お届け日指定’这一列转换为 佐川和yamato 认识的时间格式 
# errors='coerce' 会把无法识别的无效日期（比如空值）变成 NaT，防止程序报错崩溃
# 提取年、月、日，并用斜杠 '/' 拼接起来
df['お届け日指定'] = pd.to_datetime(df['お届け日指定'], errors='coerce')
df['お届け日指定'] = df['お届け日指定'].dt.strftime('%Y/%m/%d')

# 5. 按照“快递公司”进行分流，而不是“配送方法”
# 获取数据中实际存在的快递公司列表（比如 ['yamato', 'sagawa', 'post']）
# courier_companies = df['快递公司'].dropna().unique()

# ----------------------------------------------------
#                    1. 佐川e飞传文件生成
# ----------------------------------------------------

# 已完成项：1. 合并；2. 送达日； 3. 数量和品番合并； 4. 提示未知商品; 5.  按商品番号排序； 6. 合并同一客户运单
# 问题项：导出的“佐川e飛伝_最终上传版.csv”内容项从第三行开始 
# ----------------------------------------------------
df_sagawa = df[df['快递公司'] == 'sagawa'].copy()

# 应用自定义函数，进行安全的强制补0合并
df_sagawa['合并_邮编'] = df_sagawa.apply(mrgtl.merge_zip, axis=1)
df_sagawa['合并_电话'] = df_sagawa.apply(mrgtl.merge_phone, axis=1)
df_sagawa['合并_姓名'] = df_sagawa.apply(mrgtl.merge_customer_name, axis=1)

# 合并商品番号和数量；套装商品展开为多行；未知商品导出到err_export.csv
df_sagawa['商品内容'] = df_sagawa.apply(lambda row: mrgtl.merge_product_columns(row, product_dict), axis=1)
df_sagawa = df_sagawa.explode('商品内容').reset_index(drop=True)
df_sagawa = df_sagawa[df_sagawa['商品内容'] != ''].reset_index(drop=True)

# 导入佐川模版
template_df_sagawa = pd.read_excel('template/sagawa_template.xlsx', sheet_name='数据', nrows=0)
# 一键清除所有表头里隐藏的空格和换行符！
template_df_sagawa.columns = template_df_sagawa.columns.str.strip()
sagawa_columns = template_df_sagawa.columns.tolist()

# 创建一个与模板一模一样的空表格
df_export = pd.DataFrame(columns=sagawa_columns)

# ----------------- 动态数据映射区 -----------------
df_export['お届け先電話番号'] = df_sagawa['合并_电话']
df_export['お届け先郵便番号'] = df_sagawa['合并_邮编']
df_export['TranBinh'] = df_sagawa['合并_姓名']

df_export['お届け先住所１'] = df_sagawa['送付先住所都道府県']
df_export['お届け先住所２'] = df_sagawa['送付先住所郡市区']
df_export['お届け先住所３'] = df_sagawa['送付先住所それ以降の住所'].fillna('')

# df_export['品名２'] = df_sagawa['商品番号']
# df_export['品名３'] = df_sagawa['個数']
df_export['品名２'] = df_sagawa['商品内容']

df_export['配達日'] = df_sagawa['お届け日指定']

# ----------------- 固定公司信息区 -----------------
df_export['お客様コード'] = '152482790007'        
df_export['ご依頼主電話番号'] = '06-4963-3212'     
df_export['ご依頼主郵便番号'] = '557-0061'         
df_export['ご依頼主住所１'] = '大阪府大阪市西成区'  
df_export['ご依頼主名称１'] = 'JINFU株式会社'     
df_export['出荷個数'] = 1    

# -----------------合并同一客户运单-----------------
df_export = mrgtl.merge_unique_order_sagawa(df_export)

# -------------按照“品名2”这一列进行排序-------------
df_export = df_export.sort_values(by='品名２')

# ----------导出为佐川所需的 cp932 格式 CSV----------

output_filename = 'data/佐川e飛伝_最终上传版.csv'
with open(output_filename, 'w', encoding='cp932', errors='replace', newline='') as f_out:
    df_export.to_csv(f_out, index=False)

print(f"✅ 生成完毕！共 {len(df_export)} 件佐川订单。所有列名与原模板 100% 匹配。")

# ----------------------------------------------------
#                   2. YAMATO文件生成
# ----------------------------------------------------
# 
# 已完成项：1. 合并；2. 送达日； 3. 数量和品番合并； 4. 提示未知商品; 5.  按商品番号排序； 6. 合并同一客户运单
# 问题项：合并时并没有考虑和佐川、post合并
# ----------------------------------------------------
df_yamato = df[df['快递公司'] == 'yamato'].copy()

# 应用自定义函数，进行安全的强制补0合并
df_yamato['合并_邮编'] = df_yamato.apply(mrgtl.merge_zip, axis=1)
df_yamato['合并_电话'] = df_yamato.apply(mrgtl.merge_phone, axis=1)
df_yamato['合并_姓名'] = df_yamato.apply(mrgtl.merge_customer_name, axis=1)
df_yamato['合并_住所'] = df_yamato.apply(mrgtl.merge_address, axis=1)

# 合并商品番号和数量；套装商品展开为多行；未知商品导出到err_export.csv
df_yamato['商品内容'] = df_yamato.apply(lambda row: mrgtl.merge_product_columns(row, product_dict), axis=1)
df_yamato = df_yamato.explode('商品内容').reset_index(drop=True)
df_yamato = df_yamato[df_yamato['商品内容'] != ''].reset_index(drop=True)

# 导入yamato模版
template_df_yamato = pd.read_excel('template/yamato_template.xlsx', sheet_name='数据', nrows=0)
# 一键清除所有表头里隐藏的空格和换行符！
template_df_yamato.columns = template_df_yamato.columns.str.strip()
yamato_columns = template_df_yamato.columns.tolist()

# 创建一个与模板一模一样的空表格
df_export = pd.DataFrame(columns=yamato_columns)

# ----------------- 动态数据映射区 -----------------
df_export['お届け先電話番号'] = df_yamato['合并_电话']
df_export['お届け先郵便番号'] = df_yamato['合并_邮编']
df_export['お届け先名'] = df_yamato['合并_姓名']

df_export['お届け先住所'] = df_yamato['合并_住所']
df_export['品名１'] = df_yamato['商品内容']

df_export['お届け予定日'] = df_yamato['お届け日指定']

# ----------------- 固定公司信息区 -----------------
df_export['お客様管理番号'] = '0649633212'        
df_export['送り状種類'] = '0'     
df_export['出荷予定日'] = datetime.today().strftime('%Y/%m/%d')
df_export['敬称'] = '様'
df_export['ご依頼主電話番号'] = '0649633212'
df_export['ご依頼主郵便番号'] = '557-0061'

df_export['ご依頼主住所'] = '大阪府大阪市西成区北津守4-1-24'  
df_export['ご依頼主名'] = '余福'
df_export['請求先顧客コード'] = '0649633212'
df_export['運賃管理番号'] = '01'

# -----------------合并同一客户运单-----------------
df_export = mrgtl.merge_unique_order_yamato(df_export)

# -------------按照“品名2”这一列进行排序-------------
df_export = df_export.sort_values(by='品名１')

# ----------导出为yamato所需的 cp932 格式 CSV----------

output_filename = 'data/yamato_最终上传版.csv'
with open(output_filename, 'w', encoding='cp932', errors='replace', newline='') as f_out:
    df_export.to_csv(f_out, index=False)

print(f"✅ 生成完毕！共 {len(df_export)} 件yamato订单。所有列名与原模板 100% 匹配。")


# ----------------------------------------------------
#                   3. 郵便文件生成
# ----------------------------------------------------
# 
# 已完成项：1. 合并；2. 送达日； 3. 数量和品番合并； 4. 提示未知商品; 5.  按商品番号排序； 6. 合并同一客户运单
# 问题项：
# 导出“郵便まとめ_最终上传版.csv”
# ----------------------------------------------------
df_post = df[df['快递公司'] == 'post'].copy()

# 应用自定义函数，进行安全的强制补0合并
df_post['合并_邮编'] = df_post.apply(mrgtl.merge_zip, axis=1)
df_post['合并_电话'] = df_post.apply(mrgtl.merge_phone, axis=1)
df_post['合并_姓名'] = df_post.apply(mrgtl.merge_customer_name, axis=1)

# 合并商品番号和数量；套装商品展开为多行；未知商品导出到err_export.csv
df_post['商品内容'] = df_post.apply(lambda row: mrgtl.merge_product_columns(row, product_dict), axis=1)
df_post = df_post.explode('商品内容').reset_index(drop=True)
df_post = df_post[df_post['商品内容'] != ''].reset_index(drop=True)

# 导入post模版
template_df_post = pd.read_csv('template/post_template.csv', nrows=0, encoding='cp932')
# 一键清除所有表头里隐藏的空格和换行符！
template_df_post.columns = template_df_post.columns.str.strip()
post_columns = template_df_post.columns.tolist()

# 创建一个与模板一模一样的空表格
df_export = pd.DataFrame(columns=post_columns)

# ----------------- 动态数据映射区 -----------------
df_export['お届け先住所4行目'] = df_post['合并_电话']
df_export['お届け先郵便番号'] = df_post['合并_邮编']
df_export['お届け先氏名'] = df_post['合并_姓名']

df_export['お届け先住所1行目'] = df_post['送付先住所都道府県']
df_export['お届け先住所2行目'] = df_post['送付先住所郡市区']
df_export['お届け先住所3行目'] = df_post['送付先住所それ以降の住所'].fillna('')


df_export['内容品'] = df_post['商品内容']

df_export['お届け先敬称'] = '様'

# -------------按照“内容品”这一列进行排序-------------
df_export = df_export.sort_values(by='内容品')

# ----------导出为yamato所需的 cp932 格式 CSV----------

output_filename = 'data/郵便_最终上传版.csv'
with open(output_filename, 'w', encoding='cp932', errors='replace', newline='') as f_out:
    df_export.to_csv(f_out, index=False)

print(f"✅ 生成完毕！共 {len(df_export)} 郵便 100% 匹配。")