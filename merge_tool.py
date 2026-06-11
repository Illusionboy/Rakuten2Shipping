import pandas as pd

# ----------------------------------------------------
# 1. 定义安全合并函数（无视数据类型，强制修复位数）
# ----------------------------------------------------
def merge_zip(row):
    # 转为字符串，并清除可能被 Pandas 识别成小数的 '.0' 或 'nan'
    p1 = str(row['送付先郵便番号1']).replace('.0', '').replace('nan', '').strip()
    p2 = str(row['送付先郵便番号2']).replace('.0', '').replace('nan', '').strip()
    
    # 如果两个都是空的，返回空
    if not p1 and not p2:
        return ''
        
    # p1 强制补满 3位，p2 强制补满 4位
    return p1.zfill(3) + p2.zfill(4)


def merge_address(row):
    a1 = str(row['送付先住所都道府県']).replace('.0', '').replace('nan', '').strip()
    a2 = str(row['送付先住所郡市区']).replace('.0', '').replace('nan', '').strip()
    a3 = str(row['送付先住所それ以降の住所']).replace('.0', '').replace('nan', '').strip()

    return a1 + a2 + a3
    

def merge_phone(row):
    t1 = str(row['送付先電話番号1']).replace('.0', '').replace('nan', '').strip()
    t2 = str(row['送付先電話番号2']).replace('.0', '').replace('nan', '').strip()
    t3 = str(row['送付先電話番号3']).replace('.0', '').replace('nan', '').strip()
    
    if not t1 and not t2 and not t3:
        return ''
    
    # 第一段：日本电话必定以 0 开头，如果丢失了就强制加上
    if t1 and not t1.startswith('0'):
        t1 = '0' + t1
        
    # 第二段：长度不定，保持原样
    
    # 第三段：尾号必定是 4位，强制补齐
    if t3:
        t3 = t3.zfill(4)
        
    return t1 + t2 + t3

def merge_customer_name(row):
    """
    接收 DataFrame 的一行数据，将姓和名合并。
    处理了空值(NaN)的情况，避免出现 'nan' 字符串。
    """
    # 提取姓氏，如果是空值则替换为空字符串
    last_name = str(row['送付先姓']).strip() if pd.notna(row['送付先姓']) else ""
    
    # 提取名字，如果是空值则替换为空字符串
    first_name = str(row['送付先名']).strip() if pd.notna(row['送付先名']) else ""
    
    return last_name + first_name

