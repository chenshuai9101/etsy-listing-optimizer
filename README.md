# Etsy Listing Optimizer / 跨境电商商品上架优化器

English | [中文](#中文说明)

## English

Etsy Listing Optimizer is a free, local, open-source tool for cross-border ecommerce sellers. It helps generate Etsy-style product titles, 13 tags, descriptions, bullet points, and short ad copy from basic product information.

The project is designed to build trust:

- Runs locally on your computer
- Uses your own OpenAI API key
- Keeps product data in a local SQLite database
- No account required
- No external backend controlled by the maintainer
- Works in template mode without an API key

## Use Cases

- Etsy listing optimization
- Shopify product copywriting
- eBay listing drafts
- Amazon Handmade listing drafts
- Chinese-to-English product listing preparation
- Print-on-demand product copy drafts

## Quick Start

```bash
cd "/Users/muyunye/Desktop/Etsy:跨境电商商品上架优化器"
python3 app.py
```

Open:

```text
http://127.0.0.1:8877
```

By default, the app uses template mode if no API key is configured.

## Enable AI Mode

```bash
export OPENAI_API_KEY="your_api_key"
export OPENAI_MODEL="gpt-4.1-mini"
python3 app.py
```

Force template mode:

```bash
TEMPLATE_ONLY=1 python3 app.py
```

## CSV Format

Recommended columns:

```csv
product_name,original_title,category,market,materials,use_case,details
Custom Name Necklace,Personalized necklace,Jewelry,US,Silver,Gift for her,Adjustable chain and custom name
```

The only required column is:

```text
product_name
```

## Features

- Single product optimization
- Batch CSV import
- Export optimized results as CSV
- Local result history
- Template mode for offline testing
- OpenAI Responses API integration

## Monetization Ideas

This free version can be used as a trust-building GitHub project. Possible paid offers:

- $19: optimize 10 listings
- $49: optimize 50 listings
- $99-$199: store-level listing optimization
- Hosted cloud version
- Custom prompts for a niche category
- Shopify/Etsy import and export integrations

## Safety Notes

The tool does not guarantee search ranking, traffic, sales, or marketplace approval. Always verify materials, dimensions, shipping times, trademark terms, compliance statements, and handmade claims before publishing generated copy.

---

## 中文说明

Etsy Listing Optimizer 是一个免费的本地开源工具，面向 Etsy、Shopify、eBay、Amazon Handmade、POD 和跨境电商卖家。它可以根据基础商品信息生成 Etsy 风格标题、13 个标签、英文描述、卖点和广告短文案。

这个项目的定位是获取用户信任：

- 在用户自己的电脑本地运行
- 使用用户自己的 OpenAI API Key
- 商品数据保存在本地 SQLite 数据库
- 不需要注册账号
- 没有维护者控制的外部后端
- 没有 API Key 时也可以使用模板模式

## 适合场景

- Etsy 商品上架优化
- Shopify 商品文案生成
- eBay 商品描述草稿
- Amazon Handmade 商品描述草稿
- 中文商品资料转英文 listing
- Print-on-demand 商品文案草稿

## 快速启动

```bash
cd "/Users/muyunye/Desktop/Etsy:跨境电商商品上架优化器"
python3 app.py
```

打开：

```text
http://127.0.0.1:8877
```

默认情况下，如果没有配置 API Key，应用会使用模板模式。

## 启用 AI 模式

```bash
export OPENAI_API_KEY="你的_api_key"
export OPENAI_MODEL="gpt-4.1-mini"
python3 app.py
```

强制模板模式：

```bash
TEMPLATE_ONLY=1 python3 app.py
```

## CSV 格式

推荐列：

```csv
product_name,original_title,category,market,materials,use_case,details
Custom Name Necklace,Personalized necklace,Jewelry,US,Silver,Gift for her,Adjustable chain and custom name
```

唯一必填列：

```text
product_name
```

## 功能

- 单个商品优化
- CSV 批量导入
- 优化结果 CSV 导出
- 本地结果库
- 离线模板模式
- OpenAI Responses API 集成

## 变现思路

这个免费版适合作为 GitHub 信任入口。可能的付费服务：

- 19 美元：优化 10 个商品
- 49 美元：优化 50 个商品
- 99-199 美元：整店 listing 优化
- 云端托管版
- 特定类目的定制 prompt
- Shopify/Etsy 导入导出插件

## 安全说明

工具不保证搜索排名、流量、销量或平台审核结果。发布 AI 生成内容前，请自行核对材料、尺寸、物流时间、商标词、合规声明和 handmade 相关描述。