def merge_product_columns(row, product_dict=None):
    """
    返回 ["JAN-总数量", ...] 列表。套装商品返回多个元素，普通商品返回1个，无法解析返回 [""]。
    调用方需要对结果列做 explode() 再过滤掉空字符串。

    システム連携用SKU番号 解析优先级：
      1. 套装检测："完整JAN-4位局部JAN...-件数" 格式 → 展开为多个JAN
      2. 普通单品：sku_jan 为13位JAN时直接使用
      3. product_dict 两键联查 (barcode, sku_jan) → JAN（兜底）
      4. 无法解析 → 写入 err_export.csv，返回 [""]
    """
    if product_dict is None:
        product_dict = {}

    p2 = str(row['商品番号']).strip() if pd.notna(row['商品番号']) else ""
    sys_sku_raw = str(row.get('システム連携用SKU番号', '')).strip() if pd.notna(row.get('システム連携用SKU番号', None)) else ""

    try:
        order_count = int(float(row['個数']))
    except (ValueError, TypeError):
        order_count = 1

    if not p2:
        return [""]

    # --- 解析商品番号：拆出 barcode 和 set_count ---
    # 套数后缀规则：最后一个 '-' 后为 1~3 位纯数字才视为套数，否则整体视为 barcode。
    # 特殊规则：后缀为 0 时，表示该商品有多种套装/选项，实际数量需以 システム連携用SKU番号 为准，
    # 不能直接当作 set_count=1 输出，需进入下方 システム連携用SKU番号 解析流程。
    barcode = p2
    set_count = 1
    is_variable_set = False
    if '-' in p2:
        parts = p2.rsplit('-', 1)
        suffix = parts[1].strip()
        if suffix.isdigit() and 1 <= len(suffix) <= 3:
            barcode = parts[0].strip()
            if suffix == '0':
                is_variable_set = True
            else:
                set_count = int(suffix)

    # --- 标准13位JAN，且非可变套装（后缀非0），直接输出 ---
    if barcode.isdigit() and len(barcode) == 13 and not is_variable_set:
        return [f"{barcode}-{set_count * order_count}"]

    # --- 非标准商品番号（旧文本代码 或 7位系列商品）---
    if sys_sku_raw:
        sys_parts = sys_sku_raw.split('-')

        # 套装检测："完整JAN(13位) - 局部JAN(4位)... - 件数"
        # 例：4971710376227-7002-2 → [4971710376227, 7002, 2]
        # 重建规则：后续JAN = 第一个JAN的前9位 + 4位局部代码
        if (len(sys_parts) >= 3
                and sys_parts[0].isdigit() and len(sys_parts[0]) == 13
                and all(p.isdigit() and len(p) == 4 for p in sys_parts[1:-1])
                and sys_parts[-1].isdigit()):
            first_jan = sys_parts[0]
            prefix9 = first_jan[:9]
            all_jans = [first_jan] + [prefix9 + p for p in sys_parts[1:-1]]
            return [f"{jan}-{order_count}" for jan in all_jans]

        # 普通单品：解析 sku_jan + sku_qty
        sku_jan = sys_sku_raw
        sku_qty = 1
        if '-' in sys_sku_raw:
            parts = sys_sku_raw.rsplit('-', 1)
            suffix = parts[1].strip()
            if suffix.isdigit() and 1 <= len(suffix) <= 3:
                sku_jan = parts[0].strip()
                sku_qty = int(suffix) if int(suffix) > 0 else 1

        if sku_jan.isdigit() and len(sku_jan) == 13:
            return [f"{sku_jan}-{sku_qty * order_count}"]

        # product_dict 两键联查
        resolved_jan = product_dict.get(barcode, {}).get(sku_jan) or product_dict.get(p2, {}).get(sku_jan)
        if resolved_jan:
            return [f"{resolved_jan}-{sku_qty * order_count}"]

    # 无法解析，记录到 err_export.csv 供人工处理
    name = merge_customer_name(row)
    phone = merge_phone(row)
    err_data = pd.DataFrame([{'收件人': name, '电话': phone, '原品名2': p2}])
    err_data.to_csv('data/err_export.csv', mode='a', header=False, index=False, encoding='utf-8-sig')
    return [""]

def merge_unique_order_sagawa(input_dataframe: pd.DataFrame) -> pd.DataFrame:
    """
    对佐川订单的 DataFrame 进行商品合并与分块处理。
    参数: input_dataframe (pd.DataFrame)
    返回: output_dataframe (pd.DataFrame)
    """
    # 建议先复制一份数据，避免修改到原始的 DataFrame
    df = input_dataframe.copy()

    df['临时合并品名'] = df['品名２'].copy()

    # 1. 填充空值以确保分组不会因为 NaN 丢失数据
    df['TranBinh_Key'] = df['TranBinh'].fillna('UNKNOWN_NAME')
    df['Zip_Key'] = df['お届け先郵便番号'].fillna('UNKNOWN_ZIP')
    df['Phone_Key'] = df['お届け先電話番号'].fillna('UNKNOWN_PHONE')

    new_rows = []

    # 4. 按客户核心信息进行分组
    for (name, zip_code, phone), group in df.groupby(['TranBinh_Key', 'Zip_Key', 'Phone_Key'], sort=False):
        
        # 提取商品列表并过滤空值
        products = group['临时合并品名'].tolist()
        products = [p for p in products if p != ""]
        
        if not products:
            chunks = [[]] 
        else:
            # 核心：每 4 个商品切成一组 (对应品名2~5)
            chunks = [products[i:i+4] for i in range(0, len(products), 4)]
            
        # 取该组第一条作为模板保留地址等其他信息
        template_row = group.iloc[0].copy()
        
        # 5. 遍历切分好的商品组生成新行
        for chunk in chunks:
            new_row = template_row.copy()
            
            new_row['品名２'] = chunk[0] if len(chunk) > 0 else ""
            new_row['品名３'] = chunk[1] if len(chunk) > 1 else ""
            new_row['品名４'] = chunk[2] if len(chunk) > 2 else ""
            new_row['品名５'] = chunk[3] if len(chunk) > 3 else ""
            
            new_rows.append(new_row)

    # 6. 生成最终的 DataFrame 并清理临时列
    # 若该快递公司本批次没有任何订单（new_rows 为空），pd.DataFrame([]) 不含任何列，
    # 直接 drop 会因列不存在而报 KeyError，此时改为基于原始 df 删除临时列。
    if new_rows:
        output_dataframe = pd.DataFrame(new_rows)
    else:
        output_dataframe = df.copy()
    output_dataframe = output_dataframe.drop(columns=['临时合并品名', 'TranBinh_Key', 'Zip_Key', 'Phone_Key'])

    return output_dataframe

def merge_unique_order_yamato(input_dataframe: pd.DataFrame) -> pd.DataFrame:
    """
    对佐川订单的 DataFrame 进行商品合并与分块处理。
    参数: input_dataframe (pd.DataFrame)
    返回: output_dataframe (pd.DataFrame)
    """
    # 建议先复制一份数据，避免修改到原始的 DataFrame
    df = input_dataframe.copy()

    df['临时合并品名'] = df['品名１'].copy()

    # 1. 填充空值以确保分组不会因为 NaN 丢失数据
    df['TranBinh_Key'] = df['お届け先名'].fillna('UNKNOWN_NAME')
    df['Zip_Key'] = df['お届け先郵便番号'].fillna('UNKNOWN_ZIP')
    df['Phone_Key'] = df['お届け先電話番号'].fillna('UNKNOWN_PHONE')

    new_rows = []

    # 4. 按客户核心信息进行分组
    for (name, zip_code, phone), group in df.groupby(['TranBinh_Key', 'Zip_Key', 'Phone_Key'], sort=False):
        
        # 提取商品列表并过滤空值
        products = group['临时合并品名'].tolist()
        products = [p for p in products if p != ""]
        
        if not products:
            chunks = [[]] 
        else:
            # 核心：每 4 个商品切成一组 (对应品名2~5)
            chunks = [products[i:i+2] for i in range(0, len(products), 2)]
            
        # 取该组第一条作为模板保留地址等其他信息
        template_row = group.iloc[0].copy()
        
        # 5. 遍历切分好的商品组生成新行
        for chunk in chunks:
            new_row = template_row.copy()
            
            new_row['品名１'] = chunk[0] if len(chunk) > 0 else ""
            new_row['品名２'] = chunk[1] if len(chunk) > 1 else ""
            
            new_rows.append(new_row)

    # 6. 生成最终的 DataFrame 并清理临时列
    # 若该快递公司本批次没有任何订单（new_rows 为空），pd.DataFrame([]) 不含任何列，
    # 直接 drop 会因列不存在而报 KeyError，此时改为基于原始 df 删除临时列。
    if new_rows:
        output_dataframe = pd.DataFrame(new_rows)
    else:
        output_dataframe = df.copy()
    output_dataframe = output_dataframe.drop(columns=['临时合并品名', 'TranBinh_Key', 'Zip_Key', 'Phone_Key'])

    return output_dataframe


def extract_customer_info(row):
    """智能提取客户姓名和电话，兼容所有配送方式的列名"""
    
    # 1. 把佐川、雅玛多、邮政以及原表中可能的【姓名列名】都写在这里
    name_candidates = ['TranBinh', 'お届け先名', 'お届け先氏名', '合并_姓名']
    # 2. 把可能的【电话列名】写在这里
    phone_candidates = ['お届け先電話番号', '電話番号', 'お届け先住所4行目', '送付先電話番号1', '合并_电话']
    
    name = "未知姓名"
    phone = "未知电话"
    
    # 智能寻找名字
    for col in name_candidates:
        if col in row.index and pd.notna(row[col]) and str(row[col]).strip() != "":
            name = str(row[col]).strip()
            break # 找到了就立马停止查找
            
    # 智能寻找电话
    for col in phone_candidates:
        if col in row.index and pd.notna(row[col]) and str(row[col]).strip() != "":
            phone = str(row[col]).strip()
            break

    return name, phone